"""evaluate.py on synthetic data only."""
import numpy as np
import pandas as pd

import evaluate as ev

# ---------- runs of matches ----------


def _two_match_run():
    """Keyne's case on #28: player A's two query matches, C has no profile yet at the first one."""
    first = pd.Series({"A": 0.622, "B": 1.089, "C": np.nan}, name="m1")
    second = pd.Series({"A": 0.494, "B": 1.358, "C": 0.0}, name="m2")
    days = {"m1": np.datetime64("2026-01-01"), "m2": np.datetime64("2026-01-08")}
    return [("A", first), ("A", second)], days


def test_a_candidate_missing_from_one_match_of_a_run_is_not_judged_on_the_other():
    trials, days = _two_match_run()
    [(player, d)] = ev.in_a_row(trials, days, 2)
    assert player == "A"
    assert "C" not in d.index
    assert d.idxmin() == "A"
    np.testing.assert_allclose(d[["A", "B"]], [0.558, 1.2235])


def test_full_coverage_is_the_share_of_candidates_kept_in_the_runs():
    trials, days = _two_match_run()
    assert ev.full_coverage(trials, days, 2) == 2 / 3  # A and B kept, C dropped
    assert ev.full_coverage(trials, days, 1) == 1.0  # a single match: whoever has a distance counts
    assert np.isnan(ev.full_coverage(trials, days, 3))  # no run of 3


def test_a_match_average_also_needs_every_map():
    first = pd.Series({"A": 0.4, "B": 0.9, "C": np.nan}, name="map1")
    second = pd.Series({"A": 0.6, "B": 1.1, "C": 0.1}, name="map2")
    [(_, d)] = ev.per_match([("A", first), ("A", second)], pd.Series({"map1": "m", "map2": "m"}))
    np.testing.assert_allclose(d, [0.5, 1.0])
    assert d.index.tolist() == ["A", "B"]
