"""Crosshair scoring on synthetic observations."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import crosshair_score as cs


def test_distance_averages_shared_contexts_only():
    left = {"ak": [0, 0], "m4": [4], "other": [99]}
    right = {"ak": [3, 3], "m4": [5]}
    assert cs.distance(left, right) == 2
    assert np.isnan(cs.distance(left, {}))
    with pytest.raises(ValueError, match="ak"):
        cs.distance(left, {"ak": [0]})


def test_extra_group_excludes_both_folds_and_ignores_constant_training_data():
    fold = np.array([0, 1, 2, 3, 4])
    pairs = pd.DataFrame({"a": [0], "b": [1]})
    pool = pd.DataFrame({"a": [0, 2, 2, 3], "b": [2, 1, 3, 4]})
    raw = pd.DataFrame({"mode": [5], "moving": [5]})
    ref = pd.DataFrame({"mode": [99, 98, 1, 3], "moving": [99, 98, 1, 1]})
    z = cs.standardise(raw, pairs, ref, pool, fold)
    assert z["mode"].item() == pytest.approx(3 / np.sqrt(2))
    assert np.isnan(z["moving"].item())


def test_empty_contexts_preserve_reference_and_paired_intervals(monkeypatch):
    monkeypatch.setattr(cs.run, "RESAMPLES", 20)
    player = np.repeat(np.arange(10), 3)
    demo = np.tile(np.arange(3), 10).astype(str)
    obs = pd.DataFrame(
        {"player": player, "name": "unknown", "match": demo, "demo": demo, "map": "m"}
    )
    features = pd.DataFrame(
        np.random.default_rng(0).normal(size=(30, 2)), columns=["habits.x", "buy.y"]
    )
    tick = [
        {
            "pitch": [k + 2, 1],
            "jump": [1, k + 1],
            "inspect": [k + 1, 4],
            "movement": np.zeros((27, 27)),
            "routes": {},
        }
        for k in range(30)
    ]
    groups = {g: [{} for _ in player] for g in cs.GROUPS}
    groups["moving"] = [{"pitch": [i]} for i in player]
    result = cs.score(obs, features, tick, {"command": groups})
    assert set(result.test) == {"all", "cross-match"}
    added = result[result.added]
    missing = added[added.group == "mode"]
    assert (missing.available == 0).all()
    assert (missing[["d_auc", "d_auc_lo", "d_auc_hi"]] == 0).all().all()
    assert (result[~result.added & (result.group == "moving")].auc == 1).all()
    np.testing.assert_array_equal(
        added[added.group == "combined"].auc, added[added.group == "moving"].auc
    )
