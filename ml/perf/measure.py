# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Measure the tick extraction (ml/ticks/extract_ticks.py) on a fixed set of demos.

Usage (repo root):
  uv run ml/perf/measure.py --download        # once: the 5 demos of demo_set.csv into data/perf/demos/
  uv run ml/perf/measure.py [--repetitions 3] [--label laptop] [--price-per-hour 0.10 --currency EUR]

Two scenarios, each repeated --repetitions times:
  alone   each demo of the set on its own, one after the other;
  five    the 5 demos started together, one process each.
Every extraction runs in a fresh Python process (a worker: this file with --worker) and writes its
Parquet tables to a scratch folder under data/perf/out/, deleted after each batch. Before the timed
runs, every demo's sha256 is checked (which also warms the page cache) and one untimed extraction of
the first demo warms the interpreter's file caches.

Blocks, timed inside the worker around the production code (extract_ticks.BLOCKS):
  start      interpreter start and imports (pandas, pyarrow, demoparser2), from the spawn
  read       demoparser2 opens the file and reads the header and its tables
  parse      ticks and events (the packets' decompression runs here: demoparser2 reads lazily)
  transform  transform.py
  validate   schema.to_arrow
  write      the three Parquet files
Per block: wall time, CPU time of the whole process (all its threads), and peak RSS during the block
(the kernel's high-water mark, reset with /proc/self/clear_refs before each block, Linux only).
Per demo ("total"): wall time from spawn to exit and CPU time, both from the parent (os.wait4),
the highest block peak, the output rows, demos per hour and cost per demo.

demos per hour: demos in the batch x 3600 / batch wall time.
cost per demo: --price-per-hour / demos per hour, in --currency; empty without a price. The CPU
seconds per demo are always written (cpu_s on the total row). Both are left empty for a batch where any
extraction failed: a failed attempt is not a demo done.

A worker that exits with a non-zero code has failed, whatever status its JSON line gives.
The target is met only when each repetition of the five scenario has exactly one successful total row
for each of the five demos of demo_set.csv, and each of them is under TARGET_S. A missing, duplicated
or unknown total row fails it.

Writes ml/perf/results/<date>_<label>.csv. ml/perf/dashboard.py turns those files into a page.
Refuses any demo path or event that names the held-out PGL Major Singapore 2026 set.
"""
import argparse
import contextlib
import csv
import datetime as dt
import hashlib
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DEMO_SET = HERE / "demo_set.csv"
DEMOS = REPO / "data" / "perf" / "demos"
SCRATCH = REPO / "data" / "perf" / "out"
RESULTS = HERE / "results"
HUB = "https://huggingface.co/datasets/{dataset}/resolve/{revision}/{file_path}"
HELD_OUT = re.compile(r"singapore|heldout|held_out|major", re.IGNORECASE)
TARGET_S = 60  # the team's target: 5 demos at once, each under 1 minute
BLOCKS = ("start", "read", "parse", "transform", "validate", "write")
COLUMNS = ["run", "date", "git_commit", "git_dirty", "label", "cpu", "logical_cpus", "ram_gib",
           "cgroup_memory_max_gib", "os", "python", "demoparser2", "scenario", "n_parallel", "repetition",
           "demo", "demo_mb", "block", "wall_s", "cpu_s", "peak_rss_mb", "tick_rows", "event_rows",
           "player_rows", "status", "batch_wall_s", "batch_peak_rss_sum_mb", "min_mem_available_mb",
           "demos_per_hour", "price_per_hour", "currency", "cost_per_demo"]


class HeldOutError(ValueError):
    pass


def check_not_held_out(*texts: str) -> None:
    for text in texts:
        if HELD_OUT.search(str(text)):
            raise HeldOutError(f"refusing a held-out demo: {text}")


# ---------- the demo set ----------


def demo_set() -> list[dict]:
    with DEMO_SET.open(newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        check_not_held_out(row["file_path"], row["event"], row["match"], row["map_game"])
        row["path"] = DEMOS / row["match"] / f"{row['map_game']}.dem"
    return rows


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 22):
            digest.update(chunk)
    return digest.hexdigest()


def set_played_on(path: Path, match_date: str) -> None:
    """extract_ticks reads the play date from the file date: give it the HLTV match date."""
    stamp = dt.datetime.fromisoformat(match_date).timestamp()
    os.utime(path, (stamp, stamp))


def download(rows: list[dict]) -> None:
    for row in rows:
        path = row["path"]
        if path.exists() and path.stat().st_size == int(row["size"]):
            print(f"  {row['map_game']}: present")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        url = HUB.format(**row)
        partial, digest = path.with_suffix(".part"), hashlib.sha256()
        with urllib.request.urlopen(url, timeout=120) as response, partial.open("wb") as f:
            while chunk := response.read(1 << 22):
                digest.update(chunk)
                f.write(chunk)
        if digest.hexdigest() != row["sha256"]:
            partial.unlink()
            raise SystemExit(f"{row['map_game']}: sha256 differs from demo_set.csv")
        partial.replace(path)
        set_played_on(path, row["match_date"])
        print(f"  {row['map_game']}: downloaded, {int(row['size']) / 1e6:.0f} MB")


def check_files(rows: list[dict]) -> None:
    for row in rows:
        if not row["path"].exists():
            raise SystemExit(f"missing {row['path']}: run with --download first")
        if sha256(row["path"]) != row["sha256"]:
            raise SystemExit(f"{row['path']}: sha256 differs from demo_set.csv")
        set_played_on(row["path"], row["match_date"])


# ---------- the worker: one extraction, timed by block ----------


def high_water_kb() -> int:
    status = Path("/proc/self/status").read_text()
    return int(re.search(r"VmHWM:\s+(\d+)", status).group(1))


def reset_high_water() -> None:
    Path("/proc/self/clear_refs").write_text("5")


def worker(dem: Path, out: Path, spawned: float) -> None:
    sys.path.insert(0, str(REPO / "ml" / "ticks"))
    import demoparser2  # noqa: F401, PLC0415  imported here so that "start" holds every import
    import extract_ticks  # noqa: PLC0415
    import pyarrow.parquet as pq  # noqa: PLC0415

    blocks = {"start": {"wall_s": time.time() - spawned, "cpu_s": time.process_time(),
                        "peak_rss_mb": high_water_kb() / 1024}}

    @contextlib.contextmanager
    def step(block: str):
        reset_high_water()
        wall, cpu = time.perf_counter(), time.process_time()
        yield
        blocks[block] = {"wall_s": time.perf_counter() - wall, "cpu_s": time.process_time() - cpu,
                         "peak_rss_mb": high_water_kb() / 1024}

    result = {"status": "ok"}
    try:
        extract_ticks.extract_one(dem, out, step)
        ident = extract_ticks.DemoId.of(dem)
        for name in ("ticks", "events", "demo"):
            rows = pq.ParquetFile(ident.output_path(out, name)).metadata.num_rows
            result[{"ticks": "tick_rows", "events": "event_rows", "demo": "player_rows"}[name]] = rows
    except Exception as error:  # the parent records the failure and goes on
        result["status"] = f"error: {type(error).__name__}: {error}"[:300]
    result["blocks"] = blocks
    print(json.dumps(result), flush=True)


# ---------- the parent: batches ----------


def rss_mb(pid: int) -> float:
    try:
        status = Path(f"/proc/{pid}/status").read_text()
    except OSError:
        return 0.0
    found = re.search(r"VmRSS:\s+(\d+)", status)
    return int(found.group(1)) / 1024 if found else 0.0


def mem_available_mb() -> float:
    meminfo = Path("/proc/meminfo").read_text()
    return int(re.search(r"MemAvailable:\s+(\d+)", meminfo).group(1)) / 1024


def run_batch(dems: list[Path], out: Path) -> tuple[list[dict], dict]:
    """Start one worker per demo at once; wait for all. Returns per-demo records and batch figures."""
    out.mkdir(parents=True, exist_ok=True)
    procs, records = [], [None] * len(dems)
    start = time.time()
    for dem in dems:
        spawned = time.time()
        errors = (out / f"{dem.stem}.stderr").open("w+")
        proc = subprocess.Popen([sys.executable, __file__, "--worker", str(dem), str(out), repr(spawned)],
                                stdout=subprocess.PIPE, stderr=errors, text=True)
        procs.append((proc, spawned, errors))
    peak_sum, min_available, done = 0.0, mem_available_mb(), threading.Event()

    def sample() -> None:
        nonlocal peak_sum, min_available
        while not done.is_set():
            peak_sum = max(peak_sum, sum(rss_mb(p.pid) for p, _, _ in procs))
            min_available = min(min_available, mem_available_mb())
            done.wait(0.1)

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()

    def wait(i: int) -> None:
        proc, spawned, errors = procs[i]
        stdout = proc.stdout.read()  # until the worker exits; stderr goes to a file, so no deadlock
        _, status, usage = os.wait4(proc.pid, 0)  # reaps the child and gives its own CPU time
        ended = time.time()
        proc.returncode = os.waitstatus_to_exitcode(status)
        errors.seek(0)
        stderr = errors.read()
        errors.close()
        record = {"wall_s": ended - spawned, "returncode": proc.returncode}
        lines = [line for line in stdout.splitlines() if line.startswith("{")]
        record |= json.loads(lines[-1]) if lines else {
            "status": f"error: worker exit {proc.returncode}: {stderr.strip()[-200:]}", "blocks": {}}
        if proc.returncode != 0:  # the exit code wins over the JSON status
            record["status"] = f"error: worker exit {proc.returncode}: {stderr.strip()[-200:]}"[:300]
        record["cpu_s"] = usage.ru_utime + usage.ru_stime
        records[i] = record

    threads = [threading.Thread(target=wait, args=(i,)) for i in range(len(procs))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    batch_wall = time.time() - start
    done.set()
    sampler.join()
    shutil.rmtree(out, ignore_errors=True)
    return records, {"batch_wall_s": batch_wall, "batch_peak_rss_sum_mb": peak_sum,
                     "min_mem_available_mb": min_available}


def git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def machine() -> dict:
    cpu = next((line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                if line.startswith("model name")), platform.processor() or "unknown")
    total_kb = int(re.search(r"MemTotal:\s+(\d+)", Path("/proc/meminfo").read_text()).group(1))
    limit = Path("/sys/fs/cgroup/memory.max")
    raw = limit.read_text().strip() if limit.exists() else "max"
    version = subprocess.run([sys.executable, "-c", "import importlib.metadata as m;"
                              "print(m.version('demoparser2'))"], capture_output=True, text=True, check=False)
    return {"cpu": cpu, "logical_cpus": os.cpu_count(), "ram_gib": round(total_kb / 2**20, 1),
            "cgroup_memory_max_gib": "" if raw == "max" else round(int(raw) / 2**30, 1),
            "os": f"{platform.system()} {platform.release()}", "python": platform.python_version(),
            "demoparser2": version.stdout.strip(), "git_commit": git("rev-parse", "--short", "HEAD"),
            "git_dirty": bool(git("status", "--porcelain", "--untracked-files=no"))}


def rows_of(records: list[dict], batch: dict, rows: list[dict], common: dict,
            price: float | None) -> list[dict]:
    """One CSV row per (demo, block) and one "total" row per demo."""
    n = len(records)
    complete = all(record["status"] == "ok" for record in records)
    per_hour = n * 3600 / batch["batch_wall_s"] if complete else None  # empty for a failed batch
    out = []
    for row, record in zip(rows, records, strict=True):
        base = common | batch | {"demo": row["map_game"], "demo_mb": round(int(row["size"]) / 1e6, 1),
                                 "n_parallel": n, "status": record["status"]}
        blocks = record.get("blocks", {})
        for block in BLOCKS:
            if block in blocks:
                out.append(base | {"block": block} | blocks[block])
        peaks = [b["peak_rss_mb"] for b in blocks.values()]
        total = {"block": "total", "wall_s": record["wall_s"], "cpu_s": record["cpu_s"],
                 "peak_rss_mb": max(peaks) if peaks else None, "demos_per_hour": per_hour,
                 "cost_per_demo": price / per_hour if price is not None and per_hour else None}
        total |= {k: record.get(k) for k in ("tick_rows", "event_rows", "player_rows")}
        out.append(base | total)
    return out


def rounded(row: dict) -> dict:
    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in row.items()}


def expected_demos() -> list[str]:
    return [row["map_game"] for row in demo_set()]


def target_check(five: list[dict], expected: list[str]) -> tuple[bool, dict, int, int]:
    """(met, slowest wall per repetition, failed extractions, bad repetitions) of the five scenario's
    total rows. A repetition is bad unless it has exactly one total row per expected demo, all ok,
    and nothing else."""
    reps = sorted({r["repetition"] for r in five})
    slowest, bad = {}, 0
    for rep in reps:
        rows = [r for r in five if r["repetition"] == rep]
        slowest[rep] = max(r["wall_s"] for r in rows)
        ok = sorted(r["demo"] for r in rows if r["status"] == "ok")
        if ok != sorted(expected) or len(rows) != len(expected):
            bad += 1
    failed = sum(r["status"] != "ok" for r in five)
    met = bool(reps) and bad == 0 and failed == 0 and max(slowest.values()) < TARGET_S
    return met, slowest, failed, bad


def summary(table: list[dict], expected: list[str] | None = None) -> list[str]:
    """Medians per block, then the target verdict. expected: the demos each repetition must hold
    (default: the five of demo_set.csv)."""
    expected = expected_demos() if expected is None else expected
    lines = []
    for scenario in ("alone", "five"):
        part = [r for r in table if r["scenario"] == scenario]
        if not part:
            continue
        lines.append(f"{scenario}: median over demos and repetitions")
        for block in (*BLOCKS, "total"):
            values = [r for r in part if r["block"] == block and r["status"] == "ok"]
            if values:
                med = {k: statistics.median([r[k] for r in values if r[k] is not None] or [float("nan")])
                       for k in ("wall_s", "cpu_s", "peak_rss_mb")}
                lines.append(f"  {block:9} wall {med['wall_s']:7.2f} s  cpu {med['cpu_s']:7.2f} s  "
                             f"peak {med['peak_rss_mb']:7.0f} MB")
    five = [r for r in table if r["scenario"] == "five" and r["block"] == "total"]
    if five:
        met, slowest, failed, bad = target_check(five, expected)
        lines.append(f"target (5 at once, each under {TARGET_S} s): {'met' if met else 'not met'}; slowest "
                     f"demo per repetition {', '.join(f'{v:.1f} s' for v in slowest.values())}; failed "
                     f"extractions {failed}; repetitions without exactly one ok total per demo {bad}")
    return lines


def main(repetitions: int, label: str, price: float | None, currency: str, scenarios: list[str]) -> Path:
    rows = demo_set()
    print("checking sha256 of the demo set (also warms the page cache)", flush=True)
    check_files(rows)
    dems = [row["path"] for row in rows]
    now = dt.datetime.now(dt.UTC)
    run = now.strftime("%Y-%m-%dT%H%M%SZ")
    common = machine() | {"run": run, "date": now.date().isoformat(), "label": label,
                          "price_per_hour": price, "currency": currency if price is not None else ""}
    print(f"machine: {json.dumps(common)}", flush=True)
    print("warm-up: one untimed extraction of the first demo", flush=True)
    run_batch(dems[:1], SCRATCH / run / "warmup")
    table = []
    for rep in range(1, repetitions + 1):
        for scenario in scenarios:
            batches = [[i] for i in range(len(dems))] if scenario == "alone" else [list(range(len(dems)))]
            for index in batches:
                records, batch = run_batch([dems[i] for i in index], SCRATCH / run / f"{scenario}-{rep}")
                part = rows_of(records, batch, [rows[i] for i in index],
                               common | {"scenario": scenario, "repetition": rep}, price)
                table += part
                for r in part:
                    if r["block"] == "total":
                        print(f"  rep {rep} {scenario:5} {r['demo']:34} {r['wall_s']:6.1f} s  "
                              f"cpu {r['cpu_s']:6.1f} s  peak {r['peak_rss_mb'] or 0:6.0f} MB  {r['status']}",
                              flush=True)
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{common['date']}_{label}.csv"
    if path.exists():
        path = RESULTS / f"{common['date']}_{label}_{now.strftime('%H%M%S')}.csv"
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rounded({k: r.get(k) for k in COLUMNS}) for r in table)
    print("\n".join(summary(table, [row["map_game"] for row in rows])))
    print(f"Written: {path.relative_to(REPO)}")
    return path


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--worker":
        check_not_held_out(sys.argv[2])
        worker(Path(sys.argv[2]), Path(sys.argv[3]), float(sys.argv[4]))
        sys.exit(0)
    cli = argparse.ArgumentParser(description="Time the tick extraction on the fixed demo set.")
    cli.add_argument("--download", action="store_true", help="fetch the demo set into data/perf/demos/")
    cli.add_argument("--repetitions", type=int, default=3)
    cli.add_argument("--label", default=platform.node() or "machine",
                     help="a short name for the machine, used in the file name")
    cli.add_argument("--price-per-hour", type=float, default=None, help="machine price, for cost per demo")
    cli.add_argument("--currency", default="EUR")
    cli.add_argument("--scenarios", default="alone,five")
    args = cli.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", args.label):
        cli.error("--label: letters, digits, '.', '-' and '_' only")
    if args.download:
        download(demo_set())
    else:
        main(args.repetitions, args.label, args.price_per_hour, args.currency, args.scenarios.split(","))
