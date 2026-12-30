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
