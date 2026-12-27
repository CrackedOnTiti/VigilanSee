# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "scikit-learn==1.10.0"]
# ///
"""Profile size and flag threshold for the beta, on the 14 development maps, V1 inputs.

Two questions: how many past maps a profile needs before the typicality score is reliable, and at which
typicality score the beta should flag a game, with the false-alarm rate on games from another match.

Fixed before any distance or score was computed (committed before the run). Only the counts of maps per
player and per match were looked at first, to see how many players have enough maps; that is how the
largest k below was found, by the rule given.

  data         the V1 inputs of experiments/V1_RERUN.md (tick_features.run.use_v1): 140 observations of
               the 14 development maps, 40 players, 5 matches. The PGL Major Singapore 2026 maps are never
               read.
  distance     map-to-map distance = equal-weight mean of the standardised habits,buy, jump, movement,
               inspect and sensitivity distances (the V1 best set plus sensitivity). Sensitivity distance:
               |ln(step_a / step_b)| of the unscoped yaw steps of experiments/mouse_sensitivity/v1/
               estimates.csv, NaN if either is missing, nothing fitted (as in mouse_sensitivity/run.py).
               Standardisation as in experiments/typicality/profile.py: per pair of folds, mean / std of
               the 'all' sampled pairs whose players are outside both folds (habits,buy fitted without
               those folds, tf.reference_distances); a missing group is left out of the mean.
  profile      for a scored game (query map) and a candidate player, the profile is k of the candidate's
               eligible maps; profile distance = mean of the k map-to-map distances to the query.
               Eligible maps: 'cross-match' (primary): the candidate's maps from other matches than the
               query's; 'all' (second): any of the candidate's maps but the query itself. Profiles are
               nested: one permutation of the eligible maps per (variant, query, candidate), drawn with
               numpy default_rng([0, 4, variant index, query, candidate]); the profile of size k is its
               first k maps. So a larger k adds maps to the same profile.
  population   held constant across k, per variant. K_max = the largest k with at least 20 genuine scored
               games (MIN_GENUINE, as in experiments/typicality/). Scored games: the maps whose own player
               has at least K_max eligible maps for them. Players: the owners of the scored games.
               Impostor trials: a scored game against every other of those players with at least K_max
               eligible maps for it. Every k from 1 to K_max is evaluated on exactly these genuine and
               impostor trials. The map counts give K_max = 3 for cross-match (20 scored games) and 4 for
               all (51 scored games), both from 10 players; the run checks the rule gives these.
  reference    pooled, genuine profiles only (no map context), per pair of folds (fa, fb) of a trial
               (query's fold, candidate's fold): the genuine profiles of the scored games of the selected
               players outside fa and fb, at the same k, from map distances standardised without fa and
               fb. So the reference population is constant across k too.
  score        typicality t = share of the reference distances strictly smaller than the trial's profile
               distance (typicality/run.py typicality()). Shown value = 1 - t, "how sure we are it's them".
  profile size per variant and k: AUC and detect@5% of the typicality score, with 95% identity-bootstrap
               intervals (tf.measure), and the same for the profile distance. Paired difference of k
               minus k = 1 on the same trials and draws (tf.paired).
  threshold    cut-offs 0.90, 0.95 and 0.99 on t, the scale of typicality/typicality.csv: a game is flagged
               when t > cut, that is when the shown value is below 0.10, 0.05 or 0.01. Per variant, k and
               cut: false-alarm rate = share of genuine scored games flagged, detection = share of impostor
               trials flagged, each with a 95% identity-bootstrap interval (typicality/run.py shares()).
  protocol     seed 0, the seed-0 player folds (5), the 1,000 player bootstrap draws of tick_features
               (over the 40 players; only the selected players carry weight here, as in the cross-match
               profiles of experiments/typicality/).
  answers      profile size: the smallest k whose cross-match paired typicality AUC difference against
               k = 1 has a 95% interval above zero; if none, not established on this data. Threshold: the
               lowest cut-off whose cross-match false-alarm interval has its upper limit at or below 10%,
               at the k of the first answer (k = 1 if not established); if none, not established on
               this data.
Check (not a choice): the pair-level distance on the 'all' and 'cross-match' sampled pairs, computed here,
against experiments/mouse_sensitivity/v1/results.csv (distance_check.csv).

Usage (repo root, after the V1 runs of tick_features and mouse_sensitivity, V1_RERUN.md):
  uv run experiments/profile_size_threshold/run.py [--resamples 1000]
Writes population.csv, profile_curve.csv, thresholds.csv and distance_check.csv here.
"""
import argparse
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("typicality_run", HERE.parent / "typicality" / "run.py")
ty = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ty)
tf, lw = ty.tf, ty.lw
_spec = importlib.util.spec_from_file_location("tick_features_robustness",
                                               HERE.parent / "tick_features" / "robustness.py")
rb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rb)

SENS = "sensitivity"
SET = [*ty.BEST, SENS]
SENSITIVITY = HERE.parent / "mouse_sensitivity" / "v1" / "estimates.csv"
MOUSE_RESULTS = HERE.parent / "mouse_sensitivity" / "v1" / "results.csv"
VARIANTS = ("cross-match", "all")
MIN_GENUINE = 20
EXPECTED_KMAX = {"cross-match": 3, "all": 4}


# ---- population (pure functions, tested in tests/test_population.py) ----

def eligible(query: int, candidate, player: np.ndarray, match: np.ndarray, variant: str) -> np.ndarray:
    """The candidate's maps a profile for this query may use."""
    ok = (player == candidate) & (np.arange(len(player)) != query)
    if variant == "cross-match":
        ok &= match != match[query]
    return np.flatnonzero(ok)


def scored_games(player: np.ndarray, match: np.ndarray, variant: str, k: int) -> np.ndarray:
    """Maps whose own player has at least k eligible maps for them."""
    return np.array([q for q in range(len(player))
                     if len(eligible(q, player[q], player, match, variant)) >= k], dtype=int)


def largest_k(player: np.ndarray, match: np.ndarray, variant: str, minimum: int = MIN_GENUINE) -> int:
    """Largest k with at least `minimum` scored games (0 if even k = 1 has fewer)."""
    k = 0
    while len(scored_games(player, match, variant, k + 1)) >= minimum:
        k += 1
    return k


def population(player: np.ndarray, match: np.ndarray, variant: str, kmax: int) -> pd.DataFrame:
    """The fixed trials for every k <= kmax: each scored game against its own player (genuine) and
    against every other selected player with at least kmax eligible maps for it (impostor)."""
    queries = scored_games(player, match, variant, kmax)
    players = np.unique(player[queries])
    rows = []
    for q in queries:
        for c in players:
            if len(eligible(q, c, player, match, variant)) >= kmax:
                rows.append({"query": int(q), "candidate": c, "same": bool(c == player[q])})
    return pd.DataFrame(rows, columns=["query", "candidate", "same"])


def order(query: int, candidate_index: int, maps: np.ndarray, variant: str) -> np.ndarray:
    """One fixed permutation of a candidate's eligible maps; the profile of size k is its first k."""
    rng = np.random.default_rng([tf.SEED, 4, VARIANTS.index(variant), query, candidate_index])
    return rng.permutation(maps)


# ---- distances ----

def frames(dist: pd.DataFrame, pairs: pd.DataFrame, reference: pd.DataFrame, ref_dist: pd.DataFrame,
           fold: np.ndarray):
    """lw.fold_frames with the sensitivity group kept: tf.reference_distances returns habits,buy and the
    tick groups only, so sensitivity (nothing fitted) is taken from the same reference pairs."""
    ref_folds = np.c_[fold[reference["a"]], fold[reference["b"]]]
    pair_folds = np.sort(np.c_[fold[pairs["a"]], fold[pairs["b"]]], axis=1)
    for fa, fb in sorted({tuple(x) for x in pair_folds.tolist()}):
        rows = (pair_folds == [fa, fb]).all(axis=1)
        ref = tf.reference_distances(ref_dist, ref_folds, fa, fb)
        ref[SENS] = ref_dist.loc[ref.index, SENS]
        y = reference.loc[ref.index, "same"].to_numpy(bool)
        mean, std = ref.mean(), ref.std()
        yield fa, fb, rows, y, (dist.loc[rows, ref.columns] - mean) / std, (ref - mean) / std


def map_distances(pairs: pd.DataFrame, dist: pd.DataFrame, reference: pd.DataFrame, ref_dist: pd.DataFrame,
                  fold: np.ndarray) -> tuple[np.ndarray, dict]:
    """typicality/profile.py map_distances for this distance: the held-out distance of every two maps,
    and per pair of folds (fa, fb) the distances of the genuine training pairs, standardised without fa
    and fb (NaN everywhere else, so a player of fa or fb is never in it). Every same-player pair is in the
    'all' sampled pairs, so every genuine map distance outside fa and fb is there."""
    n = len(fold)
    held = np.full((n, n), np.nan)
    train = {}
    a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
    for fa, fb, rows, y, z_eval, z_train in frames(dist, pairs, reference, ref_dist, fold):
        held[a[rows], b[rows]] = held[b[rows], a[rows]] = tf.set_distance(z_eval, SET)
        genuine = np.full((n, n), np.nan)
        ra, rb_ = (reference.loc[z_train.index[y], c].to_numpy() for c in ("a", "b"))
        genuine[ra, rb_] = genuine[rb_, ra] = tf.set_distance(z_train, SET)[y]
        train[(fa, fb)] = genuine
    return held, train


# ---- profiles and scores ----

class Profiles:
    """Nested profiles over the fixed population of one variant."""

    def __init__(self, player: np.ndarray, match: np.ndarray, fold: np.ndarray, *, held: np.ndarray,
                 train: dict, variant: str, kmax: int):
        self.player, self.match, self.fold, self.held, self.train = player, match, fold, held, train
        self.variant, self.kmax = variant, kmax
        self.trials = population(player, match, variant, kmax)
        self.index = {c: i for i, c in enumerate(np.unique(player))}
        self.maps = {(q, c): order(q, self.index[c], eligible(q, c, player, match, variant), variant)
                     for q, c in zip(self.trials["query"], self.trials["candidate"], strict=True)}
        self.genuine = self.trials[self.trials["same"]]
        self.fold_of = {c: fold[player == c][0] for c in self.index}

    def distance(self, k: int, matrix: np.ndarray | None = None) -> np.ndarray:
        """Profile distance of every trial at size k (held-out distances, or `matrix`)."""
        m = self.held if matrix is None else matrix
        return np.array([m[q, self.maps[(q, c)][:k]].mean()
                         for q, c in zip(self.trials["query"], self.trials["candidate"], strict=True)])

    def reference(self, k: int, folds: tuple[int, int]) -> np.ndarray:
        """Genuine profile distances at size k of the scored games of the players outside `folds`,
        from the map distances standardised without those folds."""
        m = self.train[folds]
        values = [m[q, self.maps[(q, c)][:k]].mean()
                  for q, c in zip(self.genuine["query"], self.genuine["candidate"], strict=True)
                  if self.fold_of[c] not in folds]
        return np.array(values)

    def typicality(self, k: int) -> tuple[np.ndarray, list[int]]:
        """Typicality of every trial at size k against its folds' reference, and the reference sizes."""
        d = self.distance(k)
        q_fold = self.fold[self.trials["query"].to_numpy()]
        c_fold = np.array([self.fold_of[c] for c in self.trials["candidate"]])
        folds = np.sort(np.c_[q_fold, c_fold], axis=1)
        out = np.full(len(d), np.nan)
        sizes = []
        for fa, fb in sorted({tuple(x) for x in folds.tolist()}):
            rows = (folds == [fa, fb]).all(axis=1)
            ref = self.reference(k, (fa, fb))
            out[rows] = ty.typicality(d[rows], ref)
            sizes.append(len(ref))
        return out, sizes


def evaluate(profiles: Profiles, player: np.ndarray, draws: np.ndarray) -> tuple[list[dict], list[dict]]:
    """Curve rows (typicality and distance per k, paired against k = 1) and threshold rows."""
    t = profiles.trials
    on = {"same": t["same"].to_numpy(bool), "pa": player[t["query"].to_numpy()],
          "pb": t["candidate"].to_numpy(), "draws": draws}
    curve, cuts = [], []
    first = {}
    for k in range(1, profiles.kmax + 1):
        score, sizes = profiles.typicality(k)
        scores = {"typicality": score, "distance": profiles.distance(k)}
        for label, values in scores.items():
            row = {"variant": profiles.variant, "k": k, "score": label, **tf.measure(values, **on),
                   "reference_min": min(sizes), "reference_max": max(sizes)}
            if k == 1:
                first[label] = values
            else:
                row |= {key.replace("d_", "vs_k1_", 1): v
                        for key, v in tf.paired(values, first[label], **on).items()}
            curve.append(row)
        cuts += [{"variant": profiles.variant, "k": k, **r} for r in ty.shares(score, **on)]
    return curve, cuts


def sensitivity_steps(obs: pd.DataFrame, path: Path = SENSITIVITY) -> np.ndarray:
    """Unscoped yaw step of every observation, joined on map and public name as in
    hardware_fingerprint/run.py (mouse_sensitivity writes the public name, never the SteamID)."""
    names = {}
    for demo in obs["demo"].unique():
        meta = pd.read_parquet(tf.TICKS.joinpath(*demo.split("__", 1)) / "demo.parquet")
        names |= dict(zip(meta["steamid"].astype(str), meta["name"], strict=True))
    public = rb.public_names(names)
    sens = pd.read_csv(path)[["demo_id", "player", "step_yaw"]].rename(columns={"player": "public"})
    keys = pd.DataFrame({"demo_id": obs["demo"].to_numpy(), "public": obs["player"].map(public).to_numpy()})
    joined = keys.merge(sens, on=["demo_id", "public"], how="left", validate="one_to_one")
    if len(joined) != len(obs):
        raise ValueError("sensitivity join changed the number of observations")
    return joined["step_yaw"].to_numpy(float)


def with_sensitivity(dist: pd.DataFrame, pairs: pd.DataFrame, log_step: np.ndarray) -> pd.DataFrame:
    out = dist.copy()
    out[SENS] = np.abs(log_step[pairs["a"].to_numpy()] - log_step[pairs["b"].to_numpy()])
    return out


def distance_check(run: dict, raw: dict) -> pd.DataFrame:
    """Pair-level AUC of this distance against mouse_sensitivity/v1/results.csv (best set + sensitivity)."""
    published = pd.read_csv(MOUSE_RESULTS).set_index(["test", "features"])["auc"]
    rows = []
    for name in ("all", "cross-match"):
        pairs = run["tests"][name]
        d = np.full(len(pairs), np.nan)
        for _, _, r, _, z_eval, _ in frames(raw[name], pairs, run["tests"][name], raw[name], run["fold"]):
            d[r] = tf.set_distance(z_eval, SET)
        a, same = pairs["a"].to_numpy(), pairs["same"].to_numpy()
        auc = tf.measure(d, same=same, pa=run["player"][a], pb=run["player"][pairs["b"].to_numpy()],
                         draws=run["draws"])["auc"]
        rows.append({"test": name, "auc_here": auc,
                     "auc_mouse_sensitivity_v1": published[(name, f"{rb.BEST} + {SENS}")]})
    return pd.DataFrame(rows)


def main(resamples: int, out: Path = HERE) -> None:
    tf.use_v1(HERE)  # V1 inputs; outputs go to this folder, which only has V1 results
    run = ty.setup(resamples)
    obs, player, fold, draws = (run[k] for k in ("obs", "player", "fold", "draws"))
    print(f"{len(obs)} observations, {len(np.unique(player))} players, {obs['demo'].nunique()} maps")
    log_step = np.log(sensitivity_steps(obs))
    raw = {name: with_sensitivity(run["raw"][name], run["tests"][name], log_step)
           for name in ("all", "cross-match")}
    check = distance_check(run, raw)
    a, b = np.triu_indices(len(player), 1)  # every pair of maps, once (typicality/profile.py map_pairs)
    pairs = pd.DataFrame({"a": a, "b": b, "same": player[a] == player[b]})
    dist = with_sensitivity(tf.group_distances(pairs, obs, run["tick"], run["base"], fold), pairs, log_step)
    held, train = map_distances(pairs, dist, run["tests"]["all"], raw["all"], fold)
    match = obs["match"].to_numpy()
    pop, curve, cuts = [], [], []
    for variant in VARIANTS:
        kmax = largest_k(player, match, variant)
        if kmax != EXPECTED_KMAX[variant]:
            raise ValueError(f"{variant}: K_max {kmax}, docstring says {EXPECTED_KMAX[variant]}")
        profiles = Profiles(player, match, fold, held=held, train=train, variant=variant, kmax=kmax)
        t = profiles.trials
        pop.append({"variant": variant, "kmax": kmax, "players": int(t.loc[t["same"], "candidate"].nunique()),
                    "scored_games": int(t["same"].sum()), "impostor_trials": int((~t["same"]).sum()),
                    **{f"scored_games_k{k}": len(scored_games(player, match, variant, k))
                       for k in range(1, kmax + 2)}})
        c, s = evaluate(profiles, player, draws)
        curve += c
        cuts += s
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(pop).to_csv(out / "population.csv", index=False)
    curve_table, cut_table = pd.DataFrame(curve), pd.DataFrame(cuts)
    curve_table.round(4).to_csv(out / "profile_curve.csv", index=False)
    cut_table.round(4).to_csv(out / "thresholds.csv", index=False)
    check.round(4).to_csv(out / "distance_check.csv", index=False)
    print(pd.DataFrame(pop).to_string(index=False))
    print(check.round(4).to_string(index=False))
    shown = ["variant", "k", "score", "auc", "auc_lo", "auc_hi", "detect", "detect_lo", "detect_hi", "pos",
             "neg", "vs_k1_auc", "vs_k1_auc_lo", "vs_k1_auc_hi", "reference_min", "reference_max"]
    print(curve_table[shown].round(3).to_string(index=False))
    print(cut_table.round(3).to_string(index=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Profile size and flag threshold, 14 dev maps, V1 inputs.")
    cli.add_argument("--resamples", type=int, default=tf.RESAMPLES)
    main(cli.parse_args().resamples)
