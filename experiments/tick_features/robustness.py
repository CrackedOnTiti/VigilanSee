# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Wider, more honest intervals for the 14-map results: a match-level bootstrap and the spread over fold
seeds, for the baseline (habits,buy) and the best set, on the three tests of run.py.

Fixed before any result was seen:
  match bootstrap  the 5 matches are redrawn with replacement, 2,000 draws, with the seed rule of the
               existing bootstrap: numpy default_rng(SEED) with SEED = 0, multinomial counts over the
               units (here matches, there players). A pair weighs m[match of a] if both maps are from
               the same match, m[match of a] * m[match of b] otherwise; impostor pairs are then rescaled
               to the sample's impostor ratio, as in run.replicates. A draw with no genuine or no impostor
               pair left gives no value; the share of draws with a value is reported. Distances and pairs
               are exactly run.py's (seed 0 folds); only the resampling unit changes. The player-level
               intervals next to it are run.measure's, so they match results.csv.
  fold seeds   the fold assignment is redrawn with seeds 1 to 5 (default_rng([seed, 1]), the rule of
               run.py, whose seed is 0), and everything that depends on the folds is refitted: the
               habits,buy distances and the standardisation. Pairs and bootstrap draws stay those of seed
               0. Reported per seed: AUC and detect@5% with run.measure's player-level intervals; the
               summary gives the spread (min to max) of AUC over the 6 seeds.
  sets         habits,buy and habits,buy + jump + movement + inspect; tests all, cross-match, transfer.

Same 14 maps (5 dev matches) as run.py. Numbers use the current extraction (FIRE and inspect one tick late
on the patch 14141 and 14160 maps) and will be rerun once that fix lands.

Usage (repo root, after run.py has built its cache): uv run experiments/tick_features/robustness.py
Writes experiments/tick_features/{results_match_ci,results_seeds}.csv.
"""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("tick_features_run", HERE / "run.py")
tf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tf)

BEST = "habits,buy + jump + movement + inspect"
SETS = {tf.BASELINE: tf.FEATURE_SETS[tf.BASELINE], BEST: tf.FEATURE_SETS[BEST]}
MATCH_RESAMPLES = 2000
FOLD_SEEDS = (0, 1, 2, 3, 4, 5)


def setup(resamples: int = tf.RESAMPLES) -> dict:
    """run.main()'s setup, in the same order: observations, seed-0 folds, player draws, pairs."""
    obs, features, tick = tf.load_observations()
    ids, player = np.unique(obs["player"], return_inverse=True)
    rng = np.random.default_rng(tf.SEED)
    draws = rng.multinomial(len(ids), np.full(len(ids), 1 / len(ids)), resamples).astype(float)
    tests = {"all": tf.sample_pairs(obs, rng, cross_match=False),
             "cross-match": tf.sample_pairs(obs, rng, cross_match=True),
             "transfer": tf.transfer_pairs(obs)}
    return {"obs": obs, "features": features, "tick": tick, "player": player, "n_players": len(ids),
            "draws": draws, "tests": tests}


def public_names(names: dict[str, str]) -> dict[str, str]:
    """SteamID -> public name, for the files we commit: no SteamID is written there. Two SteamIDs with
    the same name (case ignored) get the name plus "-1", "-2", ... in SteamID order, so they stay apart."""
    by_name: dict[str, list[str]] = {}
    for sid in sorted(names):
        by_name.setdefault(names[sid].lower(), []).append(sid)
    return {sid: names[sid] if len(ids) == 1 else f"{names[sid]}-{k}"
            for ids in by_name.values() for k, sid in enumerate(ids, 1)}


def folds(n_players: int, player: np.ndarray, seed: int) -> np.ndarray:
    """Fold of every observation, with run.py's rule for the given seed (run.py uses seed 0)."""
    return (np.random.default_rng([seed, 1]).permutation(n_players) % tf.FOLDS)[player]


def set_distances(run: dict, fold: np.ndarray) -> dict[str, dict[str, np.ndarray]]:
    """Distance of each set for every pair of every test, with everything fitted on these folds."""
    base = tf.Baseline(run["features"], run["player"])
    raw = {name: tf.group_distances(p, run["obs"], run["tick"], base, fold)
           for name, p in run["tests"].items()}
    out = {}
    for name, pairs in run["tests"].items():
        ref = "all" if name == "transfer" else name
        z = tf.standardised(raw[name], pairs, run["tests"][ref], raw[ref], fold)
        out[name] = {label: tf.set_distance(z, members) if len(members) > 1
                     else raw[name][members[0]].to_numpy() for label, members in SETS.items()}
    return out


def match_draws(n_matches: int, resamples: int = MATCH_RESAMPLES) -> np.ndarray:
    """Multinomial counts over the matches, one row per draw (the seed rule of run.py's player draws)."""
    rng = np.random.default_rng(tf.SEED)
    return rng.multinomial(n_matches, np.full(n_matches, 1 / n_matches), resamples).astype(float)


def match_weights(ma: np.ndarray, mb: np.ndarray, same: np.ndarray, m: np.ndarray) -> np.ndarray:
    """Pair weights for one draw: m[ma] within a match, m[ma] * m[mb] across two; impostors rescaled to
    the sample's impostor ratio (as run.replicates)."""
    w = m[ma] * np.where(ma == mb, 1.0, m[mb])
    pos, neg = w[same].sum(), w[~same].sum()
    if pos == 0 or neg == 0:
        return np.zeros_like(w)
    w[~same] *= (~same).sum() / max(same.sum(), 1) * pos / neg
    return w


def match_measure(distance: np.ndarray, *, same: np.ndarray, ma: np.ndarray, mb: np.ndarray,
                  draws: np.ndarray) -> dict:
    """AUC and detect@5% with 95% match-level intervals, on the pairs where `distance` exists."""
    keep = np.isfinite(distance)
    d, s, a, b = distance[keep], same[keep], ma[keep], mb[keep]
    ranked = tf.Ranked(-d, s)
    reps = np.full((len(draws), 2), np.nan)
    for r, m in enumerate(draws):
        w = match_weights(a, b, s, m)
        if w.any():
            reps[r] = ranked.metrics(w)
    point = ranked.metrics(np.ones(len(d)))
    lo, hi = np.nanpercentile(reps, [2.5, 97.5], axis=0)
    return {"auc": point[0], "auc_match_lo": lo[0], "auc_match_hi": hi[0], "detect": point[1],
            "detect_match_lo": lo[1], "detect_match_hi": hi[1],
            "match_draws_with_value": float(np.isfinite(reps[:, 0]).mean())}


def main(out: Path = HERE) -> None:
    run = setup()
    obs, player, tests = run["obs"], run["player"], run["tests"]
    matches, match = np.unique(obs["match"], return_inverse=True)
    m_draws = match_draws(len(matches))
    print(f"{len(obs)} observations, {run['n_players']} players, {len(matches)} matches")
    ci_rows, seed_rows = [], []
    for seed in FOLD_SEEDS:
        distances = set_distances(run, folds(run["n_players"], player, seed))
        for name, pairs in tests.items():
            a, b, same = (pairs[c].to_numpy() for c in ("a", "b", "same"))
            on = {"same": same, "pa": player[a], "pb": player[b], "draws": run["draws"]}
            for label, distance in distances[name].items():
                measured = tf.measure(distance, **on)
                seed_rows.append({"fold_seed": seed, "test": name, "features": label, **measured})
                if seed == tf.SEED:
                    player_ci = ("auc_lo", "auc_hi", "detect_lo", "detect_hi", "pos", "pos_players")
                    by_match = match_measure(distance, same=same, ma=match[a], mb=match[b], draws=m_draws)
                    ci_rows.append({"test": name, "features": label, **{k: measured[k] for k in player_ci},
                                    **by_match})
    columns = ["test", "features", "auc", "auc_lo", "auc_hi", "auc_match_lo", "auc_match_hi", "detect",
               "detect_lo", "detect_hi", "detect_match_lo", "detect_match_hi", "match_draws_with_value",
               "pos", "pos_players"]
    ci = pd.DataFrame(ci_rows)[columns]
    seeds = pd.DataFrame(seed_rows)
    ci.round(4).to_csv(out / "results_match_ci.csv", index=False)
    seeds.round(4).to_csv(out / "results_seeds.csv", index=False)
    print(ci.round(3).to_string(index=False))
    spread = seeds.groupby(["test", "features"])["auc"].agg(["min", "max", "std"])
    print(spread.round(4).to_string())


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(description="Match-level intervals and fold-seed spread, 14 dev maps.")
    cli.add_argument("--v1", action="store_true", help="V1 rerun, see experiments/V1_RERUN.md")
    cli.add_argument("--full-dataset", action="store_true",
                     help="the full dataset, see experiments/full_dataset/SUMMARY.md")
    args = cli.parse_args()
    if args.v1 and args.full_dataset:
        cli.error("--v1 and --full-dataset are two data sets: choose one")
    main(tf.use_v1(HERE) if args.v1 else tf.use_full_dataset(HERE) if args.full_dataset else HERE)
