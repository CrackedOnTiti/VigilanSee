"""compare.py's cells join on synthetic rows only."""
import importlib.util
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("full_dataset_all_compare", HERE / "compare.py")
cp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cp)

KEYS = ["test", "pairs", "layer", "features"]


def _cells(pos: list[int]) -> pd.DataFrame:
    block = "pistol, both pass (all players)"
    labels = [("all pairs", "best set"), (block, "layer 1 pistol alone"), (block, "best set"),
              (block, "layer 2 pistol alone"), (block, "best set")]
    return pd.DataFrame({"test": "all", "pairs": [p for p, _ in labels], "features": [f for _, f in labels],
                         "auc": 0.9, "auc_lo": 0.8, "auc_hi": 0.95, "pos": pos})


def test_each_layer_block_keeps_its_own_baseline_row():
    table = cp.side_by_side(_cells([1, 2, 3, 4, 5]), _cells([10, 20, 30, 40, 50]), KEYS)
    assert len(table) == 5
    best = table[(table["pairs"] != "all pairs") & (table["features"] == "best set")]
    assert dict(zip(best["layer"], zip(best["pos_250"], best["pos_all"], strict=True), strict=True)) == {
        "1": (3, 30), "2": (5, 50)}
    assert table.loc[table["pairs"] == "all pairs", "layer"].tolist() == ["none"]


def test_a_key_repeated_on_one_side_stops_the_merge():
    old = _cells([1, 2, 3, 4, 5])
    twice = pd.concat([old, old.iloc[[0]]], ignore_index=True)
    with pytest.raises(pd.errors.MergeError):
        cp.side_by_side(twice, _cells([10, 20, 30, 40, 50]), KEYS)
