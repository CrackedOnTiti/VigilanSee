"""Small maps exercise extraction without downloading a demo."""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

spec = importlib.util.spec_from_file_location(
    "crosshair_inputs", Path(__file__).resolve().parents[1] / "crosshair_inputs.py"
)
inputs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inputs)


@pytest.fixture
def sample():
    ticks = pd.DataFrame(
        {
            "round": 1,
            "tick": range(9),
            "steamid": "1",
            "side": "T",
            "alive": True,
            "phase": "live",
            "x": 0,
            "y": 0,
            "z": 0,
            "pitch": 0.0,
            "yaw": 0.0,
            "ducking": False,
            "weapon": "AK-47",
            "vx": 25.0,
            "vy": 0.0,
            "btn_attack": False,
        }
    )
    ticks.loc[3:5, "btn_attack"] = True
    target = ticks.assign(
        steamid="2", btn_attack=False, side="CT", x=100, alive=ticks.tick < 5
    )
    events = pd.DataFrame(
        [
            [1, 3, "1", "shot", None, "weapon_ak47"],
            [1, 5, "1", "shot", None, "weapon_ak47"],
            [1, 5, "1", "kill", "2", "ak47"],
        ],
        columns=inputs.EVENT_COLUMNS,
    )
    return pd.concat([ticks, target], ignore_index=True), events


def test_last_live_target_requires_same_tick_kill_and_previous_tick(sample):
    ticks, events = sample
    shots = inputs.candidates(ticks, events)
    assert shots.fallback.tolist() == [False, True]
    assert shots.angle.tolist() == [0, 0]
    assert shots.dist.tolist() == [100, 100]
    for incomplete in (ticks.drop(index=13), ticks):
        e = events if incomplete is not ticks else events.iloc[:2]
        shots = inputs.candidates(incomplete, e)
        assert len(shots) == 2 and pd.isna(shots.iloc[-1].steamid_v)


def test_attack_bit_and_shot_window(sample, monkeypatch):
    ticks, events = sample

    class Parser:
        def __init__(self, path):
            assert path == "demo.dem"

        def parse_ticks(self, fields):
            assert fields == ["usercmd_buttonstate_1"]
            return pd.DataFrame(
                {"tick": [8, 5, 4, 3], "steamid": 1, fields[0]: [2, 1, 2, 3]}
            )

    monkeypatch.setitem(sys.modules, "demoparser2", SimpleNamespace(DemoParser=Parser))
    _, cmd, old, deaths, moving, original = inputs.extract(ticks, events, "demo.dem", 7)
    assert cmd.held.all() and cmd.press.nunique() == 2
    assert old.press.nunique() == 1
    assert deaths.death.tolist() == [5]
    assert moving.set_index("steamid").at["1", "n"] == 2
    assert moving.mapid.eq(7).all()
    pd.testing.assert_frame_equal(moving, original)
    known = inputs.extract(ticks, events, "demo.dem", exclude_unknown=True)[4]
    assert known.n.tolist() == [1]


def test_unknown_attack_does_not_bridge_two_shots(sample):
    ticks, events = sample
    shots = events.iloc[:2].assign(id=[0, 1])
    held = ticks.btn_attack.astype("boolean")
    held.loc[4] = pd.NA
    assert inputs._label(shots, ticks, held).press.is_unique
    ticks.loc[3:5, "weapon"] = "M4A4"
    labels = inputs._label(shots, ticks, ticks.btn_attack)
    assert labels.press.is_unique and not labels.held.any()


def test_new_tables_keep_the_original_signal_separate(sample, tmp_path):
    ticks, events = sample
    old, new = tmp_path / "old.parquet", tmp_path / "new.parquet"
    ticks.to_parquet(old)
    ticks["legacy_btn_attack"] = ticks.btn_attack
    ticks["has_command"] = True
    ticks.loc[4, "has_command"] = False
    ticks.to_parquet(new)
    assert inputs.tick_columns([old]) == inputs.TICK_COLUMNS
    with pytest.raises(ValueError, match="Mixed"):
        inputs.tick_columns([old, new])
    frame = pd.read_parquet(new, columns=inputs.tick_columns([new]))
    _, command, stored, *_ = inputs.extract(frame, events, None)
    assert command.press.nunique() == 2
    assert stored.press.nunique() == 1
    frame["has_command"] = False
    with pytest.raises(ValueError, match="No command"):
        inputs.extract(frame, events, None)
