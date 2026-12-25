"""experiments/tick_features/robustness.py on synthetic data only."""
import importlib.util
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("tick_features_robustness", HERE / "robustness.py")
rb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rb)
tf = rb.tf


def test_seed_0_folds_are_the_ones_of_run_py():
    player = np.repeat(np.arange(40), 3)
    expected = (np.random.default_rng([tf.SEED, 1]).permutation(40) % tf.FOLDS)[player]
    assert np.array_equal(rb.folds(40, player, 0), expected)
    assert not np.array_equal(rb.folds(40, player, 1), expected)


def test_a_pair_weighs_by_both_its_matches():
    ma, mb = np.array([0, 0, 0, 1]), np.array([0, 1, 1, 2])
    same = np.array([True, True, False, False])
    w = rb.match_weights(ma, mb, same, np.array([2.0, 3.0, 0.0]))
    assert w[:2].tolist() == [2.0, 6.0]  # within match 0: m[0]; across 0 and 1: m[0] * m[1]
    assert w[3] == 0.0  # match 2 not drawn
    assert w[2] == 6.0 * (2 / 2) * (8.0 / 6.0)  # impostors rescaled to the sample's ratio


def test_a_draw_without_genuine_pairs_gives_no_value():
    ma, mb = np.array([0, 1]), np.array([0, 1])
    same = np.array([True, False])
    assert not rb.match_weights(ma, mb, same, np.array([0.0, 2.0])).any()


def test_match_intervals_hold_the_point_and_count_the_draws_with_a_value():
    rng = np.random.default_rng(0)
    n = 400
    ma, mb = rng.integers(0, 5, n), rng.integers(0, 5, n)
    same = rng.random(n) < 0.2
    distance = rng.normal(size=n) + np.where(same, -1.5, 0.0)
    out = rb.match_measure(distance, same=same, ma=ma, mb=mb, draws=rb.match_draws(5, 200))
    assert out["auc_match_lo"] <= out["auc"] <= out["auc_match_hi"]
    assert 0 < out["match_draws_with_value"] <= 1


def test_match_draws_follow_the_seed_rule():
    draws = rb.match_draws(5, 10)
    rng = np.random.default_rng(tf.SEED)
    assert np.array_equal(draws, rng.multinomial(5, np.full(5, 0.2), 10).astype(float))
    assert (draws.sum(axis=1) == 5).all()


def test_public_names_keep_unique_names_and_split_shared_ones():
    names = {"3": "Alpha", "1": "alpha", "2": "Bravo"}  # synthetic ids
    assert rb.public_names(names) == {"1": "alpha-1", "3": "Alpha-2", "2": "Bravo"}
