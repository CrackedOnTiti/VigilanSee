"""The step estimator and the tick rules, on synthetic angles (no demo needed)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sensitivity as sv


def _changes(q: float, n: int = 600, seed: int = 0, noise: float = 0.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    counts = rng.integers(1, 40, n) * rng.choice([-1, 1], n)
    return counts * q + rng.normal(0, noise, n)


def test_step_recovers_the_true_step_not_a_divisor():
    for q in (0.0165, 0.022, 0.02205, 0.0343, 0.0506):
        assert abs(sv.step(_changes(q)) / q - 1) < 1e-3


def test_step_survives_float_noise_and_scores_the_lattice():
    d = _changes(0.022, noise=1e-5)
    q = sv.step(d)
    assert abs(q / 0.022 - 1) < 1e-3
    assert sv.lattice_share(d, q) > 0.99


def test_not_constant_changes_have_a_low_lattice_share():
    rng = np.random.default_rng(1)
    d = rng.uniform(-1, 1, 600)  # acceleration-like: no whole-count structure
    assert sv.lattice_share(d, sv.step(d)) < sv.LATTICE_OK


def test_wrap_handles_the_180_degree_seam():
    got = sv.wrap(np.array([-359.9, 359.9, 10.0, -180.0, 180.0]))
    assert np.allclose(got, [0.1, -0.1, 10.0, 180.0, 180.0])


def _ticks(n: int = 400, q: float = 0.022) -> pd.DataFrame:
    rng = np.random.default_rng(2)
    counts = rng.integers(-5, 6, n)
    yaw = ((np.cumsum(counts) * q + 179.0 + 180) % 360) - 180  # crosses the seam
    return pd.DataFrame({
        "tick": np.arange(n), "round": np.repeat([0, 1], n // 2), "phase": "live", "alive": True,
        "btn_attack": False, "weapon": "AK-47", "pitch": 0.0, "yaw": yaw,
        "mouse_dx": -np.sign(counts) * np.maximum(np.abs(counts) // 3, 1) * (counts != 0),
        "mouse_dy": 0, "is_scoped": False, "zoom_lvl": 0.0})


def test_samples_drop_firing_neighbours_round_changes_and_gaps():
    t = _ticks()
    t.loc[100, "btn_attack"] = True
    t = t.drop(index=300)  # a missing tick
    s = sv.samples(t)
    kept = set(s["tick"])
    assert not kept & {99, 100, 101}  # t-1, t, t+1 of the shot
    assert 200 not in kept  # first tick of round 1
    assert 301 not in kept  # its previous tick is missing


def test_estimates_find_the_step_across_the_seam_with_the_right_sign():
    e = sv.estimates(sv.samples(_ticks()))
    assert abs(e["step_yaw"] / 0.022 - 1) < 1e-3
    assert abs(e["sensitivity"] - 1.0) < 1e-3
    assert e["sign_yaw"] == 1.0
    assert np.isnan(e["step_scoped"])  # no scoped ticks


def test_missing_mouse_input_cannot_supply_a_step():
    t = _ticks()
    t["mouse_dx"] = np.nan
    t["mouse_dy"] = np.nan
    t["pitch"] = t["yaw"] / 4
    estimates = sv.estimates(sv.samples(t))
    for axis in ("yaw", "pitch"):
        assert estimates[f"samples_{axis}"] == 0
        assert np.isnan(estimates[f"step_{axis}"])


def test_no_interior_peak_leaves_the_step_and_share_unavailable():
    # All changes are smaller than the smallest step in the search grid.
    d = np.full(sv.MIN_SAMPLES, 0.001)
    step, n, share = sv._estimate(d, sv.MIN_SAMPLES)
    assert n == len(d)
    assert np.isnan(step) and np.isnan(share)


def test_samples_require_a_known_next_tick_in_the_same_round():
    t = _ticks().drop(index=99)
    kept = set(sv.samples(t)["tick"])
    assert {97, 101, 198, 201, 398} <= kept
    assert not kept & {98, 199, 399}  # missing tick, round boundary, end of demo


def test_missing_input_only_excludes_the_affected_axis():
    t = _ticks()
    t["pitch"] = np.arange(len(t)) * 0.022
    t["mouse_dy"] = 1.0
    t["mouse_dx"] = np.nan
    s = sv.samples(t)
    assert not sv.yaw_rows(s).any()
    assert sv.pitch_rows(s).all()
