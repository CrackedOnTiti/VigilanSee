"""experiments/learned_weights/run.py on synthetic distances only."""
import importlib.util
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

RUN = Path(__file__).resolve().parents[1] / "run.py"
_spec = importlib.util.spec_from_file_location("learned_weights_run", RUN)
lw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lw)
tf = lw.tf


def _synthetic(seed=0):
    """10 players in 5 folds, 3 maps each, every pair of maps; group distances smaller for the same player,
    with every held_out() column of habits,buy present and some missing pitch distances."""
    rng = np.random.default_rng(seed)
    player = np.repeat(np.arange(10), 3)
    fold = player % 5
    a, b = np.triu_indices(len(player), 1)
    pairs = pd.DataFrame({"a": a, "b": b, "same": player[a] == player[b]})
    shift = np.where(pairs["same"], -1.0, 0.0)
    groups = [tf.BASELINE, *tf.TICK_GROUPS]
    dist = pd.DataFrame({g: rng.normal(size=len(pairs)) + shift for g in groups})
    dist.loc[rng.random(len(pairs)) < 0.1, "pitch"] = np.nan
    for size in range(1, 5):
        for excluded in itertools.combinations(range(5), size):
            dist[tf.held_out(excluded)] = dist[tf.BASELINE] + rng.normal(scale=0.1, size=len(pairs))
    return pairs, dist, fold


def test_a_missing_distance_enters_as_zero_with_an_indicator():
    z = pd.DataFrame({"jump": [0.5, np.nan], "movement": [np.nan, -1.0]})
    assert lw.design(z, ["jump", "movement"]).tolist() == [[0.5, 0.0, 0.0, 1.0], [0.0, -1.0, 1.0, 0.0]]
    assert lw.feature_names(["jump"]) == ["jump", "jump missing"]


def test_the_model_never_sees_a_held_out_player_while_fitting():
    pairs, dist, fold = _synthetic()
    scores, _ = lw.fold_scores(dist, pairs, pairs, dist, fold)
    pair_folds = np.sort(np.c_[fold[pairs["a"]], fold[pairs["b"]]], axis=1)
    held = (pair_folds == [0, 1]).all(axis=1)
    # Change every reference pair that involves a player of fold 0 or 1, the held-out folds of `held`.
    touched = np.isin(np.c_[fold[pairs["a"]], fold[pairs["b"]]], [0, 1]).any(axis=1)
    changed = dist.copy()
    changed.loc[touched] = np.random.default_rng(1).normal(size=(touched.sum(), dist.shape[1])) * 50
    changed.loc[held] = dist.loc[held]  # the evaluated pairs themselves keep their distances
    again, _ = lw.fold_scores(dist, pairs, pairs, changed, fold)
    assert np.allclose(scores.loc[held].to_numpy(), again.loc[held].to_numpy())
    # ...while pairs from other folds, whose training did use those references, do change.
    other = (pair_folds == [2, 3]).all(axis=1)
    assert not np.allclose(scores.loc[other, list(lw.MODELS)], again.loc[other, list(lw.MODELS)])


def test_the_equal_weight_set_is_the_pipeline_one():
    pairs, dist, fold = _synthetic()
    scores, _ = lw.fold_scores(dist, pairs, pairs, dist, fold)
    z = tf.standardised(dist, pairs, pairs, dist, fold)
    expected = tf.set_distance(z, tf.FEATURE_SETS[lw.BEST])
    assert np.allclose(scores[lw.SETS[1]].to_numpy(), expected)


def test_one_model_per_fold_pair_with_its_weights():
    pairs, dist, fold = _synthetic()
    _, weights = lw.fold_scores(dist, pairs, pairs, dist, fold)
    assert len(weights) == 15 * len(lw.MODELS)  # 5 single folds + 10 pairs of folds
    first = weights[0]
    assert {"jump", "jump missing", "intercept"} <= set(first)
    assert first["train_positives"] > 0
