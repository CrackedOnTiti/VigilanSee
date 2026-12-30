# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "scikit-learn==1.10.0"]
# ///
"""Typicality score: how unusual is this pair, compared with how much genuine pairs vary?

typicality(pair) = share of genuine training pairs whose distance is strictly smaller than the pair's
distance. 0.5 is an ordinary game for that player; 0.97 means only 3% of genuine pairs ever look this
different. The product shows 1 - typicality. It is not a probability: it needs no assumption about how
often accounts are shared.

Fixed before any result was seen (both jobs):
  distance     the equal-weight best set, habits,buy + jump + movement + inspect, standardised
               fold-disjointly exactly as in experiments/tick_features/ (via learned_weights.fold_frames).
  references   fitted per pair of folds (fa, fb) of the evaluated pairs, on the genuine training pairs only:
               reference pairs whose players are all outside fa and fb, with distances standardised by
               the training pairs' mean / std. Training pairs: the test's own sampled pairs, and the 'all'
               pairs for the transfer test (as the standardisation does).
  context      two references, by the evaluated pair's context: same-map pairs (same map name) and
               different-map pairs. A context with no genuine training pair gives no score (no fallback);
               the reference sizes are reported. Control: one pooled reference over both contexts.
  checks       honesty: share of held-out genuine pairs with typicality above 0.90, 0.95 and 0.99 (should
               be near 10%, 5%, 1%); separation: share of impostor pairs above the same cut-offs; both
               with identity-bootstrap 95% intervals (learned_weights.weights_of). AUC of the typicality
               against the AUC of the distance, with the paired difference.
  profiles     profile.py. For a query map and a candidate player, the profile is k of the candidate's
               maps, k = 1, 2, 3, ...; profile distance = mean of the k map-to-map distances between the
               query and those maps. Map-to-map distance: the distance above for every pair of maps,
               standardised against the 'all' sampled pairs, as the transfer test is. Genuine: the query's
               own player; impostors: every other player with k eligible maps. Two variants, as the pair
               tests: 'all' (any map but the query itself) and 'cross-match' (only maps from other matches
               than the query's). One k-subset per (variant, k, query, candidate), drawn with numpy
               default_rng([0, 3, variant, k, query, candidate]), so a subset never depends on the order of
               the loops. Typicality against one pooled reference per pair of folds (a profile spans several
               maps, so no map context): the genuine profiles, built the same way, of the players outside
               those folds, from their map distances as standardised without those folds. Same checks and
               the AUC of the profile distance per k, with the players and queries left at each k. k stops at
               the largest value with at least 20 genuine queries.
Same data, pairs, folds, seeds and bootstrap draws as experiments/tick_features/run.py. The numbers use the
current extraction (FIRE and inspect one tick late on the patch 14141 and 14160 maps) and will be rerun
once that fix lands.

Usage (repo root, after experiments/tick_features/run.py has built its cache):
  uv run experiments/typicality/run.py [--resamples 1000]
Writes experiments/typicality/{auc,typicality,references,profiles,profile_shares}.csv.
"""
import argparse
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("learned_weights_run",
                                               HERE.parent / "learned_weights" / "run.py")
lw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lw)
tf = lw.tf

BEST = tf.FEATURE_SETS[lw.BEST]
CUTS = (0.90, 0.95, 0.99)
CONTEXTS = {True: "same map", False: "different maps"}
SCORES = ("by context", "pooled")


def typicality(distance: np.ndarray, genuine: np.ndarray) -> np.ndarray:
    """Share of the genuine reference distances strictly smaller than each distance (NaN with no
    reference, or for a missing distance)."""
    ref = np.sort(genuine[np.isfinite(genuine)])
    out = np.full(len(distance), np.nan)
    ok = np.isfinite(distance)
    if len(ref):
        out[ok] = np.searchsorted(ref, distance[ok], side="left") / len(ref)
    return out


def fold_typicality(dist: pd.DataFrame, pairs: pd.DataFrame, reference: pd.DataFrame, ref_dist: pd.DataFrame,
                    fold: np.ndarray, *, maps: np.ndarray) -> tuple[pd.DataFrame, list[dict]]:
    """Distance and typicality (by context and pooled) of every evaluated pair, and the size of each
    reference. Every reference for a pair from folds (fa, fb) holds only training pairs whose players are
    all outside fa and fb (learned_weights.fold_frames)."""
    same_map = maps[pairs["a"]] == maps[pairs["b"]]
    ref_same_map = pd.Series(maps[reference["a"]] == maps[reference["b"]], index=reference.index)
    out = pd.DataFrame(np.nan, index=dist.index, columns=["distance", *SCORES])
    sizes = []
    for fa, fb, rows, y, ref, z_eval, z_train in lw.fold_frames(dist, pairs, reference, ref_dist, fold):
        d_eval = tf.set_distance(z_eval, BEST)
        d_train = tf.set_distance(z_train, BEST)
        context = ref_same_map.loc[ref.index].to_numpy()
        out.loc[rows, "distance"] = d_eval
        out.loc[rows, "pooled"] = typicality(d_eval, d_train[y])
        sizes.append({"fa": fa, "fb": fb, "reference": "pooled", "genuine_pairs": int(y.sum())})
        for flag, label in CONTEXTS.items():
            here = same_map[rows] == flag
            index = out.index[rows][here]
            out.loc[index, "by context"] = typicality(d_eval[here], d_train[y & (context == flag)])
            sizes.append({"fa": fa, "fb": fb, "reference": label,
                          "genuine_pairs": int((y & (context == flag)).sum()), "evaluated": int(here.sum())})
    return out, sizes


def shares(score: np.ndarray, *, same: np.ndarray, pa: np.ndarray, pb: np.ndarray,
           draws: np.ndarray) -> list[dict]:
    """Share of genuine and of impostor pairs above each cut-off, with 95% identity-bootstrap intervals,
    on the pairs that have a score."""
    keep = np.isfinite(score)
    s, sc = same[keep], score[keep]
    w = lw.weights_of(s, pa[keep], pb[keep], draws)
    rows = []
    for label, cls in (("genuine", s), ("impostor", ~s)):
        for cut in CUTS:
            above = sc > cut
            with np.errstate(invalid="ignore", divide="ignore"):
                reps = (w[:, cls] * above[cls]).sum(axis=1) / w[:, cls].sum(axis=1)
            lo, hi = np.nanpercentile(reps, [2.5, 97.5]) if np.isfinite(reps).any() else (np.nan, np.nan)
            share = float(above[cls].mean()) if cls.any() else np.nan
            rows.append({"class": label, "cut": cut, "share": share, "share_lo": lo,
                         "share_hi": hi, "pairs": int(cls.sum())})
    return rows


def setup(resamples: int) -> dict:
    """tick_features' main() setup, in the same order: observations, folds, bootstrap draws, sampled pairs."""
    obs, features, tick = tf.load_observations()
    ids, player = np.unique(obs["player"], return_inverse=True)
    fold_of = np.random.default_rng([tf.SEED, 1]).permutation(len(ids)) % tf.FOLDS
    fold = fold_of[player]
    base = tf.Baseline(features, player)
    rng = np.random.default_rng(tf.SEED)
    draws = rng.multinomial(len(ids), np.full(len(ids), 1 / len(ids)), resamples).astype(float)
    tests = {"all": tf.sample_pairs(obs, rng, cross_match=False),
             "cross-match": tf.sample_pairs(obs, rng, cross_match=True),
             "transfer": tf.transfer_pairs(obs)}
    raw = {name: tf.group_distances(p, obs, tick, base, fold) for name, p in tests.items()}
    return {"obs": obs, "tick": tick, "player": player, "fold": fold, "base": base, "draws": draws,
            "tests": tests, "raw": raw}


def main(resamples: int, out: Path = HERE) -> None:
    run = setup(resamples)
    obs, player, fold, draws = (run[k] for k in ("obs", "player", "fold", "draws"))
    tests, raw = run["tests"], run["raw"]
    print(f"{len(obs)} observations, {len(np.unique(player))} players, {obs['demo'].nunique()} maps")
    maps = obs["map"].to_numpy()
    aucs, rows, sizes = [], [], []
    for name, pairs in tests.items():
        ref = "all" if name == "transfer" else name
        scored, size = fold_typicality(raw[name], pairs, tests[ref], raw[ref], fold, maps=maps)
        sizes += [{"test": name, **s} for s in size]
        a, b, same = (pairs[c].to_numpy() for c in ("a", "b", "same"))
        on = {"same": same, "pa": player[a], "pb": player[b], "draws": draws}
        distance = scored["distance"].to_numpy()
        aucs.append({"test": name, "score": "distance", **tf.measure(distance, **on)})
        for label in SCORES:
            score = scored[label].to_numpy()
            aucs.append({"test": name, "score": f"typicality, {label}", **tf.measure(score, **on),
                         **tf.paired(score, distance, **on)})
            rows += [{"test": name, "reference": label, **r} for r in shares(score, **on)]
    out.mkdir(parents=True, exist_ok=True)
    auc = pd.DataFrame(aucs)
    auc.round(4).to_csv(out / "auc.csv", index=False)
    table = pd.DataFrame(rows)
    table.round(4).to_csv(out / "typicality.csv", index=False)
    pd.DataFrame(sizes).to_csv(out / "references.csv", index=False)
    columns = ["test", "score", "auc", "auc_lo", "auc_hi", "pos", "neg", "d_auc"]
    print(auc[columns].round(4).to_string(index=False))
    print(table.round(3).to_string(index=False))
    spec = importlib.util.spec_from_file_location("typicality_profile", HERE / "profile.py")
    profile = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(profile)
    curve, curve_shares = profile.main(run, out)
    print(curve[["variant", "k", "auc", "auc_lo", "auc_hi", "pos", "neg", "pos_players", "reference_min"]]
          .round(3).to_string(index=False))
    print(curve_shares.round(3).to_string(index=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Typicality score with fold-fitted references, 14 dev maps.")
    cli.add_argument("--resamples", type=int, default=tf.RESAMPLES)
    cli.add_argument("--v1", action="store_true", help="V1 rerun, see experiments/V1_RERUN.md")
    cli.add_argument("--full-dataset", action="store_true",
                     help="the full dataset, see experiments/full_dataset/SUMMARY.md")
    args = cli.parse_args()
    if args.v1 and args.full_dataset:
        cli.error("--v1 and --full-dataset are two data sets: choose one")
    out = tf.use_v1(HERE) if args.v1 else tf.use_full_dataset(HERE) if args.full_dataset else HERE
    main(args.resamples, out)
