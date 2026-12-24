"""Frame-rate estimators and scene rules, on synthetic values (no demo needed)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import frames as fr


def test_tick_fps_from_render_times():
    # 4 frames spanning 0.6 tick -> 3 intervals of 0.2 tick -> 64 / 0.2 = 320 fps
    got = fr.tick_fps(np.array([4, 4, 2, 4, 4]), np.array([10.0, 10.0, 10.0, 10.0, 10.0]),
                      np.array([10.6, 10.75, 10.3, 10.0, 10.6]), np.array([True, True, True, True, False]))
    assert np.isclose(got[0], 320.0)
    assert np.isclose(got[1], 256.0)
    assert np.isnan(got[2:]).all()  # too few entries, zero span, not increasing


def test_nearby_counts_other_players_within_range():
    frame = pd.DataFrame({"tick": [0, 0, 0, 8, 8], "x": [0, 500, 3000, 0, 999.0], "y": 0.0, "z": 0.0})
    assert fr.nearby(frame).tolist() == [1, 1, 0, 1, 1]


def test_combat_window_is_inclusive():
    got = fr.combat(np.array([0, 100, 200, 300]), np.array([164, 400]))
    assert got.tolist() == [False, True, True, False]


def test_scene_labels():
    got = fr.scene(np.array([True, True, True, False]), np.array([0, 0, 2, 0]),
                   np.array([False, True, False, False]))
    assert got.tolist() == ["quiet", "combat", "other", "freeze"]


def test_estimates_use_the_quiet_percentile_and_minimums():
    rng = np.random.default_rng(0)
    fps = np.r_[rng.normal(300, 10, 400), rng.normal(200, 10, 150)]
    kind = np.array(["quiet"] * 400 + ["combat"] * 150)
    e = fr.estimates(fps, kind)
    assert np.isclose(e["fps_quiet"], np.percentile(fps[:400], 75))
    assert e["scene_drop"] < 0
    few = fr.estimates(fps[:100], kind[:100])
    assert np.isnan(few["fps_quiet"])


def test_r_squared():
    v = np.array([1.0, 1.0, 3.0, 3.0])
    assert np.isclose(fr.r_squared(v, np.array(["a", "a", "b", "b"])), 1.0)
    assert np.isclose(fr.r_squared(v, np.array(["a", "b", "a", "b"])), 0.0)
