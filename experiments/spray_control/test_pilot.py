import numpy as np
import pandas as pd
import pytest
from experiments.spray_control.pilot import (
    comparisons,
    development_maps,
    movements,
    period_steps,
    sprays,
)


def rifle():
    tick = np.arange(49)
    t = pd.DataFrame(
        {
            "tick": tick,
            "round": 0,
            "phase": "live",
            "alive": True,
            "weapon": "AK-47",
            "ammo": 30 - tick // 6,
            "btn_attack": True,
            "has_command": True,
        }
    )
    shots = t.iloc[::6][["tick", "round"]].assign(weapon="weapon_ak47")
    return t, shots


def test_long_spray_counted_once():
    t, shots = rifle()
    (run,) = list(sprays(t, shots))
    assert run[0] == "AK-47"
    np.testing.assert_array_equal(run[1], np.arange(0, 48, 6))


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("btn_attack", False),
        ("has_command", False),
        ("weapon", "M4A4"),
        ("round", 1),
        ("alive", False),
        ("phase", "post"),
        ("ammo", 30),
    ],
)
def test_break_between_shots(column, value):
    t, shots = rifle()
    t.loc[24 if column == "ammo" else 23, column] = value
    assert not list(sprays(t, shots))


def test_wrap_and_quiet_window():
    t, shots = rifle()
    t["pitch"] = 0.0
    t["yaw"] = np.where(t.tick == 0, 179.75, -179.75)
    d, quiet = movements(t, shots)["yaw"]
    assert d[1] == 0.5
    assert not quiet.any()


def test_replacements_match_the_replaced_side():
    rows = []
    for who, match, q, y in [
        ("a", 1, 0.02, 1),
        ("a", 2, 0.03, 2),
        ("b", 1, 0.02, 8),
        ("c", 2, 0.02, 1),
    ]:
        rows.extend(
            [
                {
                    "weapon": "AK-47",
                    "player": who,
                    "match": match,
                    "step": q,
                    "curve": np.full(7, y),
                    "changed": False,
                }
            ]
            * 3
        )
    result = comparisons(pd.DataFrame(rows))
    assert result.values.tolist() == [[1, 1.0, 6.0, 1]]


def test_wrong_input_set():
    with pytest.raises(ValueError, match="14 development"):
        development_maps(["other"])


def test_periods_need_complete_reviewed_maps():
    with pytest.raises(ValueError, match="No reviewed periods"):
        period_steps("other", np.array([0]), {})
    with pytest.raises(ValueError, match="Missing period"):
        period_steps("match-inferno", np.array([0, 10]), {})
