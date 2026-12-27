"""Shared helpers for the demo_parsing experiment: demo sets, the held-out guard, machine info and
a measured subprocess runner. Standard library only, so every script can import it by bare name.
"""
import json
import os
import platform
import signal
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DEMOS = REPO / "data" / "demos"
RESULTS = HERE / "results"
SCRATCH = REPO / "data" / "demo_parsing"  # parquet outputs, fuzz corpora, crash files: never committed

# The 5 demos timed in every part: one map per dev match, from the smallest to the largest file.
SET5 = [
    "blast-bounty-2026-season-2-fokus-vs-aurora-bo3-zfDrKoPyS4iFKBK9sKEO9d/fokus-vs-aurora-m3-dust2.dem",
    "pgl-astana-2026-heroic-vs-gentle-mates-bo3-eexnWJRjfV63sFQpt8Lrgx/heroic-vs-gentle-mates-m2-mirage.dem",
    "iem-beijing-2026-closed-qualifier-3dmax-vs-heroic-bo3-nk189x1h7DQ-DWHW4vCwRo/3dmax-vs-heroic-m2-inferno.dem",
    "iem-rio-2026-mouz-vs-aurora-bo3-zxoPbQXwcJ85j6kfPHgr_s/mouz-vs-aurora-m2-mirage.dem",
    "esports-world-cup-2026-fut-vs-spirit-bo5-MuiKCi8gawBtTubmSFrxLN/fut-vs-spirit-m3-ancient.dem",
]


class HeldOutError(ValueError):
    pass


def check_not_heldout(path: Path) -> Path:
    """Refuse the held-out PGL Major Singapore 2026 demos, whatever the path looks like."""
    resolved = Path(path).resolve()
    text = str(resolved).lower()
    if "singapore" in text or "heldout" in text or "held_out" in text:
        raise HeldOutError(f"refusing a held-out demo: {path}")
    return resolved


def demo_path(rel: str) -> Path:
    return check_not_heldout(DEMOS / rel)


def short_name(path: Path | str) -> str:
    """fut-vs-spirit-m3-ancient: the file stem, which names the match and the map."""
    return Path(path).stem


def set5() -> list[Path]:
    paths = [demo_path(rel) for rel in SET5]
    missing = [p for p in paths if not p.exists()]
    if missing:
        raise SystemExit(f"missing demos (get them as ml/ticks/README.md describes): {missing}")
    return paths


def all_dev_demos() -> list[Path]:
    return sorted(check_not_heldout(p) for p in DEMOS.rglob("*.dem"))


def machine() -> dict:
    """CPU, cores, RAM, OS and Python: written next to every timing."""
    cpu = "unknown"
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("model name"):
            cpu = line.split(":", 1)[1].strip()
            break
    mem_kb = int(next(line.split()[1] for line in Path("/proc/meminfo").read_text().splitlines()
                      if line.startswith("MemTotal")))
    return {
        "cpu": cpu,
        "logical_cpus": os.cpu_count(),
        "ram_gib": round(mem_kb / 2**20, 1),
        "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
    }


def write_machine(name: str, extra: dict | None = None) -> None:
    RESULTS.mkdir(exist_ok=True)
    info = {**machine(), **(extra or {})}
    (RESULTS / f"machine_{name}.json").write_text(json.dumps(info, indent=1) + "\n")


def mem_available_kb() -> int:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable"):
            return int(line.split()[1])
    return 0


@dataclass
class Run:
    """One measured child process. CPU time and peak RSS come from wait4() on that child alone."""

    cmd: list[str]
    started: float = 0.0
    proc: subprocess.Popen | None = None
    wall_s: float = 0.0
    user_s: float = 0.0
    sys_s: float = 0.0
    maxrss_kb: int = 0
    returncode: int | None = None
    killed: str = ""
    stdout: str = ""
    stderr: str = ""
    output: dict = field(default_factory=dict)

    def status(self) -> str:
        if self.killed:
            return self.killed
        if self.returncode == 0:
            return "ok"
        if self.returncode is not None and self.returncode < 0:
            return f"signal {signal.Signals(-self.returncode).name}"
        return f"exit {self.returncode}"


def rss_kb(pid: int) -> int:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    except (FileNotFoundError, ProcessLookupError):
        pass
    return 0


# The measuring machine runs in a memory cgroup of about 13.9 GB that /proc/meminfo does not show
# (the kernel's OOM killer then picks a process, sometimes this harness). Children are kept under it.
MAX_TOTAL_RSS_KB = 12 << 20


def run_all(cmds: list[list[str]], timeout_s: float = 1800, min_free_kb: int = 700_000,
            preexec=None, max_total_rss_kb: int = MAX_TOTAL_RSS_KB) -> tuple[list[Run], dict]:
    """Start every command at once and wait for all. Kills everything if the machine gets close to
    running out of memory (MemAvailable below min_free_kb), so a test never takes the host down.
    Also kills the largest child while the children's summed RSS is over max_total_rss_kb.
    Returns the runs and a batch summary (wall time, lowest MemAvailable seen)."""
    runs = [Run(cmd) for cmd in cmds]
    t0 = time.perf_counter()
    for run in runs:
        run.started = time.perf_counter()
        run.proc = subprocess.Popen(run.cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, preexec_fn=preexec)
        # Drain pipes in the background so a chatty child never blocks.
        run._out = []  # type: ignore[attr-defined]
        import threading
        for stream, sink in ((run.proc.stdout, "stdout"), (run.proc.stderr, "stderr")):
            buf: list[str] = []
            setattr(run, f"_{sink}_buf", buf)
            threading.Thread(target=lambda s=stream, b=buf: b.extend(s), daemon=True).start()
    lowest_free = mem_available_kb()
    pending = set(range(len(runs)))
    while pending:
        free = mem_available_kb()
        lowest_free = min(lowest_free, free)
        live = {i: rss_kb(runs[i].proc.pid) for i in pending if not runs[i].killed}
        if live and sum(live.values()) > max_total_rss_kb:
            big = max(live, key=live.get)
            runs[big].killed = f"killed: children over {max_total_rss_kb >> 20} GiB RSS"
            runs[big].proc.kill()
        for i in list(pending):
            run = runs[i]
            pid, status, ru = os.wait4(run.proc.pid, os.WNOHANG)
            if pid == 0:
                if time.perf_counter() - run.started > timeout_s:
                    run.killed = f"timeout {timeout_s:.0f}s"
                    run.proc.kill()
                elif free < min_free_kb:
                    run.killed = "killed: host memory low"
                    run.proc.kill()
                continue
            run.wall_s = time.perf_counter() - run.started
            run.user_s, run.sys_s, run.maxrss_kb = ru.ru_utime, ru.ru_stime, ru.ru_maxrss
            run.returncode = os.waitstatus_to_exitcode(status)
            run.proc.returncode = run.returncode
            pending.discard(i)
        time.sleep(0.05)
    batch_wall = time.perf_counter() - t0
    time.sleep(0.1)
    for run in runs:
        run.stdout = "".join(run._stdout_buf)  # type: ignore[attr-defined]
        run.stderr = "".join(run._stderr_buf)  # type: ignore[attr-defined]
        for line in reversed(run.stdout.splitlines()):
            if line.startswith("{"):
                try:
                    run.output = json.loads(line)
                except json.JSONDecodeError:
                    pass
                break
    return runs, {"batch_wall_s": batch_wall, "lowest_mem_available_kb": lowest_free}


def run_one(cmd: list[str], **kw) -> Run:
    return run_all([cmd], **kw)[0][0]
