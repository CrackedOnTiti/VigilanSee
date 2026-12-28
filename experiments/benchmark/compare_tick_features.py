# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5"]
# ///
"""Do the benchmark's count-group rows agree with experiments/tick_features/ on the same 14 maps? (#96)

The pairwise row of the benchmark (Zhang Test A) is the closest to tick_features' test "all": one map
against one map, identity-disjoint folds, 9 negatives per positive, each group's distance standardised on
training pairs, the mean of the groups. The two differ in their folds (6 against 5), their pair draws
and where the standardisation pairs come from, so the values are not expected to be equal. Two checks per
metric: the benchmark's point inside tick_features' 95% interval (bench_in_tick), and the reverse
(tick_in_bench). habits,buy runs the benchmark's old code, so its gap shows the protocol's own offset.

Inputs: data/v1/fingerprints (habits,buy of the 14 maps) and data/counts (ml/counts.py on data/v1/ticks).
Output: experiments/benchmark/tick_features_check.csv, next to experiments/tick_features/v1/results.csv.

Usage (repo root): uv run experiments/benchmark/compare_tick_features.py
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ml"))
import benchmark as bm

TICK = Path("experiments/tick_features/v1/results.csv")
OUT = Path("experiments/benchmark/tick_features_check.csv")
FINGERPRINTS, COUNTS = "data/v1/fingerprints", "data/counts"
SETS = {  # tick_features label -> benchmark feature set
    "habits,buy": "habits,buy",
    "pitch": "pitch",
    "inspect": "inspect",
    "jump": "jump",
    "movement": "movement",
    "tick without routes": "pitch,inspect,jump,movement",
    "habits,buy + pitch": "habits,buy,pitch",
    "habits,buy + inspect": "habits,buy,inspect",
    "habits,buy + jump": "habits,buy,jump",
    "habits,buy + movement": "habits,buy,movement",
    "habits,buy + jump + movement": "habits,buy,jump,movement",
    "habits,buy + jump + movement + inspect": "habits,buy,jump,movement,inspect",
}


def main() -> None:
    tick = pd.read_csv(TICK)
    tick = tick[tick["test"] == "all"].set_index("features")
    rows = []
    for label, features in SETS.items():
        s = bm.Settings(features, bm.SEED, bm.RESAMPLES, FINGERPRINTS, COUNTS)
        records, _ = bm.zhang_task((("zhang-a",), ("global",), s))
        found = {r["metric"]: r for r in records}
        row = {"tick_features": label, "benchmark": features}
        for metric, column in (("auc", "auc"), ("detect", "detect")):
            ours, theirs = found[metric], tick.loc[label]
            value, lo, hi = ours["value"], ours["player_lo"], ours["player_hi"]
            t_value, t_lo, t_hi = theirs[column], theirs[f"{column}_lo"], theirs[f"{column}_hi"]
            row |= {f"bench_{column}": round(value, 4), f"bench_{column}_lo": round(lo, 4),
                    f"bench_{column}_hi": round(hi, 4), f"tick_{column}": t_value,
                    f"tick_{column}_lo": t_lo, f"tick_{column}_hi": t_hi,
                    f"{column}_bench_in_tick": bool(t_lo <= value <= t_hi),
                    f"{column}_tick_in_bench": bool(lo <= t_value <= hi)}
        row |= {"bench_positives": found["auc"]["positives"], "bench_negatives": found["auc"]["negatives"],
                "tick_pos": tick.loc[label, "pos"], "tick_neg": tick.loc[label, "neg"]}
        rows.append(row)
        print(f"  {label}: AUC {row['bench_auc']} vs {row['tick_auc']}, inside: "
              f"{row['auc_bench_in_tick']}, {row['auc_tick_in_bench']}", file=sys.stderr, flush=True)
    pd.DataFrame(rows).to_csv(OUT, index=False)
    print(f"Written: {OUT}")


if __name__ == "__main__":
    main()
