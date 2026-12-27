# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = []
# ///
"""Part 2: time each stage of the Rust prototype on the Part 1 demos, alone and 5 at once.

Usage: uv run experiments/demo_parsing/p2_bench.py [REPEATS]   (build rust/ and dp2_direct/ first)

Stages (vsdem): frames (header, frame stream, decompression), messages (plus every packet message
split out), events (plus game events decoded), entities (plus every entity update decoded, and
one row per player per tick with 7 props kept). The rows column holds frames, messages, events or
player rows, by stage.
For comparison, on the same runs: dp2_direct (demoparser 0.42.2 as a Rust crate, no Python)
with events_today and p2_same (the same 7 props as the prototype keeps).
Each measurement is a fresh process; CPU time and peak RSS come from wait4() on that process.
The demos are read once before each batch, so the page cache is warm (Part 1 measures cold reads).
Writes results/p2_bench.csv and results/machine_p2.json.
"""
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402

VSDEM = HERE / "rust" / "target" / "release" / "vsdem"
DP2 = HERE / "dp2_direct" / "target" / "release" / "dp2_direct"
STAGES = ["frames", "messages", "events", "entities"]
DP2_REQUESTS = ["events_today", "p2_same"]
FIELDS = ["tool", "stage", "demo", "demo_mb", "n_parallel", "repeat", "status", "wall_s", "cpu_s",
          "maxrss_mb", "rows", "batch_wall_s"]


def warm(paths: list[Path]) -> None:
    for p in paths:
        with open(p, "rb") as f:
            while f.read(1 << 24):
                pass


def cmd(tool: str, stage: str, demo: Path) -> list[str]:
    if tool == "vsdem":
        return [str(VSDEM), stage, str(demo)]
    return [str(DP2), str(demo), stage, "normal", str(HERE / "requests.json")]


def rows_of(tool: str, out: dict):
    if tool == "vsdem":
        r = out.get("result") or {}
        for key in ("rows", "n_events", "n_messages", "n_frames"):
            if key in r:
                return r[key]
        return ""
    return out.get("rows", out.get("events", ""))


def main() -> None:
    repeats = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    for b in (VSDEM, DP2):
        if not b.exists():
            raise SystemExit(f"missing {b}: build it first (see SUMMARY.md, Reproduce)")
    demos = common.set5()
    jobs = [("vsdem", s) for s in STAGES] + [("dp2_direct", r) for r in DP2_REQUESTS]
    rows = []

    def record(runs, meta, group, n, rep):
        for (tool, stage, demo), r in zip(group, runs):
            out = r.output or {}
            rows.append({
                "tool": tool, "stage": stage, "demo": common.short_name(demo),
                "demo_mb": round(demo.stat().st_size / 1e6, 1), "n_parallel": n, "repeat": rep,
                "status": r.status(), "wall_s": round(r.wall_s, 3), "cpu_s": round(r.user_s + r.sys_s, 3),
                "maxrss_mb": round(r.maxrss_kb / 1024, 1), "rows": rows_of(tool, out),
                "batch_wall_s": round(meta["batch_wall_s"], 3),
            })
            print(f"  {tool:10} {stage:12} {rows[-1]['demo']:34} n={n} {rows[-1]['status']:8} "
                  f"wall {r.wall_s:6.2f}s cpu {r.user_s + r.sys_s:6.2f}s rss {r.maxrss_kb / 1024:7.0f}MB",
                  flush=True)

    for rep in range(repeats):
        for tool, stage in jobs:
            for demo in demos:
                warm([demo])
                group = [(tool, stage, demo)]
                runs, meta = common.run_all([cmd(*g) for g in group])
                record(runs, meta, group, 1, rep)
            warm(demos)
            group = [(tool, stage, d) for d in demos]
            runs, meta = common.run_all([cmd(*g) for g in group])
            record(runs, meta, group, len(demos), rep)

    common.RESULTS.mkdir(exist_ok=True)
    path = common.RESULTS / "p2_bench.csv"
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    version = json.loads(Path(HERE / "rust" / "Cargo.toml").read_text().split("version = ", 1)[1].split("\n", 1)[0])
    common.write_machine("p2", {"vsdem_version": version, "repeats": repeats,
                                "build": "cargo build --release (stable), debug = line-tables-only"})
    print("wrote", path)


if __name__ == "__main__":
    main()
