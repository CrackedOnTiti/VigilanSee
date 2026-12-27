"""Profile size curve: how many past maps a profile needs before the typicality score can be trusted.

Choices are fixed in run.py's docstring (profiles). Called by run.py; writes profiles.csv and
profile_shares.csv.
"""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("typicality_run", HERE / "run.py")
ty = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ty)
tf, lw = ty.tf, ty.lw

VARIANTS = ("all", "cross-match")
MIN_GENUINE = 20


def map_pairs(player: np.ndarray) -> pd.DataFrame:
    """Every pair of maps (observations), once."""
    a, b = np.triu_indices(len(player), 1)
    return pd.DataFrame({"a": a, "b": b, "same": player[a] == player[b]})


def map_distances(pairs: pd.DataFrame, dist: pd.DataFrame, reference: pd.DataFrame, ref_dist: pd.DataFrame,
                  fold: np.ndarray) -> tuple[np.ndarray, dict]:
    """Held-out distance between every two maps (each pair standardised without its own folds), and per
    pair of folds (fa, fb) the distances of the genuine training pairs, standardised without fa and fb
    (NaN everywhere else, so a player of fa or fb is never in it)."""
    n = len(fold)
    held = np.full((n, n), np.nan)
    train = {}
    a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
    for fa, fb, rows, y, ref, z_eval, z_train in lw.fold_frames(dist, pairs, reference, ref_dist, fold):
        d = tf.set_distance(z_eval, ty.BEST)
        held[a[rows], b[rows]] = held[b[rows], a[rows]] = d
        genuine = np.full((n, n), np.nan)
        ra, rb = (reference.loc[ref.index[y], c].to_numpy() for c in ("a", "b"))
        genuine[ra, rb] = genuine[rb, ra] = tf.set_distance(z_train, ty.BEST)[y]
        train[(fa, fb)] = genuine
    return held, train


class Profiles:
    """Profiles of k maps for every (query map, candidate player), with one fixed k-subset each."""

    def __init__(self, player: np.ndarray, match: np.ndarray, fold: np.ndarray, held: np.ndarray,
                 train: dict):
        self.player, self.match, self.held, self.train = player, match, held, train
        self.players = np.unique(player)
        self.fold_of = {p: fold[player == p][0] for p in self.players}
        self.cache = {}

    def eligible(self, query: int, candidate: int, variant: str) -> np.ndarray:
        ok = (self.player == candidate) & (np.arange(len(self.player)) != query)
        if variant == "cross-match":
            ok &= self.match != self.match[query]
        return np.flatnonzero(ok)

    def pick(self, query: int, candidate: int, variant: str, k: int) -> np.ndarray | None:
        maps = self.eligible(query, candidate, variant)
        if len(maps) < k:
            return None
        rng = np.random.default_rng([tf.SEED, 3, VARIANTS.index(variant), k, query, int(candidate)])
        return rng.choice(maps, k, replace=False)

    def trials(self, variant: str, k: int) -> pd.DataFrame:
        """Profile distance of every (query, candidate) with k eligible maps."""
        rows = []
        for query in range(len(self.player)):
            for candidate in self.players:
                chosen = self.pick(query, candidate, variant, k)
                if chosen is not None:
                    rows.append({"query": query, "candidate": candidate,
                                 "same": candidate == self.player[query],
                                 "distance": self.held[query, chosen].mean()})
        return pd.DataFrame(rows, columns=["query", "candidate", "same", "distance"])

    def reference(self, variant: str, k: int, folds: tuple[int, int]) -> np.ndarray:
        """Genuine profile distances of the players outside `folds`, from the training distances of
        those folds."""
        key = (variant, k, folds)
        if key not in self.cache:
            genuine = self.train[folds]
            values = []
            for candidate in self.players:
                if self.fold_of[candidate] in folds:
                    continue
                for query in np.flatnonzero(self.player == candidate):
                    chosen = self.pick(query, candidate, variant, k)
                    if chosen is not None:
                        values.append(genuine[query, chosen].mean())
            self.cache[key] = np.array(values)
        return self.cache[key]

    def typicality(self, trials: pd.DataFrame, variant: str, k: int) -> tuple[np.ndarray, int]:
        """Typicality of every trial against its folds' reference, and the smallest reference size."""
        q_fold = np.array([self.fold_of[p] for p in self.player[trials["query"]]])
        c_fold = np.array([self.fold_of[c] for c in trials["candidate"]])
        folds = np.sort(np.c_[q_fold, c_fold], axis=1)
        out = np.full(len(trials), np.nan)
        smallest = None
        for fa, fb in {tuple(x) for x in folds.tolist()}:
            rows = (folds == [fa, fb]).all(axis=1)
            ref = self.reference(variant, k, (fa, fb))
            out[rows] = ty.typicality(trials["distance"].to_numpy()[rows], ref)
            smallest = len(ref) if smallest is None else min(smallest, len(ref))
        return out, smallest or 0


def curve(profiles: Profiles, draws: np.ndarray) -> tuple[list[dict], list[dict]]:
    """AUC and shares above the cut-offs per variant and k, up to the largest k with MIN_GENUINE genuine
    queries."""
    results, shares = [], []
    for variant in VARIANTS:
        k = 1
        while True:
            trials = profiles.trials(variant, k)
            if trials["same"].sum() < MIN_GENUINE:
                break
            score, smallest = profiles.typicality(trials, variant, k)
            on = {"same": trials["same"].to_numpy(bool), "pa": profiles.player[trials["query"]],
                  "pb": trials["candidate"].to_numpy(), "draws": draws}
            results.append({"variant": variant, "k": k, **tf.measure(trials["distance"].to_numpy(), **on),
                            "reference_min": smallest})
            shares += [{"variant": variant, "k": k, **r} for r in ty.shares(score, **on)]
            k += 1
    return results, shares


def main(run: dict, out: Path = HERE) -> tuple[pd.DataFrame, pd.DataFrame]:
    obs, player, fold = run["obs"], run["player"], run["fold"]
    pairs = map_pairs(player)
    dist = tf.group_distances(pairs, obs, run["tick"], run["base"], fold)
    held, train = map_distances(pairs, dist, run["tests"]["all"], run["raw"]["all"], fold)
    profiles = Profiles(player, obs["match"].to_numpy(), fold, held, train)
    results, shares = curve(profiles, run["draws"])
    table, share_table = pd.DataFrame(results), pd.DataFrame(shares)
    table.round(4).to_csv(out / "profiles.csv", index=False)
    share_table.round(4).to_csv(out / "profile_shares.csv", index=False)
    return table, share_table
