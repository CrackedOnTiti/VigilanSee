# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Compare the habits and buy vectors of two extractions: experiments/tick_features/fingerprints.py
run with --command-buttons (the settings of the full-dataset research) and the fingerprint file of
the Rust extractor.

Usage (repo root):
  uv run experiments/tick_features/fingerprints.py <demos> --command-buttons --out <python out>
  target/release/vigilansee-extract <demos> --out <rust out>
  uv run vigilansee-extract/check/compare_fingerprint.py --python <python out> --rust <rust out> \
      [--out vigilansee-extract/check/fingerprint_comparison.csv]

<python out> holds <match>__<stem>.csv; <rust out> holds <match>/<map_game>/fingerprint[-pN].parquet.
One row per demo and column (player, name, team, then every habits. and buy. column):
  players     roster sizes of both files; the rosters must hold the same players in the same order
  mismatches  players whose value differs. Numbers are compared bit for bit, and a missing value
              (NaN in the CSV, null in Parquet) only equals a missing value. A buy column that a
              CSV lacks (no player bought from that group) is all missing.
  max_abs_diff  largest absolute difference where both values are present
  status      ok when the rosters and every value are equal
SteamIDs are not written: mismatching players are shown by their row number.
Exit code 1 when any row is not ok.
"""
import argparse
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HABITS = ["reload_per_min", "inspect_per_min", "use_per_min", "jumps_per_min", "crouch_per_min",
          "switch_per_min", "walk_frac", "back_frac", "strafe_only_frac", "w_plus_strafe_frac",
          "knife_out_frac", "clip_at_reload"]
BUY = ["rank_armor", "rank_defuser", "rank_fire", "rank_flash", "rank_he", "rank_smoke",
       "first_delay_s", "gap_s"]
NUMBERS = [f"habits.{c}" for c in HABITS] + [f"buy.{c}" for c in BUY]


def rust_path(root: Path, stem: str) -> Path:
    """<match>__<map_game>[-pN] -> <root>/<match>/<map_game>/fingerprint[-pN].parquet."""
    match, demo = stem.split("__", 1)
    part = re.search(r"-p(\d+)$", demo)
    map_game = re.sub(r"-p\d+$", "", demo)
    return root / match / map_game / f"fingerprint{f'-p{int(part[1])}' if part else ''}.parquet"


def compare(stem: str, py: pd.DataFrame, rs: pd.DataFrame) -> list[dict]:
    rows = []
    same_roster = list(py["player"]) == list(rs["player"])
    base = {"demo": stem, "players_python": len(py), "players_rust": len(rs)}
    rows.append({**base, "column": "player", "mismatches": 0 if same_roster else -1,
                 "max_abs_diff": "", "example": "",
                 "status": "ok" if same_roster else "different rosters"})
    if not same_roster:
        return rows
    for column in ["name", "team"]:
        a, b = py[column].astype(object), rs[column].astype(object)
        differ = [i for i, (x, y) in enumerate(zip(a, b, strict=True))
                  if not ((pd.isna(x) and pd.isna(y)) or x == y)]
        rows.append({**base, "column": column, "mismatches": len(differ), "max_abs_diff": "",
                     "example": f"row {differ[0]}" if differ else "",
                     "status": "ok" if not differ else "values differ"})
    for column in NUMBERS:
        a = py[column].to_numpy(float) if column in py else np.full(len(py), np.nan)
        b = rs[column].to_numpy(float)
        both = np.isfinite(a) & np.isfinite(b)
        differ = (np.isnan(a) != np.isnan(b)) | (both & (a.view(np.int64) != b.view(np.int64)))
        diff = float(np.abs(a[both] - b[both]).max()) if both.any() else 0.0
        first = int(np.flatnonzero(differ)[0]) if differ.any() else None
        rows.append({**base, "column": column, "mismatches": int(differ.sum()), "max_abs_diff": diff,
                     "example": "" if first is None else f"row {first}: {a[first]!r} vs {b[first]!r}",
                     "status": "ok" if not differ.any() else "values differ"})
    return rows


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cli.add_argument("--python", type=Path, required=True)
    cli.add_argument("--rust", type=Path, required=True)
    cli.add_argument("--out", type=Path, default=Path("vigilansee-extract/check/fingerprint_comparison.csv"))
    args = cli.parse_args()
    rows = []
    for csv in sorted(args.python.glob("*.csv")):
        path = rust_path(args.rust, csv.stem)
        py = pd.read_csv(csv, dtype={"player": str})
        if not path.is_file():
            rows.append({"demo": csv.stem, "column": "player", "status": "only in python",
                         "players_python": len(py), "players_rust": 0})
            continue
        rows.extend(compare(csv.stem, py, pd.read_parquet(path)))
    if not rows:
        print("no fingerprint CSV found", file=sys.stderr)
        return 1
    table = pd.DataFrame(rows)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(args.out, index=False)
    bad = table[table["status"] != "ok"]
    demos = table["demo"].nunique()
    print(f"{demos} demos, {len(table)} rows, {len(bad)} not ok; written to {args.out}")
    if len(bad):
        print(bad.to_string(index=False))
    return 1 if len(bad) else 0


if __name__ == "__main__":
    sys.exit(main())
