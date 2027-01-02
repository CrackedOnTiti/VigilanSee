# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "polars==2.2.0"]
# ///
"""Part 1: where the time and memory of a demoparser2 parse go.

Usage: uv run experiments/demo_parsing/p1_baseline.py [section ...] [--repeats N] [--tools PREFIX ...]
Sections (default: all, in this order): io requests props scaling ideas modes

Each measurement is a fresh process (p1_worker.py on this interpreter, or the dp2_direct binary).
CPU time and peak RSS come from wait4() on that process. Demos are read once before each batch, so
timings are with a warm page cache; `io` measures the cold read on its own.
Writes results/p1_<section>.csv and results/machine_p1.json. Parquet outputs go to data/demo_parsing/.
polars is pinned because demoparser2 converts through it (it is not pinned in ml/ticks).
"""
import argparse
import csv
import importlib.metadata as md
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402

WORKER = HERE / "p1_worker.py"
DP2 = HERE / "dp2_direct" / "target" / "release" / "dp2_direct"
OUT = common.SCRATCH / "p1"
FIELDS = ["section", "tool", "demo", "demo_mb", "request", "n_parallel", "batch", "repeat", "status",
          "wall_s", "cpu_s", "user_s", "sys_s", "maxrss_mb", "rows", "cols", "events", "parquet_mb",
          "batch_wall_s", "lowest_mem_available_mb", "stages"]


def warm(paths: list[Path]) -> None:
    for p in paths:
        with open(p, "rb") as f:
            while f.read(1 << 24):
                pass


def py_cmd(demo: Path, request: str, out: Path | None = None, max_tick: int | None = None) -> list[str]:
    cmd = [sys.executable, str(WORKER), str(demo), request]
    if out:
        cmd += ["--out", str(out)]
    if max_tick:
        cmd += ["--max-tick", str(max_tick)]
    return cmd


def dp2_cmd(demo: Path, request: str, mode: str = "normal") -> list[str]:
    if not DP2.exists():
        raise SystemExit(f"build dp2_direct first: bash {HERE / 'dp2_direct' / 'build.sh'}")
    return [str(DP2), str(demo), request, mode, str(HERE / "requests.json")]


def row(section, tool, demo, request, run, summary, n=1, batch=0, repeat=0) -> dict:
    o = run.output
    stages = o.get("stages") or {c["call"]: c["s"] for c in o.get("calls", [])}
    return {
        "section": section, "tool": tool, "demo": common.short_name(demo),
        "demo_mb": round(demo.stat().st_size / 1e6, 1), "request": request, "n_parallel": n,
        "batch": batch, "repeat": repeat, "status": run.status(), "wall_s": round(run.wall_s, 3),
        "cpu_s": round(run.user_s + run.sys_s, 3), "user_s": round(run.user_s, 3),
        "sys_s": round(run.sys_s, 3), "maxrss_mb": round(run.maxrss_kb / 1024, 1),
        "rows": o.get("rows", ""), "cols": o.get("cols", ""), "events": o.get("events", ""),
        "parquet_mb": round(o.get("parquet_bytes", 0) / 1e6, 2) if o.get("parquet_bytes") else "",
        "batch_wall_s": round(summary["batch_wall_s"], 3),
        "lowest_mem_available_mb": round(summary["lowest_mem_available_kb"] / 1024),
        "stages": json.dumps({k: round(v, 3) for k, v in stages.items()}),
    }


# With --tools, only tools whose name starts with one of these run; the section's CSV keeps
# the rows of the other tools from the previous run.
TOOLS: list[str] = []


def selected(tool: str) -> bool:
    return not TOOLS or any(tool.startswith(t) for t in TOOLS)


class Writer:
    def __init__(self, section: str):
        common.RESULTS.mkdir(exist_ok=True)
        self.path = common.RESULTS / f"p1_{section}.csv"
        kept = []
        if TOOLS and self.path.exists():
            with self.path.open(newline="") as f:
                kept = [r for r in csv.DictReader(f) if not selected(r["tool"])]
        self.f = open(self.path, "w", newline="")
        self.w = csv.DictWriter(self.f, FIELDS)
        self.w.writeheader()
        self.w.writerows(kept)

    def add(self, r: dict) -> None:
        self.w.writerow(r)
        self.f.flush()
        print(f"  {r['tool']:10} {r['demo']:28} {r['request']:16} n={r['n_parallel']} "
              f"{r['status']:8} wall {r['wall_s']:7.2f}s cpu {r['cpu_s']:7.2f}s "
              f"rss {r['maxrss_mb']:7.0f}MB rows {r['rows']}", flush=True)


def batch(section, w, jobs, n_label, batch_id, repeat, timeout=1800):
    """jobs: list of (tool, demo, request, cmd). All started at once."""
    jobs = [j for j in jobs if selected(j[0])]
    if not jobs:
        return []
    warm(sorted({d for _, d, _, _ in jobs}))
    runs, summary = common.run_all([cmd for *_, cmd in jobs], timeout_s=timeout)
    for (tool, demo, request, _), run in zip(jobs, runs):
        w.add(row(section, tool, demo, request, run, summary, n_label, batch_id, repeat))
        if run.status() != "ok":
            print("    stderr:", run.stderr[-800:], flush=True)
    return runs


def section_io(demos, repeats):
    """Reading the file: cold (page cache dropped, if allowed) and warm."""
    path = common.RESULTS / "p1_io.csv"
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["demo", "demo_mb", "cache", "repeat", "read_s", "mb_per_s"])
        for demo in demos:
            for rep in range(repeats):
                for cache in ("cold", "warm"):
                    if cache == "cold":
                        try:
                            Path("/proc/sys/vm/drop_caches").write_text("3\n")
                        except OSError:
                            print("  cannot drop the page cache: cold reads skipped")
                            continue
                    t = time.perf_counter()
                    warm([demo])
                    s = time.perf_counter() - t
                    mb = demo.stat().st_size / 1e6
                    w.writerow([common.short_name(demo), round(mb, 1), cache, rep, round(s, 3), round(mb / s)])
                    print(f"  {common.short_name(demo):28} {cache} {s:6.2f}s {mb / s:6.0f} MB/s", flush=True)


def section_requests(demos, repeats):
    w = Writer("requests")
    py_requests = ["header", "events_today", "events_all", "minimal", "today_ticks", "wide", "today_full"]
    for rep in range(repeats):
        for demo in demos:
            for req in py_requests:
                out = OUT / "requests" / common.short_name(demo) / req
                batch("requests", w, [("python", demo, req, py_cmd(demo, req, out))], 1, 0, rep)
            for req in ["header", "events_today", "minimal", "today_ticks", "wide", "today"]:
                batch("requests", w, [("dp2_direct", demo, req, dp2_cmd(demo, req))], 1, 0, rep)


def section_props(demos, repeats):
    """The cost of asking for more or fewer props, on one mid-size demo."""
    w = Writer("props")
    demo = demos[2]
    for rep in range(repeats):
        for n in [1, 2, 4, 8, 16, 32, 64, 128, 164]:
            req = f"props:{n}"
            batch("props", w, [("python", demo, req, py_cmd(demo, req))], 1, 0, rep)
            batch("props", w, [("dp2_direct", demo, req, dp2_cmd(demo, req))], 1, 0, rep)


def section_scaling(demos, repeats):
    """1, 2 and 5 demos at once. Python runs today's full pipeline; dp2_direct the parse alone."""
    w = Writer("scaling")
    groups = {1: [[i] for i in range(5)], 2: [[0, 1], [2, 3], [4, 0]], 5: [[0, 1, 2, 3, 4]]}
    for rep in range(repeats):
        for n, batches in groups.items():
            for b, idx in enumerate(batches):
                for tool in ("python", "dp2_direct", "dp2_direct_st"):
                    jobs = []
                    for i in idx:
                        d = demos[i]
                        if tool == "python":
                            jobs.append((tool, d, "today_full", py_cmd(d, "today_full", OUT / "scaling" / f"{n}_{b}_{i}")))
                        else:
                            mode = "st" if tool.endswith("_st") else "normal"
                            jobs.append((tool, d, "today", dp2_cmd(d, "today", mode)))
                    batch("scaling", w, jobs, n, b, rep)


def section_ideas(demos, repeats):
    """Cheaper uses of demoparser2 without writing a parser, on two demos."""
    w = Writer("ideas")
    for demo in [demos[0], demos[4]]:
        probe = common.run_one(py_cmd(demo, "minimal"))
        max_tick = probe.output["max_tick"]
        for rep in range(repeats):
            jobs = [("python", "today_ticks"), ("python", "today_no_ducked"),
                    ("python", "ticks_every:2"), ("python", "ticks_every:8"),
                    ("python", "ticks_every:64"), ("python", "chunks:4"),
                    ("dp2_direct", "today_ticks"), ("dp2_direct", "today_no_ducked"),
                    ("dp2_direct", "ducked_only"), ("dp2_direct", "today_onepass")]
            for tool, req in jobs:
                cmd = py_cmd(demo, req, OUT / "ideas" / req.replace(":", "_"), max_tick) if tool == "python" \
                    else dp2_cmd(demo, req)
                batch("ideas", w, [(tool, demo, req, cmd)], 1, 0, rep)
            for mode in ("st", "mt"):
                batch("ideas", w, [(f"dp2_direct_{mode}", demo, "today_ticks", dp2_cmd(demo, "today_ticks", mode))], 1, 0, rep)


def section_modes(demos, repeats):
    """Do single- and multi-threaded parses give the same values? (today's props)"""
    path = common.RESULTS / "p1_modes.csv"
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["demo", "column", "rows", "differing_rows", "differing_share", "differing_ticks", "first_ticks"])
        for demo in demos:
            warm([demo])
            out = subprocess.run(dp2_cmd(demo, "compare_modes"), capture_output=True, text=True, check=True)
            report = json.loads(out.stdout.strip().splitlines()[-1])
            for col, v in sorted(report["columns"].items()):
                w.writerow([common.short_name(demo), col, report["matched_rows"], v["differing_rows"],
                            round(v["differing_rows"] / report["matched_rows"], 4), v["differing_ticks"],
                            " ".join(map(str, v["first_ticks"][:8]))])
            bad = {c: v["differing_rows"] for c, v in report["columns"].items() if v["differing_rows"]}
            print(f"  {common.short_name(demo):28} rows {report['matched_rows']} differing columns {bad}", flush=True)


def section_mt(demos, repeats):
    """demoparser's own choice of single- or multi-threaded second pass for each prop set."""
    out = subprocess.run(dp2_cmd(demos[0], "mt_check"), capture_output=True, text=True, check=True).stdout
    rows = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
    with (common.RESULTS / "p1_props_mt.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["request", "props", "multithreaded", "blocking_props"])
        for r in rows:
            w.writerow([r["request"], r["props"], r["multithreaded"], " ".join(r["blocking_props"])])


SECTIONS = {"io": section_io, "requests": section_requests, "props": section_props,
            "scaling": section_scaling, "ideas": section_ideas, "modes": section_modes, "mt": section_mt}
DEFAULT_REPEATS = {"io": 2, "requests": 3, "props": 2, "scaling": 2, "ideas": 2, "modes": 1, "mt": 1}

if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("sections", nargs="*", default=list(SECTIONS))
    cli.add_argument("--repeats", type=int)
    cli.add_argument("--tools", nargs="*", default=[], help="rerun only these tools (name prefixes)")
    args = cli.parse_args()
    TOOLS.extend(args.tools)
    demos = common.set5()
    versions = {p: md.version(p) for p in ("demoparser2", "pandas", "numpy", "pyarrow", "polars")}
    common.write_machine("p1", {"packages": versions, "dp2_direct": "demoparser v0.42.2 Rust core, see dp2_direct/build.sh"})
    for name in args.sections:
        print(f"== {name}", flush=True)
        SECTIONS[name](demos, args.repeats or DEFAULT_REPEATS[name])
