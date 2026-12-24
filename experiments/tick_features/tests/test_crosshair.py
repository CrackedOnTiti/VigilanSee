"""Synthetic shots, without demo files."""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from crosshair import episodes, inventory, profile


def sample():
    shots = pd.DataFrame(
        {
            "mapid": 0,
            "id": range(5),
            "round": 1,
            "tick": [1, 7, 13, 19, 25],
            "steamid": "a",
            "steamid_v": "b",
            "weapon": "rifle",
            "angle": 4.0,
            "fallback": False,
            "dist": 600.0,
        }
    )
    press = shots[["mapid", "id"]].assign(held=True, press=1)
    deaths = pd.DataFrame(
        {"mapid": [0], "round": [1], "steamid_v": ["b"], "death": [26]}
    )
    return shots, press, deaths


def test_acquisition_and_release():
    shots, press, deaths = sample()
    shots.loc[1:3, "angle"] = 6
    assert episodes(shots, press, deaths)["mode"].tolist() == ["spray"]
    assert episodes(shots, press, deaths, strict=True)["mode"].tolist() == [
        "tap",
        "tap",
    ]
    press["press"] = range(5)
    assert episodes(shots, press, deaths).length.tolist() == [1, 1]
    with pytest.raises(ValueError, match="keys"):
        episodes(shots, press.iloc[:-1], deaths)


def test_target_death_change_and_previous_position():
    shots, press, deaths = sample()
    shots.loc[2, "fallback"] = True
    deaths["death"] = 13
    shots.loc[4, "steamid_v"] = "c"
    assert episodes(shots, press, deaths).length.tolist() == [3, 1]
    assert episodes(shots, press, deaths, strict=True).length.tolist() == [2, 1]
    assert episodes(
        shots, press, deaths, previous=True, strict=True
    ).length.tolist() == [3, 1]
    shots.loc[1:, "steamid_v"] = "c"
    assert episodes(shots, press, deaths).length.tolist() == [1, 4]


def test_gap_weapon_and_missing_hold():
    shots, press, deaths = sample()
    shots["tick"] = [1, 25, 50, 56, 62]
    deaths["death"] = 70
    shots.loc[4, "weapon"] = "pistol"
    assert episodes(shots, press, deaths).length.tolist() == [2, 2, 1]
    press.loc[2, "held"] = False
    assert episodes(shots, press, deaths).length.tolist() == [2, 1, 1, 1]


def test_support_keeps_observation_order_and_band_boundaries():
    shots, press, deaths = sample()
    shots["dist"] = [599, 600, 1199, 1200, 1500]
    press["press"] = range(5)
    h = episodes(shots, press, deaths)
    moving = pd.DataFrame(
        {"mapid": [0], "steamid": ["a"], "median": [2], "iqr": [3], "n": [10]}
    )
    groups, counts = profile([(0, "x"), (0, "a")], h, moving, {"rifle": "rifle"})
    assert groups["moving"][0] == {}
    assert groups["mode"][1]["near"].tolist() == [1, 0, 0]
    assert counts[["band_near", "band_mid", "band_far"]].values.tolist() == [
        [0, 0, 0],
        [1, 2, 2],
    ]


def test_unexpected_inventory(tmp_path):
    (tmp_path / "other.csv").touch()
    with pytest.raises(ValueError, match="development"):
        inventory(tmp_path)
