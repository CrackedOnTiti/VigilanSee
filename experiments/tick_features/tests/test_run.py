"""run.py on synthetic data only."""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("tick_features_run", HERE / "run.py")
r = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r)

# ---------- identity-disjoint standardisation ----------


def _toy_experiment():
    """10 players with 3 maps each, 5 folds of 2 players, 2 habits,buy columns and constant tick vectors
    (only the baseline is fitted, so only the baseline can leak). Keyne's reproduction on #93."""
    rng = np.random.default_rng(0)
    player = np.repeat(np.arange(10), 3)
    demo = np.tile(np.arange(3), 10)
    obs = pd.DataFrame({"player": player, "demo": demo, "match": demo, "map": "m"})
    fold = (np.random.default_rng([0, 1]).permutation(10) % 5)[player]
    pairs = r.sample_pairs(obs, rng, False)
    features = pd.DataFrame(rng.normal(size=(30, 2)), columns=["habits.x", "buy.y"])
    tick = [{"pitch": [k + 2, 1], "jump": [1, k + 1], "inspect": [k + 1, 4],
             "movement": np.zeros((27, 27)), "routes": {}} for k in range(30)]
    return obs, fold, pairs, features, tick, player


def _scores(toy):
    obs, fold, pairs, features, tick, player = toy
    dist = r.group_distances(pairs, obs, tick, r.Baseline(features, player), fold)
    z = r.standardised(dist, pairs, pairs, dist, fold)
    return dist[r.BASELINE].to_numpy(), r.set_distance(z, [r.BASELINE, "jump"])


def test_an_unrelated_player_in_a_held_out_fold_does_not_move_a_standardised_score():
    toy = _toy_experiment()
    _, fold, pairs, features, _, player = toy
    evaluated = pairs.index[(pairs["a"] == 0) & (pairs["b"] == 1)][0]  # player 0's first two maps
    other = 23  # a map of player 7, in player 0's fold
    assert player[other] != player[0] and fold[other] == fold[0]
    raw_before, combined_before = _scores(toy)
    features.loc[other, "habits.x"] += 5
    raw_after, combined_after = _scores(toy)
    assert raw_after[evaluated] == raw_before[evaluated]
    assert combined_after[evaluated] == combined_before[evaluated]
    # the same holds for every pair with a player in that fold, except the changed map's own pairs
    a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
    held_out = ((fold[a] == fold[other]) | (fold[b] == fold[other])) & (a != other) & (b != other)
    np.testing.assert_array_equal(combined_after[held_out], combined_before[held_out])

