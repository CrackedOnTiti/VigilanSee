"""Check the opt-in command path without a demo file."""

import importlib.util
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "fingerprints.py"
spec = importlib.util.spec_from_file_location("tick_fingerprints", SCRIPT)
fp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fp)
common = importlib.import_module("common")


def test_common_imports_from_the_repository_root():
    # The CLI adds ml/ to sys.path. Check the package import without that change.
    subprocess.run([sys.executable, "-c", "import ml.common"], cwd=SCRIPT.parents[2], check=True)


@pytest.fixture
def demo(tmp_path):
    path = tmp_path / "sample.dem"
    path.touch()
    rows = pd.DataFrame(False, index=range(4), columns=common.FLAGS)
    rows["steamid"] = 1
    rows["tick"] = range(4)
    rows["active_weapon_name"] = "AK-47"
    rows["active_weapon_ammo"] = [28, 26, 22, 20]
    rows["total_rounds_played"] = 0
    rows["is_alive"] = True
    rows["is_walking"] = True
    rows["RELOAD"] = [False, True, False, True]
    rows["USE"] = True
    rows[common.HELD] = pd.array([8192, None, 8192, 0], dtype="UInt64")
    with patch.object(common, "DemoParser") as parser:
        def parse(props):
            return rows[["steamid", "tick", *props]].copy()
        parser.return_value.parse_ticks.side_effect = parse
        yield path, rows, parser.return_value


def test_missing_command_keeps_a_press_and_zero_releases_it(demo):
    path, _, parser = demo
    old = fp.habits.extract(fp.Demo(path))
    parser.parse_ticks.assert_called_once_with(common.STATE_PROPS)
    current = fp.Demo(path, command_buttons=True)
    new = fp.habits.extract(current)
    assert old.at["1", "clip_at_reload"] == 23
    assert new.at["1", "clip_at_reload"] == 28
    assert current.state().RELOAD.tolist() == [True, True, True, False]
    assert current.state().USE.tolist() == [False, True, False, False]
    assert current.state().is_walking.all()
    assert common.HELD not in current.state()
    assert parser.parse_ticks.call_count == 2


@pytest.mark.parametrize("key,bit", [("FORWARD", 3), ("BACK", 4), ("LEFT", 9), ("RIGHT", 10),
                                      ("INSPECT", 35), ("USE", 5), ("RELOAD", 13)])
def test_habits_reads_only_the_matching_key(demo, key, bit):
    path, rows, _ = demo
    rows.loc[0, common.HELD] = 1 << bit
    state = fp.Demo(path, command_buttons=True).state()
    pressed = state.iloc[0][common.KEYS]
    assert pressed.index[pressed.astype(bool)].tolist() == [key]


def test_comparison_cannot_overwrite_the_other_signal(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError):
        fp.check_output(fp.OUT, True)
    comparison = tmp_path / "pair"
    fp.check_output(comparison, True)
    with pytest.raises(ValueError):
        fp.check_output(comparison, False)
    (tmp_path / "first.csv").touch()
    with pytest.raises(ValueError):
        fp.check_output(tmp_path, True)
