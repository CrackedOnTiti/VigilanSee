from collections import Counter

import numpy as np
import pandas as pd
import pytest

from experiments.spray_control import matched as m


def match(control, value, q=1):
    return (
        {"p": 1, control: q},
        set(),
        {"p": [[1] * 7] * 3, control: [[value] * 7] * 3},
        6,
    )


def test_controls_are_from_one_match_only():
    left, right = match("a", 4), match("b", 8)
    assert m.compare(left, right, 3) == Counter(compared=1, closer=1)
    assert not m.compare(left, right, 4)
    right[0]["a"] = 1  # Opposite roster, even with zero sprays.
    assert not m.compare(left, right, 3)


def test_equal_steps_both_sides_and_ties():
    assert not m.compare(match("a", 3, 1.01), match("b", 2), 3)
    assert m.compare(match("a", 1), match("b", 1), 3) == Counter(compared=1, ties=1)


def test_flagged_map_excludes_the_whole_match():
    left = match("a", 2)
    left[1].add("p")
    combined = m.collect_match([match("a", 2), left])
    assert not m.compare(combined, match("b", 3), 3)


def test_step_must_be_constant_across_maps():
    combined = m.collect_match([match("a", 2), match("a", 2, 1.01)])
    assert not m.compare(combined, match("b", 3), 3)
    with pytest.raises(ValueError, match="Roster"):
        m.collect_match([match("a", 2), match("b", 2)])


def test_pinned_manifest(tmp_path):
    path = tmp_path / "manifest.csv"
    path.write_text("other")
    with pytest.raises(ValueError, match="pinned"):
        m.selected(path)


def test_seven_pitch_displacements(monkeypatch):
    n = np.arange(43)
    ticks = pd.DataFrame(
        dict(
            steamid="p",
            tick=n,
            ammo=30 - n // 6,
            phase="live",
            alive=True,
            weapon="AK-47",
            round=0,
            btn_attack=True,
            has_command=True,
            pitch=0.01 * n,
            yaw=0.0,
        )
    )
    shots = ticks.iloc[::6][["steamid", "tick", "round"]].assign(weapon="weapon_ak47")
    monkeypatch.setattr(m.sensitivity, "samples", lambda t: t)
    monkeypatch.setattr(
        m.sensitivity, "estimates", lambda t: dict(step_pitch=0.01, step_yaw=0.01)
    )
    monkeypatch.setattr(m.pilot, "changed_step", lambda *_: False)
    steps, bad, curves, n = m.collect_map(ticks, shots)
    assert steps == {"p": 0.01} and not bad and curves["p"] == [[6] * 7] and n == 1
