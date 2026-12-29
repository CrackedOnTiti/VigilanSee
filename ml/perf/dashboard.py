# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = []
# ///
"""Build ml/perf/dashboard.html from the CSV files of ml/perf/results/ (written by measure.py).

The page is dashboard_template.html with the measurements put in place of its /*DATA*/[] marker.

Usage (repo root): uv run ml/perf/dashboard.py [--out ml/perf/dashboard.html]

The page is one static file: plain HTML and JavaScript, the measurements embedded in it, no server,
no network request, no external library. Open it with a browser from disk.
One block per stage (start, read, parse, transform, validate, write, total). Clicking a block shows
its details for the chosen run and scenario: time per demo, CPU time, peak RAM, per demo, and the
history of every run in the folder. Values are medians over the repetitions.
"""
import argparse
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
NUMBERS = {"wall_s", "cpu_s", "peak_rss_mb", "demo_mb", "batch_wall_s", "batch_peak_rss_sum_mb",
           "min_mem_available_mb", "demos_per_hour", "price_per_hour", "cost_per_demo", "tick_rows",
           "event_rows", "player_rows", "repetition", "n_parallel", "logical_cpus", "ram_gib"}


def load(folder: Path) -> list[dict]:
    rows = []
    for path in sorted(folder.glob("*.csv")):
        with path.open(newline="") as f:
            for row in csv.DictReader(f):
                for key in NUMBERS & row.keys():
                    row[key] = float(row[key]) if row[key] not in ("", None) else None
                row["file"] = path.name
                rows.append(row)
    return rows


def build(rows: list[dict]) -> str:
    data = json.dumps(rows, separators=(",", ":")).replace("</", "<\\/")
    return PAGE.replace("/*DATA*/[]", data)


PAGE = (HERE / "dashboard_template.html").read_text()  # plain HTML and JavaScript


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Build the static performance page.")
    cli.add_argument("--results", type=Path, default=RESULTS)
    cli.add_argument("--out", type=Path, default=HERE / "dashboard.html")
    args = cli.parse_args()
    rows = load(args.results)
    args.out.write_text(build(rows))
    print(f"Written: {args.out} ({len(rows)} rows from {len({r['file'] for r in rows})} file(s))")
