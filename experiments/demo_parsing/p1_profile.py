# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "polars==2.2.0"]
# ///
"""Part 1: where the time goes inside one parse, on one demo (SET5[1], heroic m2 mirage).

Usage: uv run experiments/demo_parsing/p1_profile.py   (needs perf, py-spy 0.4.1 via uvx, dp2_direct)

1. phases (results/p1_phases.csv): demoparser 0.42.2's own timers (CS2_PROF=1) for dp2_direct
   with today_ticks, minimal and events_today: first pass, second pass, and inside it entity
   packets (field paths, value decoding) and row collection.
2. native (results/p1_profile_native.csv): `perf record -e cpu-clock` (software sampling, the
   only kind this machine allows) on dp2_direct today_ticks, self time per symbol, put in
   categories by symbol name (CATEGORIES).
3. python (results/p1_profile_python.csv): py-spy 0.4.1 `record --native` on today's full
   extraction (p1_worker today_full), each sample counted once under the p1_worker stage it
   belongs to (by the p1_worker line on its stack) and once under its leaf category.
Raw profiles go to data/demo_parsing/profile/ (never committed).
"""
import csv
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402

DP2 = HERE / "dp2_direct" / "target" / "release" / "dp2_direct"
WORKER = HERE / "p1_worker.py"
# The `perf` wrapper refuses a kernel it has no matching package for; the tool itself works.
PERF = os.environ.get("PERF") or next((str(p) for p in sorted(Path("/usr/lib/linux-tools").glob("*/perf"))), "perf")

# First match wins, on the symbol (native) or the leaf frame (Python).
CATEGORIES = [
    ("demoparser2 native code (wheel has no symbols)", r"demoparser2\.cpython"),
    ("snappy decompression", r"snap::|snappy"),
    ("protobuf decoding (prost)", r"prost::|::merge_field|decode_varint|csgoproto"),
    ("field paths (Huffman ops)", r"path_ops|parse_paths|FieldPath|huffman|do_op"),
    ("bit reading", r"Bitreader|read_nbits|read_u_bit_var|read_varint|read_boolean|bitreader"),
    ("value decoders", r"decoder|decode_|QuantizedFloat|read_bit_coord|decode_float|Decoder"),
    ("entity bookkeeping", r"update_entity|parse_packet_ents|create_new_entity|gather_extra_info|entities::|Entity"),
    ("row collection", r"collect_|find_prop|get_prop_from_ent|collect_data|create_output|combine_outputs|PropColumn|push_propinfo"),
    ("game events", r"game_events|parse_event|GameEvent"),
    ("string tables", r"string_table|stringtable"),
    ("hash maps", r"hashbrown|ahash|HashMap|hash::"),
    ("allocation and copying", r"malloc|free|realloc|memcpy|memmove|memset|alloc::|__rust_|_int_|cfree|mmap|munmap|page_fault|clear_page"),
    ("polars", r"polars"),
    ("arrow", r"arrow"),
    ("parquet", r"parquet"),
    ("pandas and numpy", r"pandas|numpy"),
    ("python interpreter", r"_PyEval|PyObject|_Py|libpython|python3"),
    ("kernel", r"\[k\]|kernel|do_syscall|entry_SYSCALL"),
]


def category(name: str) -> str:
    for label, pat in CATEGORIES:
        if re.search(pat, name):
            return label
    return "other"


def phases(demo: Path) -> list[dict]:
    rows = []
    for request in ("today_ticks", "minimal", "events_today"):
        env = {**os.environ, "CS2_PROF": "1"}
        r = subprocess.run([str(DP2), str(demo), request, "normal", str(HERE / "requests.json")],
                           capture_output=True, text=True, env=env, check=True)
        for line in r.stderr.splitlines():
            if not line.startswith("[prof]"):
                continue
            for name, value in re.findall(r"([A-Za-z_*() ]+?):\s*([\d.]+)s", line[6:]):
                rows.append({"demo": common.short_name(demo), "request": request,
                             "phase": name.strip(), "seconds": float(value)})
    return rows


def native(demo: Path, out: Path) -> list[dict]:
    data = out / "perf.data"
    subprocess.run([PERF, "record", "-q", "-e", "cpu-clock", "-F", "999", "-o", str(data), "--",
                    str(DP2), str(demo), "today_ticks", "normal", str(HERE / "requests.json")],
                   check=True, capture_output=True)
    rep = subprocess.run([PERF, "report", "-i", str(data), "--stdio", "--no-children", "--sort", "dso,symbol",
                          "--percent-limit", "0"], capture_output=True, text=True, check=True).stdout
    (out / "perf_report.txt").write_text(rep)
    shares: Counter = Counter()
    top = []
    for line in rep.splitlines():
        m = re.match(r"\s*([\d.]+)%\s+(\S+)\s+\[(.)\]\s+(.*)", line)
        if not m:
            continue
        pct, dso, kind, sym = float(m.group(1)), m.group(2), m.group(3), m.group(4).strip()
        label = "kernel" if kind == "k" else category(sym + " " + dso)
        shares[label] += pct
        top.append((pct, sym[:120], label))
    rows = [{"view": "category", "name": k, "share_pct": round(v, 2)} for k, v in shares.most_common()]
    rows += [{"view": "top symbol", "name": f"{s} ({lab})", "share_pct": p} for p, s, lab in sorted(top, reverse=True)[:25]]
    return rows


def stage_of_line() -> dict[int, str]:
    """p1_worker times each step with `t = stage("name", t)` right after it: a line belongs to the
    first stage() call at or below it."""
    lines = WORKER.read_text().splitlines()
    out, pending = {}, []
    for n, line in enumerate(lines, 1):
        pending.append(n)
        m = re.search(r'stage\("([a-z_]+)"', line)
        if m:
            for k in pending:
                out[k] = m.group(1)
            pending = []
    return out


def python(demo: Path, out: Path) -> list[dict]:
    raw = out / "pyspy_today_full.txt"
    subprocess.run(["uvx", "py-spy==0.4.1", "record", "--native", "--format", "raw", "-r", "100", "-o", str(raw),
                    "--", sys.executable, str(WORKER), str(demo), "today_full"], check=True, capture_output=True)
    lines = stage_of_line()
    by_stage: Counter = Counter()
    by_leaf: Counter = Counter()
    total = 0
    for line in raw.read_text(errors="replace").splitlines():
        stack, _, n = line.rpartition(" ")
        if not n.isdigit():
            continue
        n = int(n)
        total += n
        worker_lines = [int(x) for x in re.findall(r"p1_worker\.py:(\d+)\)", stack)]
        stage = lines.get(worker_lines[-1], "other") if worker_lines else "other"
        by_stage[stage] += n
        frames = stack.split(";")
        leaf = next((category(f) for f in reversed(frames) if category(f) != "other"), "other")
        by_leaf[leaf] += n
    rows = [{"view": "stage", "name": k, "share_pct": round(100 * v / total, 2)} for k, v in by_stage.most_common()]
    rows += [{"view": "leaf category", "name": k, "share_pct": round(100 * v / total, 2)} for k, v in by_leaf.most_common()]
    rows.append({"view": "samples", "name": "total", "share_pct": total})
    return rows


def write(name: str, rows: list[dict]) -> None:
    with (common.RESULTS / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("wrote", name)


def main() -> None:
    demo = common.set5()[1]
    out = common.SCRATCH / "profile"
    out.mkdir(parents=True, exist_ok=True)
    common.RESULTS.mkdir(exist_ok=True)
    write("p1_phases.csv", phases(demo))
    write("p1_profile_native.csv", native(demo, out))
    write("p1_profile_python.csv", python(demo, out))


if __name__ == "__main__":
    main()
