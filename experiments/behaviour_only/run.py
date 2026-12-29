# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Behaviour only: how well do the groups that key bindings and config don't set identify a player?

jump and buy partly come from binds and game config (GROUP_KIND in experiments/tick_features/run.py).
Someone playing on another person's account with the same config inherits them, so for account sharing
the honest number leaves them out. habits,buy is one distance in the tick-features run; here habits gets
its own distance, fitted the same way on the habits.* columns only.

Same protocol, data, pairs, folds, seeds and bootstrap draws as experiments/tick_features/run.py: this
script imports it and repeats its main() setup in the same order. The baseline and best-set rows must
come out identical to experiments/tick_features/results.csv.

Usage (repo root, after experiments/tick_features/run.py has built its cache):
  uv run experiments/behaviour_only/run.py [--resamples 1000]
Writes experiments/behaviour_only/{results,transfer_ranks,paired_inspect}.csv. paired_inspect.csv: each
set with inspect minus the same set without it, on the same pairs and bootstrap draws.
"""
import argparse
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("tick_features_run", HERE.parent / "tick_features" / "run.py")
tf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tf)

BASELINE, BEST = tf.BASELINE, "habits,buy + jump + movement + inspect"
# Fixed before any result was seen. pitch and routes are computed by the current code, so the behaviour
# sets come with and without them; routes only exist for two maps of the same map name. Inspect starts one
# tick late on the patch 14160 maps (inspect_lag.csv), so every behaviour set also runs without it.
SETS = {
    BASELINE: [BASELINE],
    BEST: [BASELINE, "jump", "movement", "inspect"],
    "habits": ["habits"],
    "habits + movement + inspect": ["habits", "movement", "inspect"],
    "habits + movement": ["habits", "movement"],
    "habits + movement + inspect + pitch + routes": ["habits", "movement", "inspect", "pitch", "routes"],
    "habits + movement + pitch + routes": ["habits", "movement", "pitch", "routes"],
}
# (with inspect, without inspect): the paired difference that measures what inspect adds
INSPECT_PAIRS = [("habits + movement + inspect", "habits + movement"),
                 ("habits + movement + inspect + pitch + routes", "habits + movement + pitch + routes")]


def kind(members: list[str]) -> str:
    return "behaviour" if tf.kinds(members) == {"behaviour"} else "config + behaviour"


def delta_text(r: pd.Series, p: str) -> str:
    return (f"AUC {r[p + 'auc']:+.3f} ({r[p + 'auc_lo']:+.3f} to {r[p + 'auc_hi']:+.3f}), "
            f"detect {r[p + 'detect']:+.0%} ({r[p + 'detect_lo']:+.0%} to {r[p + 'detect_hi']:+.0%})")


def main(resamples: int, out: Path = HERE) -> None:
    obs, features, tick = tf.load_observations()
    ids, player = np.unique(obs["player"], return_inverse=True)
    fold_of = np.random.default_rng([tf.SEED, 1]).permutation(len(ids)) % tf.FOLDS
    fold = fold_of[player]
    both = tf.Baseline(features, player)
    habits = tf.Baseline(features[[c for c in features.columns if c.startswith("habits.")]], player)
    rng = np.random.default_rng(tf.SEED)
    draws = rng.multinomial(len(ids), np.full(len(ids), 1 / len(ids)), resamples).astype(float)
    print(f"{len(obs)} observations, {len(ids)} players, {obs['demo'].nunique()} maps")

    tests = {"all": tf.sample_pairs(obs, rng, cross_match=False),
             "cross-match": tf.sample_pairs(obs, rng, cross_match=True),
             "transfer": tf.transfer_pairs(obs)}
    raw = {name: tf.group_distances(p, obs, tick, both, fold) for name, p in tests.items()}
    raw_h = {name: tf.group_distances(p, obs, tick, habits, fold) for name, p in tests.items()}
    results, ranks, inspect_rows = [], [], []
    for name, pairs in tests.items():
        ref = "all" if name == "transfer" else name  # as in tick_features: transfer is standardised on 'all'
        z = tf.standardised(raw[name], pairs, tests[ref], raw[ref], fold)
        z["habits"] = tf.standardised(raw_h[name], pairs, tests[ref], raw_h[ref], fold)[BASELINE]
        single = raw[name].assign(habits=raw_h[name][BASELINE])
        a, b, same = (pairs[c].to_numpy() for c in ("a", "b", "same"))
        on = {"same": same, "pa": player[a], "pb": player[b], "draws": draws}
        distances = {label: tf.set_distance(z, members) if len(members) > 1 else single[members[0]].to_numpy()
                     for label, members in SETS.items()}
        for label, members in SETS.items():
            row = {"test": name, "features": label, "kind": kind(members),
                   **tf.measure(distances[label], **on)}
            if label != BASELINE:
                row |= tf.paired(distances[label], distances[BASELINE], **on)
            if label not in (BASELINE, BEST):
                vs_best = tf.paired(distances[label], distances[BEST], **on)
                row |= {k.replace("d_", "vs_best_", 1): v for k, v in vs_best.items()}
            results.append(row)
            if name == "transfer":
                ranks.append(tf.transfer_ranks(pairs, distances[label], obs).assign(features=label))
        for with_inspect, without in INSPECT_PAIRS:
            inspect_rows.append({"test": name, "with": with_inspect, "without": without,
                                 **tf.paired(distances[with_inspect], distances[without], **on)})
    table = pd.DataFrame(results)
    rank_table = pd.concat(ranks, ignore_index=True)
    out.mkdir(parents=True, exist_ok=True)
    table.round(4).to_csv(out / "results.csv", index=False)
    rank_table.to_csv(out / "transfer_ranks.csv", index=False)
    pd.DataFrame(inspect_rows).round(4).to_csv(out / "paired_inspect.csv", index=False)

    show = table.assign(
        AUC=lambda t: t.apply(lambda r: f"{r.auc:.3f} ({r.auc_lo:.3f}-{r.auc_hi:.3f})", axis=1),
        detect=lambda t: t.apply(lambda r: f"{r.detect:.0%} ({r.detect_lo:.0%}-{r.detect_hi:.0%})", axis=1))
    for value in ("AUC", "detect"):
        print(show.pivot(index="features", columns="test", values=value).reindex(list(SETS)).to_string())
    print(table.groupby("test")[["pos", "neg", "pos_players", "players"]].max().to_string())
    for prefix, label in (("d_", "vs habits,buy"), ("vs_best_", f"vs {BEST}")):
        sub = table.dropna(subset=[f"{prefix}auc"])
        print(label)
        print(sub.assign(delta=lambda t, p=prefix: t.apply(lambda r: delta_text(r, p), axis=1))
              .pivot(index="features", columns="test", values="delta").to_string())
    summary = rank_table.groupby(["features", "player"])["rank"].mean().unstack()
    summary["mean rank"] = rank_table.groupby("features")["rank"].mean()
    summary["candidates"] = rank_table.groupby("features")["candidates"].median()
    print(summary.reindex(list(SETS)).round(1).to_string())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Behaviour-only feature sets on the 14 dev maps.")
    cli.add_argument("--resamples", type=int, default=tf.RESAMPLES)
    cli.add_argument("--v1", action="store_true", help="V1 rerun, see experiments/V1_RERUN.md")
    cli.add_argument("--full-dataset", action="store_true",
                     help="the full dataset, see experiments/full_dataset/SUMMARY.md")
    args = cli.parse_args()
    if args.v1 and args.full_dataset:
        cli.error("--v1 and --full-dataset are two data sets: choose one")
    out = tf.use_v1(HERE) if args.v1 else tf.use_full_dataset(HERE) if args.full_dataset else HERE
    main(args.resamples, out)
