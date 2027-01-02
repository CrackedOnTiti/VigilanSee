# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Time vigilansee-extract with the measurement protocol of ml/perf/measure.py (issue #62).

The protocol lives on the perf/measurement-protocol branch; this script does not copy it. It imports
that branch's measure.py from a checkout and reuses its demo set, sha256 check, warm-up, machine
record, CSV columns, medians and target check. Only the worker changes: each extraction is one
`vigilansee-extract <demo> --out <scratch>` process instead of a Python worker.

Usage (repo root, after `cargo build --release -p vigilansee-extract`):
  uv run vigilansee-extract/check/measure.py --protocol <perf checkout>/ml/perf/measure.py \
      [--binary target/release/vigilansee-extract] [--repetitions 3] [--label <machine>]

What differs from the Python measurement, by construction:
  blocks     none. The binary is timed as a whole: the "total" row only.
  wall_s     from spawn to exit, as the protocol's total row.
  cpu_s      the child's user + system time from os.wait4, as the protocol's total row.
  peak_rss_mb  the child's maximum resident set (ru_maxrss from os.wait4). The Python total row
             takes the highest block peak (VmHWM): both are the process high-water mark.
  batch_peak_rss_sum_mb, min_mem_available_mb  sampled every 100 ms, as the protocol does.
The demo set, its folder (<perf checkout>/data/perf/demos) and the held-out refusal are the
protocol's. Writes vigilansee-extract/check/results/<date>_<label>.csv with the protocol's columns
(demoparser2 holds the demoparser tag used by the binary).
"""
import argparse
import csv
import datetime as dt
import importlib.util
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
DEMOPARSER_TAG = "v0.42.2 (parser crate)"


def load_protocol(path: Path):
    spec = importlib.util.spec_from_file_location("perf_measure", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_batch(m, binary: Path, dems: list[Path], out: Path) -> tuple[list[dict], dict]:
    """One vigilansee-extract process per demo, all started at once, as m.run_batch does."""
    out.mkdir(parents=True, exist_ok=True)
    procs = []
    start = time.time()
    for dem in dems:
        m.check_not_held_out(str(dem))
        spawned = time.time()
        errors = (out / f"{dem.stem}.stderr").open("w+")
        proc = subprocess.Popen([str(binary), str(dem), "--out", str(out)], stdout=subprocess.DEVNULL, stderr=errors)
        procs.append((proc, spawned, errors, dem))
    peak_sum, min_available, done = 0.0, m.mem_available_mb(), threading.Event()

    def sample() -> None:
        nonlocal peak_sum, min_available
        while not done.is_set():
            peak_sum = max(peak_sum, sum(m.rss_mb(p.pid) for p, _, _, _ in procs))
            min_available = min(min_available, m.mem_available_mb())
            done.wait(0.1)

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    records = [None] * len(procs)

    def wait(i: int) -> None:
        proc, spawned, errors, dem = procs[i]
        _, status, usage = os.wait4(proc.pid, 0)
        ended = time.time()
        proc.returncode = os.waitstatus_to_exitcode(status)
        errors.seek(0)
        stderr = errors.read()
        errors.close()
        record = {"wall_s": ended - spawned, "cpu_s": usage.ru_utime + usage.ru_stime,
                  "peak_rss_mb": usage.ru_maxrss / 1024, "status": "ok"}
        if proc.returncode != 0:
            record["status"] = f"error: exit {proc.returncode}: {stderr.strip()[-200:]}"[:300]
        else:
            ident = m_ident(dem)
            for name, key in (("ticks", "tick_rows"), ("events", "event_rows"), ("demo", "player_rows")):
                record[key] = pq.ParquetFile(out / ident / f"{name}.parquet").metadata.num_rows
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


def m_ident(dem: Path) -> Path:
    """<match>/<map_game> of a single-file demo (the demo set has no split maps)."""
    return Path(dem.parent.name) / dem.stem


def total_rows(m, records: list[dict], batch: dict, rows: list[dict], common: dict) -> list[dict]:
    """The protocol's total rows (m.rows_of), with the binary's own peak, since it has no blocks."""
    out = m.rows_of([r | {"blocks": {}} for r in records], batch, rows, common, None)
    for row, record in zip(out, records, strict=True):
        row["peak_rss_mb"] = record["peak_rss_mb"]
    return out


def main(protocol: Path, binary: Path, repetitions: int, label: str) -> Path:
    m = load_protocol(protocol)
    rows = m.demo_set()
    print("checking sha256 of the demo set (also warms the page cache)", flush=True)
    m.check_files(rows)
    dems = [row["path"] for row in rows]
    now = dt.datetime.now(dt.UTC)
    run = now.strftime("%Y-%m-%dT%H%M%SZ")
    common = m.machine() | {"run": run, "date": now.date().isoformat(), "label": label, "price_per_hour": None,
                            "currency": "", "demoparser2": DEMOPARSER_TAG}
    # The commit is this repository's, not the protocol checkout's.
    here = lambda *a: subprocess.run(["git", *a], cwd=HERE, capture_output=True, text=True).stdout.strip()  # noqa: E731
    common |= {"git_commit": here("rev-parse", "--short", "HEAD"),
               "git_dirty": bool(here("status", "--porcelain", "--untracked-files=no"))}
    scratch = m.SCRATCH.parent / "out-rust" / run  # next to the protocol's own scratch folder
    print("warm-up: one untimed extraction of the first demo", flush=True)
    run_batch(m, binary, dems[:1], scratch / "warmup")
    table = []
    for rep in range(1, repetitions + 1):
        for scenario in ("alone", "five"):
            batches = [[i] for i in range(len(dems))] if scenario == "alone" else [list(range(len(dems)))]
            for index in batches:
                records, batch = run_batch(m, binary, [dems[i] for i in index], scratch / f"{scenario}-{rep}")
                part = total_rows(m, records, batch, [rows[i] for i in index],
                                  common | {"scenario": scenario, "repetition": rep})
                table += part
                for r in part:
                    print(f"  rep {rep} {scenario:5} {r['demo']:34} {r['wall_s']:6.1f} s  cpu {r['cpu_s']:6.1f} s  "
                          f"peak {r['peak_rss_mb']:6.0f} MB  {r['status']}", flush=True)
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{common['date']}_{label}.csv"
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=m.COLUMNS)
        writer.writeheader()
        writer.writerows(m.rounded({k: r.get(k) for k in m.COLUMNS}) for r in table)
    print("\n".join(m.summary(table, [row["map_game"] for row in rows])))
    print(f"Written: {path}")
    return path


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Time vigilansee-extract with the #62 protocol.")
    cli.add_argument("--protocol", type=Path, required=True, help="ml/perf/measure.py of a perf/measurement-protocol checkout")
    cli.add_argument("--binary", type=Path, default=Path("target/release/vigilansee-extract"))
    cli.add_argument("--repetitions", type=int, default=3)
    cli.add_argument("--label", default="machine")
    args = cli.parse_args()
    main(args.protocol, args.binary.resolve(), args.repetitions, args.label)
