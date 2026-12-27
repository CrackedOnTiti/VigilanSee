"""experiments/tick_features/scalar.py on synthetic data only."""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("tick_features_scalar", HERE / "scalar.py")
sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sc)
tf = sc.tf


def _rows(spec):
    """One player's rows: spec = [(tick, round, phase, alive, jump, scroll, inspect), ...]."""
    return pd.DataFrame(spec, columns=["tick", "round", "phase", "alive", "btn_jump", "btn_scroll_jump",
                                       "btn_inspect"])


def test_scalars_of_one_player():
    rows = _rows([
        (0, 0, "freeze", True, False, False, True),  # inspect in freeze time: not counted
        (64, 0, "live", True, True, False, False),  # spacebar press
        (65, 0, "live", True, True, False, True),  # held, no new press; first live inspect of round 0
        (66, 0, "live", True, False, True, False),  # scroll tick
        (67, 0, "live", True, False, True, True),  # scroll tick; inspect still held: no new edge
        (200, 1, "live", True, False, False, False),  # round 1, alive, no inspect
        (300, 2, "live", False, True, True, True),  # dead: nothing counts, round 2 not played
    ])
    freeze_end = pd.Series({0: 64, 1: 150, 2: 250})
    out = sc.player_scalars(rows, freeze_end)
    assert out["scroll_share"] == 2 / 3
    assert out["inspect_round_share"] == 1 / 2
    assert out["inspect_delay_s"] == 1 / 64


def test_a_player_without_jumps_or_inspects_has_missing_values():
    rows = _rows([(64, 0, "live", True, False, False, False)])
    out = sc.player_scalars(rows, pd.Series({0: 64}))
    assert np.isnan(out["scroll_share"]) and np.isnan(out["inspect_delay_s"])
    assert out["inspect_round_share"] == 0.0


def test_the_inspect_distance_sums_absolute_z_differences_with_a_training_std():
    values = pd.DataFrame({"s": [0.0, 1.0, 2.0, 10.0], "d": [1.0, 1.0, 3.0, 5.0]})
    train = np.array([True, True, True, False])
    out = sc.ScalarDistance(values).distances(np.array([0]), np.array([3]), train)
    assert np.isclose(out[0], 10 / 1.0 + 4 / np.std([1, 1, 3], ddof=1))


def _toy():
    rng = np.random.default_rng(0)
    player = np.repeat(np.arange(10), 3)
    demo = np.tile(np.arange(3), 10)
    obs = pd.DataFrame({"player": player, "demo": demo, "match": demo, "map": "m"})
    fold = (np.random.default_rng([0, 1]).permutation(10) % 5)[player]
    pairs = tf.sample_pairs(obs, rng, False)
    features = pd.DataFrame(rng.normal(size=(30, 2)), columns=["habits.x", "buy.y"])
    values = pd.DataFrame({"scroll_share": rng.random(30), "inspect_round_share": rng.random(30),
                           "inspect_delay_s": rng.random(30) * 10})
    tick = [{"pitch": [k + 2, 1], "jump": [1, k + 1], "inspect": [k + 1, 4],
             "movement": np.zeros((27, 27)), "routes": {}} for k in range(30)]
    return obs, fold, pairs, features, values, tick, player


def _best_scalar(toy):
    obs, fold, pairs, features, values, tick, player = toy
    dist = pd.concat([tf.group_distances(pairs, obs, tick, tf.Baseline(features, player), fold),
                      sc.scalar_distances(pairs, obs, values, fold, tick)], axis=1)
    groups = [tf.BASELINE, *tf.TICK_GROUPS, sc.JUMP_S, sc.INSPECT_S]
    z = sc.standardised(dist, pairs, pairs, dist, fold, groups=groups,
                        fitted={tf.BASELINE: tf.held_out, sc.INSPECT_S: sc.held_out_inspect})
    return dist, z


def test_the_general_standardisation_reproduces_run_py():
    toy = _toy()
    dist, z = _best_scalar(toy)
    _, fold, pairs, *_ = toy
    expected = tf.standardised(dist, pairs, pairs, dist, fold)
    groups = [tf.BASELINE, *tf.TICK_GROUPS]
    np.testing.assert_allclose(z[groups].to_numpy(), expected[groups].to_numpy(), equal_nan=True)


def test_an_unrelated_player_in_a_held_out_fold_does_not_move_the_scalar_inspect_score():
    toy = _toy()
    _, fold, pairs, _, values, _, player = toy
    other = 23  # a map of player 7
    a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
    held = ((fold[a] == fold[other]) | (fold[b] == fold[other])) & (a != other) & (b != other)
    dist_before, z_before = _best_scalar(toy)
    values.loc[other, ["inspect_round_share", "inspect_delay_s"]] += [3.0, 40.0]
    dist_after, z_after = _best_scalar(toy)
    np.testing.assert_array_equal(dist_after.loc[held, sc.INSPECT_S], dist_before.loc[held, sc.INSPECT_S])
    np.testing.assert_array_equal(z_after.loc[held, sc.INSPECT_S], z_before.loc[held, sc.INSPECT_S])
    # pairs from other folds, whose fit used that map, do move
    assert not np.array_equal(z_after.loc[~held, sc.INSPECT_S], z_before.loc[~held, sc.INSPECT_S])
    assert player[other] != player[0]


def test_scalar_jump_is_the_absolute_share_difference():
    toy = _toy()
    obs, fold, pairs, _, values, tick, _ = toy
    out = sc.scalar_distances(pairs, obs, values, fold, tick)
    share = values["scroll_share"].to_numpy()
    np.testing.assert_allclose(out[sc.JUMP_S], np.abs(share[pairs["a"]] - share[pairs["b"]]))
    assert any(c.startswith(f"{sc.INSPECT_S} | ") for c in out.columns)
