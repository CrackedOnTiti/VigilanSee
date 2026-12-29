# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1"]
# ///
"""Step 5 of the full-dataset rebuild: how the intervals narrow against the 14-map V1 results.

For each rerun folder, every (test, feature set) row of experiments/full_dataset/<folder>/results.csv next
to the same row of experiments/<folder>/v1/results.csv (the 14 maps, fixed button timing): value, 95%
interval and its width, for AUC and detect@5%, and for the paired difference against habits,buy where the
file has one. width_ratio = new width / old width (below 1: narrower). Rows only one side has are kept
with the other side empty.

Writes experiments/full_dataset/narrowing.csv.

Usage (repo root): uv run experiments/full_dataset/compare.py
"""
from pathlib import Path

import pandas as pd

HERE = Path("experiments/full_dataset")
FOLDERS = ["tick_features", "per_map_norm", "behaviour_only"]
KEYS = ["test", "features"]
METRICS = ["auc", "detect", "d_auc", "d_detect"]


def side(path: Path, tag: str) -> pd.DataFrame:
    table = pd.read_csv(path)
    keep = KEYS + [c for c in ("pos", "pos_players") if c in table]
    for m in METRICS:
        if m in table:
            table[f"{m}_width"] = table[f"{m}_hi"] - table[f"{m}_lo"]
            keep += [m, f"{m}_lo", f"{m}_hi", f"{m}_width"]
    return table[keep].rename(columns={c: f"{tag}_{c}" for c in keep if c not in KEYS})


def main() -> None:
    rows = []
    for folder in FOLDERS:
        new, old = HERE / folder / "results.csv", Path("experiments") / folder / "v1" / "results.csv"
        if not new.exists() or not old.exists():
            print(f"  {folder}: skipped, {new if not new.exists() else old} missing")
            continue
        both = side(new, "new").merge(side(old, "old"), on=KEYS, how="outer").assign(folder=folder)
        for m in METRICS:
            if f"new_{m}_width" in both and f"old_{m}_width" in both:
                both[f"{m}_width_ratio"] = both[f"new_{m}_width"] / both[f"old_{m}_width"]
        rows.append(both)
    table = pd.concat(rows, ignore_index=True)
    table = table[["folder", *KEYS, *[c for c in table.columns if c not in ("folder", *KEYS)]]]
    table.round(4).to_csv(HERE / "narrowing.csv", index=False)
    print(f"Written: {HERE / 'narrowing.csv'} ({len(table)} rows)")


if __name__ == "__main__":
    main()
