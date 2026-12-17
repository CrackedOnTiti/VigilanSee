"""A missing side affects only one opening route."""

import runpy
from pathlib import Path

import pandas as pd
import pytest

experiment = runpy.run_path(str(Path(__file__).with_name("run.py")))
schema = experiment["schema"]


def tick_table(schema, tick_rows):
    rows = []
    for i, (player, tick, demo) in enumerate(tick_rows):
        values = dict.fromkeys(schema.TICKS.names)
        values.update(
            demo_id=demo, tick=tick, round=0, phase="freeze" if tick == 1 else "live",
            steamid=player, side="T" if player == "A" else "CT",
            x=float(tick), y=float(i), vx=100.0, vy=5.0, yaw=1.0, pitch=0.0,
            alive=True, airborne=False, ducking=False, walking=False,
        )
        for button in schema.BUTTONS:
            values[f"btn_{button}"] = False
        rows.append(values)
    return pd.DataFrame(rows, columns=schema.TICKS.names)


@pytest.mark.parametrize("late", [False, True], ids=["control", "late_player"])
def test_skip_only_the_route_missing_its_starting_side(tmp_path, late):
    rows = [
        (p, t, "input")
        for t in range(1, 5)
        for p in "AB"
        if not (late and p == "A" and t == 2)
    ]
    schema.write(tick_table(schema, rows), "ticks", tmp_path / "ticks.parquet")
    schema.write(schema.empty("events"), "events", tmp_path / "events.parquet")
    vectors = experiment["tick_vectors"](tmp_path)
    assert "CT" in vectors["B"]["routes"]
    assert ("T" in vectors["A"]["routes"]) == (not late)
    assert "movement" in vectors["A"]
