"""experiments/typicality/profile.py on synthetic data only."""
import importlib.util
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

PROFILE = Path(__file__).resolve().parents[1] / "profile.py"
_spec = importlib.util.spec_from_file_location("typicality_profile", PROFILE)
pr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pr)


def _profiles(maps_per_player=4, players=10):
    """Players in 5 folds, two maps per match; held-out distances 1 for the same player, 3 otherwise;
    training distances 1 for genuine pairs of the players outside the excluded folds, NaN elsewhere."""
    player = np.repeat(np.arange(players), maps_per_player)
    fold = player % 5
    match = np.array([f"m{i // 2}" for i in range(maps_per_player)] * players)
    held = np.where(player[:, None] == player[None, :], 1.0, 3.0)
    np.fill_diagonal(held, np.nan)
    train = {}
    for fa in range(5):
        for fb in range(fa, 5):
            g = np.where(player[:, None] == player[None, :], 1.0, np.nan)
            out = np.isin(fold, [fa, fb])
            g[out, :] = g[:, out] = np.nan
            train[(fa, fb)] = g
    return pr.Profiles(player, match, fold, held, train)


def test_a_subset_is_fixed_never_holds_the_query_and_respects_the_variant():
    p = _profiles()
    first = p.pick(0, 0, "all", 2)
    assert first.tolist() == p.pick(0, 0, "all", 2).tolist()
    assert 0 not in first
    assert len(first) == 2
    assert p.pick(0, 0, "all", 4) is None  # only 3 other maps
    cross = p.eligible(0, 0, "cross-match")
    assert (p.match[cross] != p.match[0]).all()
    assert p.pick(0, 0, "cross-match", 3) is None  # 2 maps in other matches


def test_trials_cover_every_candidate_with_enough_maps():
    p = _profiles()
    trials = p.trials("all", 3)
    assert len(trials) == 40 * 10  # 40 queries; every candidate has 3 eligible maps
    assert trials["same"].sum() == 40
    assert set(trials.loc[trials["same"], "distance"]) == {1.0}
    assert len(pr.Profiles.trials(_profiles(), "all", 4)) == 40 * 9  # own player has only 3 other maps


def test_a_reference_reads_no_player_of_its_folds():
    p = _profiles()
    ref = p.reference("all", 2, (0, 1))
    assert len(ref) == 6 * 4  # players of folds 2, 3, 4 (2 each), 4 queries each
    poisoned = _profiles()
    inside = np.isin(poisoned.player % 5, [0, 1])
    poisoned.train[(0, 1)][inside, :] = poisoned.train[(0, 1)][:, inside] = 1e9
    assert np.array_equal(poisoned.reference("all", 2, (0, 1)), ref)


def test_training_distances_hold_no_pair_touching_the_held_out_folds():
    rng = np.random.default_rng(0)
    player = np.repeat(np.arange(10), 3)
    fold = player % 5
    pairs = pr.map_pairs(player)
    groups = [pr.tf.BASELINE, *pr.tf.TICK_GROUPS]
    dist = pd.DataFrame({g: rng.normal(size=len(pairs)) - pairs["same"] for g in groups})
    for size in range(1, 5):
        for excluded in itertools.combinations(range(5), size):
            dist[pr.tf.held_out(excluded)] = dist[pr.tf.BASELINE]
    held, train = pr.map_distances(pairs, dist, pairs, dist, fold)
    assert np.isfinite(held[~np.eye(len(player), dtype=bool)]).all()
    inside = np.isin(fold, [0, 1])
    assert np.isnan(train[(0, 1)][inside]).all() and np.isnan(train[(0, 1)][:, inside]).all()
    same = player[:, None] == player[None, :]
    assert np.isfinite(train[(0, 1)][np.ix_(~inside, ~inside)][same[np.ix_(~inside, ~inside)]
                                                               & ~np.eye((~inside).sum(), dtype=bool)]).all()


def test_the_curve_stops_below_20_genuine_queries():
    p = _profiles(maps_per_player=4, players=10)  # 40 queries; k = 3 still has 40 genuine, k = 4 none
    results, shares = pr.curve(p, np.ones((3, 10)))
    assert [(r["variant"], r["k"]) for r in results] == [("all", 1), ("all", 2), ("all", 3),
                                                         ("cross-match", 1), ("cross-match", 2)]
    assert len(shares) == len(results) * 2 * len(pr.ty.CUTS)
