"""run.py on synthetic data only."""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("tick_features_run", HERE / "run.py")
r = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r)  # also puts ml/ticks on sys.path
import schema  # noqa: E402

# ---------- identity-disjoint standardisation ----------


def _toy_experiment():
    """10 players with 3 maps each, 5 folds of 2 players, 2 habits,buy columns and constant tick vectors
    (only the baseline is fitted, so only the baseline can leak). Keyne's reproduction on #93."""
    rng = np.random.default_rng(0)
    player = np.repeat(np.arange(10), 3)
    demo = np.tile(np.arange(3), 10)
    obs = pd.DataFrame({"player": player, "demo": demo, "match": demo, "map": "m"})
    fold = (np.random.default_rng([0, 1]).permutation(10) % 5)[player]
    pairs = r.sample_pairs(obs, rng, False)
    features = pd.DataFrame(rng.normal(size=(30, 2)), columns=["habits.x", "buy.y"])
    tick = [{"pitch": [k + 2, 1], "jump": [1, k + 1], "inspect": [k + 1, 4],
             "movement": np.zeros((27, 27)), "routes": {}} for k in range(30)]
    return obs, fold, pairs, features, tick, player


def _scores(toy):
    obs, fold, pairs, features, tick, player = toy
    dist = r.group_distances(pairs, obs, tick, r.Baseline(features, player), fold)
    z = r.standardised(dist, pairs, pairs, dist, fold)
    return dist[r.BASELINE].to_numpy(), r.set_distance(z, [r.BASELINE, "jump"])


def test_an_unrelated_player_in_a_held_out_fold_does_not_move_a_standardised_score():
    toy = _toy_experiment()
    _, fold, pairs, features, _, player = toy
    evaluated = pairs.index[(pairs["a"] == 0) & (pairs["b"] == 1)][0]  # player 0's first two maps
    other = 23  # a map of player 7, in player 0's fold
    assert player[other] != player[0] and fold[other] == fold[0]
    raw_before, combined_before = _scores(toy)
    features.loc[other, "habits.x"] += 5
    raw_after, combined_after = _scores(toy)
    assert raw_after[evaluated] == raw_before[evaluated]
    assert combined_after[evaluated] == combined_before[evaluated]
    # the same holds for every pair with a player in that fold, except the changed map's own pairs
    a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
    held_out = ((fold[a] == fold[other]) | (fold[b] == fold[other])) & (a != other) & (b != other)
    np.testing.assert_array_equal(combined_after[held_out], combined_before[held_out])

# ---------- tick vectors ----------


def _tick_rows(present: dict[str, list[tuple[int, int, str]]]) -> pd.DataFrame:
    """Rows shaped like schema.TICKS: present[steamid] = [(tick, round, phase), ...], alive, T side,
    walking along x."""
    rows = []
    for sid, ticks in present.items():
        for tick, rnd, phase in ticks:
            rows.append({
                "demo_id": "m__d", "tick": tick, "round": rnd, "phase": phase, "steamid": sid, "side": "T",
                "x": 10.0 * tick, "y": 0.0, "z": 0.0, "vx": 250.0, "vy": 0.0, "vz": 0.0,
                "pitch": 0.0, "yaw": 0.0, **{f"btn_{b}": False for b in schema.BUTTONS},
                "weapon": "AK-47", "ammo": 30, "alive": True,
                "airborne": False, "ducking": False, "walking": False})
    df = pd.DataFrame(rows)
    return df.astype({"tick": "int32", "round": "int16", "ammo": "int16",
                      **{c: "float32" for c in ("x", "y", "z", "vx", "vy", "vz", "pitch", "yaw")}})


def test_a_player_missing_from_the_first_live_tick_loses_only_that_route(tmp_path):
    # round 0: freeze at tick 1, live from tick 2; A only shows up at tick 3. round 1: both from the start.
    b = [(1, 0, "freeze"), (2, 0, "live"), (3, 0, "live"), (4, 0, "live"),
         (10, 1, "freeze"), (11, 1, "live"), (12, 1, "live"), (13, 1, "live")]
    a = [t for t in b if t[0] != 2]
    schema.write(_tick_rows({"A": a, "B": b}), "ticks", tmp_path / "ticks.parquet")
    schema.write(schema.empty("events"), "events", tmp_path / "events.parquet")
    out = r.tick_vectors(tmp_path)
    assert set(out) == {"A", "B"}
    assert len(out["B"]["routes"]["T"][0]) == 2  # both of B's rounds
    assert len(out["A"]["routes"]["T"][0]) == 1  # round 1 only
    assert out["A"]["movement"].sum() > 0  # A's other vectors are still computed


def test_a_late_player_has_no_route_but_the_opponent_keeps_the_ct_route(tmp_path):
    b = [(1, 0, "freeze")] + [(t, 0, "live") for t in range(2, 20)]
    ticks = _tick_rows({"A": [t for t in b if t[0] != 2], "B": b})
    ticks.loc[ticks["steamid"] == "B", "side"] = "CT"
    schema.write(ticks, "ticks", tmp_path / "ticks.parquet")
    schema.write(schema.empty("events"), "events", tmp_path / "events.parquet")
    out = r.tick_vectors(tmp_path)
    assert out["A"]["routes"] == {}
    assert out["A"]["movement"].sum() > 0
    assert set(out["B"]["routes"]) == {"CT"}


# ---------- data folders ----------


def test_matches_without_a_team_change_give_no_transfer_pair():
    obs = pd.DataFrame({"player": ["1", "1", "2"], "name": ["a", "a", "b"],
                        "match": ["x-1", "x-2", "x-1"], "demo": ["d1", "d2", "d1"]})
    assert r.transfer_pairs(obs, {}).empty
    assert r.transfer_pairs(obs).empty  # the 14-map transfers name other matches
    pairs = r.transfer_pairs(obs, {"a": ("x-1", "x-2")})
    assert pairs[["a", "b", "same"]].values.tolist() == [[1, 0, True], [1, 2, False]]


def test_a_transfer_name_on_two_steamids_is_rejected():
    obs = pd.DataFrame({"player": ["1", "2", "3"], "name": ["a", "A", "b"],
                        "match": ["x-1", "y-1", "x-1"], "demo": ["d1", "d2", "d1"]})
    with pytest.raises(ValueError, match="several SteamIDs"):
        r.transfer_pairs(obs, {"a": ("x", "y")})


def test_transfer_prefixes_sharing_a_match_are_rejected():
    obs = pd.DataFrame({"player": ["1", "1", "2"], "name": ["a", "a", "b"],
                        "match": ["x-1", "x-2", "y-1"], "demo": ["d1", "d2", "d3"]})
    with pytest.raises(ValueError, match="both match"):
        r.transfer_pairs(obs, {"a": ("x", "x-2")})
    with pytest.raises(ValueError, match="both match"):  # the shared match need not be the player's
        r.transfer_pairs(obs, {"a": ("y", "")})
