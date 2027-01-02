# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "polars==2.2.0", "python-snappy==0.7.3"]
# ///
"""Part 3: mutation fuzzing of demoparser2 0.42.2 through its Python API.

Usage: uv run experiments/demo_parsing/p3_fuzz_dp2.py MINUTES [WORKERS]   (run p3_seeds.py first)

Each worker imports demoparser2 once, then for every input:
1. takes a seed from data/demo_parsing/fuzz/seeds/demo/ and mutates it, either on the raw bytes
   (bit flips, interesting integers, cuts, copies, truncation) or inside one frame (the frame is
   decompressed, mutated, and written back uncompressed, so the protobuf and entity decoders
   behind Snappy are reached);
2. forks a child that sets RLIMIT_AS 4 GiB and RLIMIT_CPU 20 s, sends its stderr to a file and
   runs parse_header, parse_events(["all"]) and parse_ticks(["X", "Y", "Z"]);
3. kills the child after 20 s of wall time.
Outcomes: ok; exception (demoparser2's own error, a clean refusal); panic (a Rust panic that PyO3
turns into PanicException: no memory corruption, but the parse is lost and the message names
the line); signal (SIGSEGV, SIGBUS, SIGILL: possible memory-safety issue; SIGABRT: an abort,
for example a failed allocation); hang (killed at the wall limit or by RLIMIT_CPU).
Every distinct outcome (kind plus message with numbers removed, plus the source line for a
panic) keeps its first input, in data/demo_parsing/fuzz/findings/dp2/ (never committed). At the
end each one is replayed in a fresh process without fork (p3_dp2_child.py), and the replayed
outcome is the "confirmed" column: forking a process that has threads can, rarely, deadlock.
Writes results/p3_fuzz_dp2.csv and results/p3_fuzz_dp2_summary.json.
"""
import csv
import hashlib
import json
import os
import random
import re
import resource
import signal
import struct
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402
import p3_seeds as seeds  # noqa: E402

AS_LIMIT = 4 << 30
CPU_LIMIT = 20
WALL_LIMIT = 20.0
INTERESTING32 = [0, 1, 0x7F, 0x80, 0xFF, 0x7FFF, 0x8000, 0xFFFF, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF]


# ------------------------------------------------------------------ mutation

def mutate_bytes(b: bytearray, rng: random.Random) -> str:
    if not b:
        b.extend(rng.randbytes(rng.randint(1, 64)))
        return "fill"
    op = rng.randrange(7)
    i = rng.randrange(len(b))
    if op == 0:
        b[i] ^= 1 << rng.randrange(8)
        return "bitflip"
    if op == 1:
        b[i] = rng.choice([0, 1, 0x7F, 0x80, 0xFF])
        return "byte"
    if op == 2:
        v = rng.choice(INTERESTING32)
        b[i:i + 4] = struct.pack("<I", v)
        return "int32"
    if op == 3:
        n = rng.randint(1, max(1, min(256, len(b) - i)))
        del b[i:i + n]
        return "delete"
    if op == 4:
        n = rng.randint(1, max(1, min(256, len(b) - i)))
        j = rng.randrange(len(b))
        b[j:j] = b[i:i + n]
        return "copy"
    if op == 5:
        b[i:i] = bytes([0xFF] * rng.randint(1, 5))
        return "varint_grow"
    del b[rng.randrange(len(b)):]
    return "truncate"


def mutate_frame(data: bytes, rng: random.Random) -> tuple[bytes, str]:
    import snappy

    try:
        header = data[:16]
        frames = []
        for at, cmd, tick, payload in seeds.frames(data):
            frames.append((cmd, tick, payload))
            if cmd & ~seeds.COMPRESSED == seeds.DEM_STOP:
                stop_end = at
                break
        else:
            return data, "frame_skip"
        info_at = struct.unpack_from("<I", data, 8)[0]
        info = data[info_at:] if info_at > stop_end else b""
        # Signon frames (send tables, class info, the first packets) carry the parser's state.
        k = rng.randrange(len(frames) - 1) if rng.random() < 0.5 else rng.randrange(min(len(frames) - 1, 40))
        cmd, tick, payload = frames[k]
        raw = snappy.uncompress(payload) if cmd & seeds.COMPRESSED else payload
        b = bytearray(raw)
        ops = [mutate_bytes(b, rng) for _ in range(rng.randint(1, 4))]
        frames[k] = (cmd & ~seeds.COMPRESSED, tick, bytes(b))
        body = b"".join(seeds.frame(c, t, p) for c, t, p in frames)
        out = header[:8] + struct.pack("<II", 16 + len(body), 0) + body + info
        return out, f"frame{cmd & ~seeds.COMPRESSED}:" + "+".join(ops)
    except Exception:  # noqa: BLE001  (an earlier mutation broke the frame layout)
        return data, "frame_skip"


def mutate(seed: bytes, rng: random.Random) -> tuple[bytes, str]:
    if rng.random() < 0.5:
        out, how = mutate_frame(seed, rng)
        if how != "frame_skip":
            return out, how
    b = bytearray(seed)
    ops = [mutate_bytes(b, rng) for _ in range(rng.randint(1, 8))]
    return bytes(b), "bytes:" + "+".join(ops)


# ------------------------------------------------------------------ execution

def run_child(path: Path, err_path: Path) -> tuple[str, str]:
    from demoparser2 import DemoParser

    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(r)
        fd = os.open(err_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
        os.dup2(fd, 2)
        resource.setrlimit(resource.RLIMIT_AS, (AS_LIMIT, AS_LIMIT))
        resource.setrlimit(resource.RLIMIT_CPU, (CPU_LIMIT, CPU_LIMIT))
        msg = b"ok|"
        try:
            p = DemoParser(str(path))
            p.parse_header()
            p.parse_events(["all"])
            p.parse_ticks(["X", "Y", "Z"])
        except BaseException as e:  # noqa: BLE001
            kind = "panic" if type(e).__name__ == "PanicException" else "exception"
            text = (str(e).strip().splitlines() or [""])[0][:300]
            msg = f"{kind}|{type(e).__name__}: {text}".encode()
        os.write(w, msg)
        os._exit(0)
    os.close(w)
    t0 = time.monotonic()
    while True:
        done, status = os.waitpid(pid, os.WNOHANG)
        if done:
            break
        if time.monotonic() - t0 > WALL_LIMIT:
            os.kill(pid, signal.SIGKILL)
            os.waitpid(pid, 0)
            os.close(r)
            return "hang", f"wall time over {WALL_LIMIT:.0f} s"
        time.sleep(0.002)
    data = os.read(r, 4096).decode(errors="replace")
    os.close(r)
    if os.WIFSIGNALED(status):
        sig = signal.Signals(os.WTERMSIG(status)).name
        tail = (err_path.read_text(errors="replace").strip().splitlines() or [""])[-1][:300]
        if sig == "SIGXCPU":
            return "hang", "RLIMIT_CPU reached"
        return "signal", f"{sig}: {tail}"
    kind, _, text = data.partition("|")
    if kind == "panic":
        at = re.search(r"panicked at ([^\n]+?:\d+):\d+", err_path.read_text(errors="replace"))
        if at:
            text += f" [at {at.group(1)}]"
    return (kind or "exit"), text


def signature(kind: str, text: str) -> str:
    """Numbers in the message are removed; a panic's source location is kept as it is."""
    message, _, where = text.partition(" [at ")
    norm = re.sub(r"0x[0-9a-f]+|\d+", "N", message)
    where = where.rstrip("]").replace("/home/runner/work/demoparser/demoparser/", "")
    return f"{kind}: {norm}" + (f" [at {where}]" if where else "")


def worker(index: int, minutes: float, out: Path) -> None:
    import warnings

    # The fork warning is about deadlocks in the child; any finding is replayed without fork.
    warnings.simplefilter("ignore", DeprecationWarning)
    import demoparser2  # noqa: F401  (imported once, before any fork)
    import pandas  # noqa: F401
    import polars  # noqa: F401

    rng = random.Random(1000 + index)
    seed_paths = sorted((common.SCRATCH / "fuzz" / "seeds" / "demo").glob("*.dem"))
    seed_data = [p.read_bytes() for p in seed_paths]
    work = common.SCRATCH / "fuzz" / "work"
    work.mkdir(parents=True, exist_ok=True)
    findings = common.SCRATCH / "fuzz" / "findings" / "dp2"
    findings.mkdir(parents=True, exist_ok=True)
    cur, err = work / f"dp2_{index}.dem", work / f"dp2_{index}.err"
    seen: dict[str, dict] = {}
    kinds: dict[str, int] = {}
    n, t_end = 0, time.monotonic() + minutes * 60
    while time.monotonic() < t_end:
        s = rng.randrange(len(seed_data))
        data, how = mutate(seed_data[s], rng)
        cur.write_bytes(data)
        kind, text = run_child(cur, err)
        n += 1
        kinds[kind] = kinds.get(kind, 0) + 1
        if kind == "ok":
            continue
        sig = signature(kind, text)
        if sig not in seen:
            h = hashlib.sha256(data).hexdigest()[:16]
            (findings / f"{h}.dem").write_bytes(data)
            seen[sig] = {"signature": sig, "kind": kind, "count": 0, "first_message": text,
                         "first_input": f"{h}.dem", "input_bytes": len(data),
                         "seed": seed_paths[s].name, "mutation": how}
        seen[sig]["count"] += 1
    out.write_text(json.dumps({"worker": index, "executions": n, "kinds": kinds,
                               "findings": list(seen.values())}) + "\n")


def confirm(findings: list[dict]) -> None:
    """Replays each finding's input in a fresh process (no fork) under the same limits."""

    def limits():
        resource.setrlimit(resource.RLIMIT_AS, (AS_LIMIT, AS_LIMIT))
        resource.setrlimit(resource.RLIMIT_CPU, (CPU_LIMIT, CPU_LIMIT))

    child = HERE / "p3_dp2_child.py"
    for f in findings:
        path = common.SCRATCH / "fuzz" / "findings" / "dp2" / f["first_input"]
        r = common.run_one([sys.executable, str(child), str(path)], timeout_s=WALL_LIMIT + 10, preexec=limits)
        if r.status() != "ok":
            f["confirmed"] = r.status()
            continue
        bad = [f"{c}: {v['error']}" for c, v in (r.output or {}).get("calls", {}).items() if not v.get("ok")]
        f["confirmed"] = "; ".join(bad) if bad else "ok (not reproduced)"


def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] == "--worker":
        worker(int(sys.argv[2]), float(sys.argv[3]), Path(sys.argv[4]))
        return
    minutes = float(sys.argv[1]) if len(sys.argv) > 1 else 10
    n_workers = int(sys.argv[2]) if len(sys.argv) > 2 else 4
    tmp = common.SCRATCH / "fuzz" / "work"
    tmp.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    procs = []
    for k in range(n_workers):
        out = tmp / f"dp2_worker_{k}.json"
        procs.append((out, subprocess.Popen([sys.executable, __file__, "--worker", str(k), str(minutes), str(out)])))
    for _, p in procs:
        p.wait()
    duration = time.time() - t0
    merged: dict[str, dict] = {}
    kinds: dict[str, int] = {}
    execs = 0
    for out, _ in procs:
        w = json.loads(out.read_text())
        execs += w["executions"]
        for k, v in w["kinds"].items():
            kinds[k] = kinds.get(k, 0) + v
        for f in w["findings"]:
            if f["signature"] in merged:
                merged[f["signature"]]["count"] += f["count"]
            else:
                merged[f["signature"]] = f
    confirm(list(merged.values()))
    rows = sorted(merged.values(), key=lambda r: ({"signal": 0, "hang": 1, "panic": 2}.get(r["kind"], 3), -r["count"]))
    common.RESULTS.mkdir(exist_ok=True)
    fields = ["kind", "count", "confirmed", "signature", "first_message", "first_input", "input_bytes", "seed", "mutation"]
    with (common.RESULTS / "p3_fuzz_dp2.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    summary = {"tool": "demoparser2 0.42.2 (Python API)", "workers": n_workers, "minutes_per_worker": minutes,
               "duration_s": round(duration, 1), "executions": execs,
               "executions_per_s": round(execs / duration, 1), "outcomes": kinds,
               "distinct_findings": len(rows), "limits": {"RLIMIT_AS_GiB": AS_LIMIT >> 30,
                                                           "RLIMIT_CPU_s": CPU_LIMIT, "wall_s": WALL_LIMIT},
               "machine": common.machine()}
    (common.RESULTS / "p3_fuzz_dp2_summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    for r in rows:
        print(r["kind"], r["count"], r["signature"][:150])


if __name__ == "__main__":
    main()
