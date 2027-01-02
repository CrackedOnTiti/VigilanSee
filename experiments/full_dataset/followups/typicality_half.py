# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "scikit-learn==1.10.0"]
# ///
"""Part 4 of the follow-ups: the typicality learning curve (experiments/typicality/profile.py) on a subset
of the 250 maps that fits in memory.

On all 2,501 observations the profile step builds every pair of maps (3.1 million) and was stopped by
the memory limit at 13.5 GB (experiments/full_dataset/SUMMARY.md). Subset rule, fixed before the run
(committed before it):
  players    a seeded random half of the full-dataset players: the sorted player ids, permuted by numpy
             default_rng([0, 5]); the first ceil(n / 2) are kept, with all their maps. Nothing about a
             player is looked at to choose.
  method     experiments/typicality/run.py and profile.py unchanged, on those observations only: its
             main() setup (folds, draws, sampled pairs, transfer pairs) runs on the subset, so the folds,
             pairs and draws are those of a 315-player study, not a slice of the full run. The transfer
             test keeps the transfer players that fall in the half.
  how far    the curve stops where profile.py stops (the largest k with at least 20 genuine queries).
             subset.csv records the subset size, the largest k reached per variant and the peak memory.
If this half does not fit either, the next rule is a quarter (the first ceil(n / 4) of the same order),
and the files say which ran.

Usage (repo root, after experiments/tick_features/run.py --full-dataset has built its cache):
  uv run experiments/full_dataset/followups/typicality_half.py [--share 2] [--resamples 1000]
Writes experiments/full_dataset/followups/typicality_half/{auc,typicality,references,profiles,
profile_shares,subset}.csv.
"""
import argparse
import importlib.util
import math
import resource
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
EXP = ROOT / "experiments"

_spec = importlib.util.spec_from_file_location("typicality_run", EXP / "typicality" / "run.py")
ty = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ty)
tf = ty.tf


def subset_players(players: np.ndarray, share: int) -> np.ndarray:
    ids = np.unique(players)
    order = np.random.default_rng([tf.SEED, 5]).permutation(len(ids))
    return ids[order[:math.ceil(len(ids) / share)]]


def main(share: int, resamples: int) -> None:
    tf.use_full_dataset(EXP / "full_dataset")
    out = HERE / ("typicality_half" if share == 2 else f"typicality_1_in_{share}")
    load = tf.load_observations
    kept = {}

    def subset_load(*args, **kwargs):
        obs, features, tick = load(*args, **kwargs)
        keep = np.isin(obs["player"].to_numpy(), subset_players(obs["player"].to_numpy(), share))
        kept.update(players=len(np.unique(obs["player"])), observations=len(obs))
        rows = np.flatnonzero(keep)
        return (obs.iloc[rows].reset_index(drop=True), features.iloc[rows].reset_index(drop=True),
                [tick[i] for i in rows])

    tf.load_observations = subset_load
    ty.main(resamples, out)
    curve = pd.read_csv(out / "profiles.csv")
    obs, _, _ = subset_load()
    reached = {f"k_max {v}": int(curve.loc[curve["variant"] == v, "k"].max()) for v in ("all", "cross-match")}
    summary = {"share": f"1 in {share}", "players_all": kept["players"],
               "observations_all": kept["observations"], "players": obs["player"].nunique(),
               "observations": len(obs), "maps": obs["demo"].nunique(), **reached,
               "peak_rss_gb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20, 2)}
    pd.DataFrame([summary]).to_csv(out / "subset.csv", index=False)
    print(pd.DataFrame([summary]).to_string(index=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Typicality learning curve on a player subset, full dataset.")
    cli.add_argument("--share", type=int, default=2, help="keep 1 in SHARE players (2: the half)")
    cli.add_argument("--resamples", type=int, default=tf.RESAMPLES)
    args = cli.parse_args()
    main(args.share, args.resamples)
