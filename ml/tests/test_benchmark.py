"""ml/benchmark.py on synthetic fingerprints: a row with no queries."""
import math
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import benchmark as bm
import evaluate as ev


@pytest.fixture
def two_players(tmp_path, monkeypatch):
    """Two players, three matches each, one team per player throughout: no cross-team query exists."""
    rows = []
    for m in range(3):
        for player, team, shift in (("1", "Alpha", 0.0), ("2", "Bravo", 5.0)):
            rows.append({"player": player, "name": f"p{player}", "team": team, "match": f"event-{m}",
                         "map_game": f"m{m}", "played_on": f"2026-0{m + 1}-01",
                         "habits.a": shift + m * 0.1, "habits.b": shift - m * 0.2})
    pd.DataFrame(rows).to_csv(tmp_path / "synthetic.csv", index=False)
    monkeypatch.setattr(ev, "FINGERPRINTS", tmp_path)
    bm.data_of.cache_clear()
    yield bm.Settings("habits", seed=0, resamples=20)
    bm.data_of.cache_clear()


def test_a_row_with_no_queries_is_reported_as_unavailable(two_players):
    records, _ = bm.trial_task(("xteam", "global", two_players))
    assert {r["metric"] for r in records} == {"auc", "detect"}
    for r in records:
        assert r["queries"] == 0
        assert math.isnan(r["value"])
        assert "no queries" in r["unavailable"]


def test_the_other_rows_still_run(two_players):
    records, _ = bm.trial_task(("lomo", "global", two_players))
    assert {r["queries"] for r in records} == {6}
    assert all(not math.isnan(r["value"]) for r in records)
    assert all(r.get("unavailable") is None for r in records)


def test_the_table_shows_the_reason(two_players):
    records = [*bm.trial_task(("lomo", "global", two_players))[0],
               *bm.trial_task(("xteam", "global", two_players))[0]]
    shown = bm.table(pd.DataFrame(records), ["lomo", "xteam"], ["global"], "player")
    xteam = [line for line in shown.splitlines() if line.startswith(bm.ROWS["xteam"].label)]
    assert xteam and all("unavailable (no queries" in line for line in xteam)
