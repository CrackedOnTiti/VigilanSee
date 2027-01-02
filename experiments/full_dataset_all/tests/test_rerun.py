"""rerun.py and checkpoint.py rules on synthetic data only."""
import importlib.util
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rr = _load("full_dataset_all_rerun", HERE / "rerun.py")


def _obs(n_players: int = 400) -> pd.DataFrame:
    rng = np.random.default_rng(1)
    maps = rng.integers(1, 20, n_players)
    player = np.repeat([f"p{i:03d}" for i in range(n_players)], maps)
    return pd.DataFrame({"player": player, "name": [f"N{p}" for p in player], "match": "m", "demo": "d"})


def test_the_profile_subsample_holds_every_transfer_player_and_150_in_all():
    obs = _obs()
    keep = rr.profile_players(obs, {"Np001": ("a", "b"), "NP002": ("a", "b")})
    chosen = set(obs.loc[keep, "player"])
    assert len(chosen) == rr.PROFILE_PLAYERS
    assert {"p001", "p002"} <= chosen
    maps = obs["player"].value_counts()
    assert all(maps[p] >= rr.PROFILE_MIN_MAPS for p in chosen - {"p001", "p002"})
    assert (keep == rr.profile_players(obs, {"Np001": ("a", "b"), "NP002": ("a", "b")})).all()


def test_a_player_keeps_all_his_observations_or_none():
    obs = _obs()
    keep = rr.profile_players(obs, {})
    per = pd.Series(keep).groupby(obs["player"].to_numpy()).agg(["min", "max"])
    assert (per["min"] == per["max"]).all()


def test_the_cached_estimates_follow_the_observation_index(tmp_path, monkeypatch):
    record = {"estimates": {"1": {"obs": "1", "demo_id": "m__g", "player": "1", "step_yaw": 0.5},
                            "2": {"obs": "2", "demo_id": "m__g", "player": "2", "step_yaw": 0.7}},
              "cover": {"demo_id": "m__g"}, "names": {"1": "a", "2": "b"}}
    (tmp_path / "m__g.pkl").write_bytes(pickle.dumps(record))
    monkeypatch.setattr(rr, "MOUSE_EST", tmp_path)
    found, cover, names = rr.cached_map_estimates("m__g", pd.Series(["2", "1"], index=[7, 9]), None, None)
    assert [(e["obs"], e["player"], e["step_yaw"]) for e in found] == [(7, "2", 0.7), (9, "1", 0.5)]
    assert cover == {"demo_id": "m__g"} and names == {"1": "a", "2": "b"}


def test_the_sensitivity_join_covers_every_csv_row_of_the_selected_players(tmp_path):
    """Keyne's second point on #218: two players share a name, so mouse_sensitivity wrote "Ace-1" and "Ace-2".
    Only the second is selected. Joined after the selection, his name becomes "Ace" and no row matches."""
    ps = _load("profile_size", HERE.parent / "full_dataset" / "followups" / "profile_size.py")
    obs = pd.DataFrame({"player": ["11", "11", "12", "12", "13"], "name": ["Ace", "Ace", "ace", "ace", "Bo"],
                        "demo": ["d1", "d2", "d1", "d3", "d1"]})
    path = tmp_path / "estimates.csv"
    pd.DataFrame({"demo_id": ["d1", "d2", "d1", "d3", "d1"], "player": ["Ace-1", "Ace-1", "ace-2", "ace-2", "Bo"],
                  "step_yaw": [0.1, 0.2, 0.3, np.nan, 0.5]}).to_csv(path, index=False)
    keep = obs["player"].isin(["12", "13"]).to_numpy()
    features = pd.DataFrame({"x": range(5)})
    chosen, rows, tick = rr.select_profile(obs, features, list(range(5)), keep,
                                           lambda o: ps.sensitivity_steps(o, path))
    assert chosen["player"].tolist() == ["12", "12", "13"] and tick == [2, 3, 4] and rows["x"].tolist() == [2, 3, 4]
    np.testing.assert_array_equal(chosen["step_yaw"], [0.3, np.nan, 0.5])
    np.testing.assert_array_equal(ps.observation_steps(chosen), [0.3, np.nan, 0.5])
    coverage = rr.sensitivity_coverage(obs, keep, path)
    assert coverage == {"csv_rows_selected_players": 3, "csv_rows_joined": 3, "csv_finite_steps": 2,
                        "joined_finite_steps": 2}
    after = ps.sensitivity_steps(obs.loc[keep].reset_index(drop=True), path)  # the old order
    assert np.isnan(after[:2]).all()


def test_the_sensitivity_path_has_no_default():
    ps = _load("profile_size_default", HERE.parent / "full_dataset" / "followups" / "profile_size.py")
    import inspect
    assert inspect.signature(ps.sensitivity_steps).parameters["path"].default is inspect.Parameter.empty
