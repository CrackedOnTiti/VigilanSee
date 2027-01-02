# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "polars==2.2.0"]
# ///
"""Part 3: what the cheap intake defences cost on real demos, and which limits a real parse fits in.

Usage: uv run experiments/demo_parsing/p3_defences.py   (build rust/ and dp2_direct/ first)

1. cost (results/p3_defences_cost.csv), on each Part 1 demo, page cache warm, 3 repeats:
   size_cap      os.stat and a compare with 1 GB
   header_check  the 16-byte header (magic, file info offset inside the file) and the FileInfo
                 frame at that offset, in Python, reading only those bytes
   precheck      `vsdem precheck`: every frame's size and Snappy claimed size, nothing
                 decompressed (its own process: the time includes reading the whole file)
   sandbox       dp2_direct events_today, plain and inside `unshare --net --map-root-user
                 --mount` with the demo's folder bind-mounted read-only (no network, file
                 read-only, no root needed); the difference is the sandbox's cost
2. address-space limit (results/p3_defences_aslimit.csv): today's full extraction (p1_worker
   today_full, Python) and dp2_direct today on the largest Part 1 demo, under RLIMIT_AS of
   2, 3, 4, 6 and 8 GiB. The lowest limit that passes, with a margin, is the one to set.
"""
import csv
import resource
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402

VSDEM = HERE / "rust" / "target" / "release" / "vsdem"
DP2 = HERE / "dp2_direct" / "target" / "release" / "dp2_direct"
WORKER = HERE / "p1_worker.py"
MAX_BYTES = 1_000_000_000
AS_LIMITS_GIB = [2, 3, 4, 6, 8]


def size_cap(path: Path) -> str:
    return "ok" if path.stat().st_size <= MAX_BYTES else "too large"


def header_check(path: Path) -> str:
    """Magic, file info offset inside the file, and a FileInfo frame (command 2) at that offset."""
    size = path.stat().st_size
    with path.open("rb") as f:
        head = f.read(16)
        if len(head) < 16 or head[:8] != b"PBDEMS2\0":
            return "bad magic"
        info_at = struct.unpack_from("<I", head, 8)[0]
        if not 16 <= info_at < size:
            return "file info offset outside the file"
        f.seek(info_at)
        b = f.read(1)
        if not b or (b[0] & ~64) != 2:
            return "no FileInfo frame at the offset"
    return "ok"


def sandboxed(cmd: list[str], ro_dir: Path) -> list[str]:
    script = f'mount --bind -o ro "{ro_dir}" "{ro_dir}" && exec "$@"'
    return ["unshare", "--net", "--map-root-user", "--mount", "sh", "-c", script, "sh", *cmd]


def warm(p: Path) -> None:
    with open(p, "rb") as f:
        while f.read(1 << 24):
            pass


def cost(demos: list[Path], repeats: int = 3) -> list[dict]:
    rows = []
    for demo in demos:
        warm(demo)
        mb = round(demo.stat().st_size / 1e6, 1)
        name = common.short_name(demo)
        for rep in range(repeats):
            for label, fn in (("size_cap", size_cap), ("header_check", header_check)):
                t = time.perf_counter()
                verdict = fn(demo)
                rows.append({"demo": name, "demo_mb": mb, "defence": label, "repeat": rep, "verdict": verdict,
                             "wall_s": round(time.perf_counter() - t, 6), "maxrss_mb": ""})
            r = common.run_one([str(VSDEM), "precheck", str(demo)])
            rows.append({"demo": name, "demo_mb": mb, "defence": "precheck", "repeat": rep,
                         "verdict": "ok" if "result" in (r.output or {}) else r.output.get("error", r.status()),
                         "wall_s": round(r.wall_s, 4), "maxrss_mb": round(r.maxrss_kb / 1024, 1)})
            base = [str(DP2), str(demo), "events_today", "normal", str(HERE / "requests.json")]
            for label, cmd in (("plain_dp2_events", base), ("sandbox_dp2_events", sandboxed(base, demo.parent))):
                r = common.run_one(cmd)
                rows.append({"demo": name, "demo_mb": mb, "defence": label, "repeat": rep, "verdict": r.status(),
                             "wall_s": round(r.wall_s, 4), "maxrss_mb": round(r.maxrss_kb / 1024, 1)})
            print(name, rep, [(x["defence"], x["verdict"], x["wall_s"]) for x in rows[-5:]], flush=True)
    return rows


def as_limit(demo: Path) -> list[dict]:
    rows = []
    warm(demo)
    for gib in AS_LIMITS_GIB:
        def pre(g=gib):
            resource.setrlimit(resource.RLIMIT_AS, (g << 30, g << 30))

        for tool, cmd in (("python today_full", [sys.executable, str(WORKER), str(demo), "today_full"]),
                          ("dp2_direct today", [str(DP2), str(demo), "today", "normal", str(HERE / "requests.json")])):
            r = common.run_one(cmd, preexec=pre, timeout_s=600)
            tail = (r.stderr.strip().splitlines() or [""])[-1][:160] if r.status() != "ok" else ""
            rows.append({"demo": common.short_name(demo), "tool": tool, "rlimit_as_gib": gib, "status": r.status(),
                         "wall_s": round(r.wall_s, 2), "maxrss_mb": round(r.maxrss_kb / 1024, 1), "stderr_tail": tail})
            print(rows[-1], flush=True)
    return rows


def write(name: str, rows: list[dict]) -> None:
    common.RESULTS.mkdir(exist_ok=True)
    with (common.RESULTS / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    demos = common.set5()
    write("p3_defences_cost.csv", cost(demos))
    largest = max(demos, key=lambda p: p.stat().st_size)
    write("p3_defences_aslimit.csv", as_limit(largest))
    probe = ("import socket\ntry:\n    socket.create_connection(('140.82.112.3', 443), 3)\n    print('connected')\n"
             "except OSError as e:\n    print('refused:', e)")
    net = common.run_one(["unshare", "--net", "--map-root-user", sys.executable, "-c", probe]).stdout.strip()
    common.write_machine("p3", {"unshare": "util-linux unshare, user namespace, no root",
                                "sandbox_network_check": f"TCP connect to a public address from inside: {net}"})


if __name__ == "__main__":
    main()
