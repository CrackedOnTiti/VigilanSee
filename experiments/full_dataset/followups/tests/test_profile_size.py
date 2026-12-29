"""Checks of the computing shortcuts of profile_size.py: they must not change a number."""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("profile_size", HERE / "profile_size.py")
ps = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ps)


def test_chunked_shares_equal_typicality_shares():
    rng = np.random.default_rng(1)
    n, players = 600, 40
    pa, pb = rng.integers(0, players, n), rng.integers(0, players, n)
    same = rng.random(n) < 0.2
    pb[same] = pa[same]
    score = rng.random(n)
    score[::17] = np.nan
    draws = rng.multinomial(players, np.full(players, 1 / players), 120).astype(float)
    on = {"same": same, "pa": pa, "pb": pb, "draws": draws}
    pd.testing.assert_frame_equal(pd.DataFrame(ps.shares(score, block=7, **on)),
                                  pd.DataFrame(ps.ty.shares(score, **on)))


def test_transfer_eligibility_uses_the_other_side_only():
    player = np.array([0, 0, 0, 0, 1, 1])
    match = np.array(["m1", "m2", "m3", "m3", "m1", "m2"])
    name = np.array(["a", "a", "a", "a", "b", "b"])
    maps = ps.Maps(player, match, name, {"A": (["m1", "m2"], ["m3"])})
    assert maps.eligible(0, 0, "transfer").tolist() == [2, 3]
    assert maps.eligible(2, 0, "transfer").tolist() == [0, 1]
    assert maps.eligible(0, 1, "transfer").tolist() == [5]  # an impostor: other matches, as cross-match
    assert maps.eligible(4, 1, "transfer").size == 0  # not a transfer player


def test_population_is_fixed_for_every_k():
    player = np.repeat(np.arange(4), 5)
    match = np.array([f"m{i}" for i in range(20)])
    maps = ps.Maps(player, match, player.astype(str), {})
    t = ps.population(maps, "cross-match", 4)
    assert t["same"].sum() == 20
    assert (~t["same"]).sum() == 20 * 3


def test_move_sides_marks_both_sides_only():
    spec = importlib.util.spec_from_file_location("groups", HERE / "groups.py")
    groups = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(groups)
    groups.tf.TRANSFERS.clear()
    groups.tf.TRANSFERS.update({"A": (["m1"], ["m2", "m3"])})
    obs = pd.DataFrame({"name": ["a", "a", "a", "b"], "match": ["m1-x", "m2-y", "m4-z", "m1-x"]})
    assert groups.move_sides(obs).tolist() == [0, 1, -1, -1]
