# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["awpy==3.7.0", "demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "polars==2.2.0"]
# ///
"""Part 2: another existing parser on the same demos, against demoparser2 and the prototype.

Usage: uv run experiments/demo_parsing/p2_other_parsers.py [REPEATS]   (build rust/ first)

The same player props on every tick, each in a fresh process, page cache warm:
  awpy 3.7.0           Demo(path).ticks(PROPS)         Rust core pbdems2 0.4.4, Polars output
  demoparser2 0.42.2   DemoParser(path).parse_ticks(PROPS)   pandas output
  vsdem                `vsdem entities` (keeps 7 props, X Y Z pitch yaw health team; no DataFrame)
PROPS = X, Y, Z, health, team_num. Peak RSS and CPU from wait4().
Writes results/p2_other_parsers.csv.
"""
import csv
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402

VSDEM = HERE / "rust" / "target" / "release" / "vsdem"
PROPS = ["X", "Y", "Z", "health", "team_num"]


def child(tool: str, demo: str) -> None:
    t0 = time.perf_counter()
    if tool == "awpy":
        import polars  # noqa: F401
        from awpy import Demo

        t1 = time.perf_counter()
        df = Demo(Path(demo)).ticks(PROPS)
        rows = df.height
    else:
        import pandas  # noqa: F401
        import polars  # noqa: F401
        from demoparser2 import DemoParser

        t1 = time.perf_counter()
        rows = len(DemoParser(demo).parse_ticks(PROPS))
    print(json.dumps({"import_s": round(t1 - t0, 3), "parse_s": round(time.perf_counter() - t1, 3), "rows": rows}))


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        child(sys.argv[2], sys.argv[3])
        return
    repeats = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    rows = []
    for rep in range(repeats):
        for demo in common.set5():
            with open(demo, "rb") as f:
                while f.read(1 << 24):
                    pass
            for tool in ("awpy", "demoparser2", "vsdem"):
                if tool == "vsdem":
                    cmd = [str(VSDEM), "entities", str(demo)]
                else:
                    cmd = [sys.executable, __file__, "--child", tool, str(demo)]
                r = common.run_one(cmd, timeout_s=600)
                out = r.output or {}
                n = out.get("rows", (out.get("result") or {}).get("rows", ""))
                parse_s = out.get("parse_s", "")
                rows.append({"tool": tool, "demo": common.short_name(demo), "demo_mb": round(demo.stat().st_size / 1e6, 1),
                             "repeat": rep, "status": r.status(), "wall_s": round(r.wall_s, 3),
                             "parse_s": parse_s, "cpu_s": round(r.user_s + r.sys_s, 3),
                             "maxrss_mb": round(r.maxrss_kb / 1024, 1), "rows": n,
                             "error": "" if r.status() == "ok" else (r.stderr.strip().splitlines() or [""])[-1][:200]})
                print(rows[-1], flush=True)
    common.RESULTS.mkdir(exist_ok=True)
    with (common.RESULTS / "p2_other_parsers.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
