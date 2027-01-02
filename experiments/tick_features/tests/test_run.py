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
                "airborne": False, "ducking": False, "walking": False,
                **{key: False for key in schema.TICKS.names
                   if key == "has_command" or key.startswith("legacy_btn_")}})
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


def _map(tmp_path, monkeypatch, name, pitch=0.0):
    monkeypatch.setattr(r, "CACHE", tmp_path)
    monkeypatch.setattr(r, "TICKS", tmp_path / "ticks")
    monkeypatch.setattr(r, "FINGERPRINTS", tmp_path / "fp")
    r.FINGERPRINTS.mkdir(exist_ok=True)
    key = f"match__{name}"
    path = r.TICKS / "match" / name
    path.mkdir(parents=True, exist_ok=True)
    ticks = _tick_rows({"A": [(1, 0, "freeze"), (2, 0, "live"), (3, 0, "live"), (4, 0, "live")]})
    ticks["demo_id"] = key
    ticks["pitch"] = np.float32(pitch)
    schema.write(ticks, "ticks", path / "ticks.parquet")
    schema.write(schema.empty("events"), "events", path / "events.parquet")
    pd.DataFrame([{"map": name}]).to_parquet(path / "demo.parquet")
    pd.DataFrame([{"player": "A", "team": "test", "name": "a", "match": "match",
                   "habits.x": 1}]).to_csv(r.FINGERPRINTS / f"{key}.csv", index=False)
    return path


def test_cache_tracks_maps(tmp_path, monkeypatch):
    first = _map(tmp_path, monkeypatch, "m1")
    r.load_observations(r.TICKS, r.FINGERPRINTS, r.CACHE)
    _map(tmp_path, monkeypatch, "m2")
    obs, _, _ = r.load_observations(r.TICKS, r.FINGERPRINTS, r.CACHE)
    assert obs.demo.tolist() == ["match__m1", "match__m2"]
    first.rename(tmp_path / "removed")
    with np.testing.assert_raises(FileNotFoundError):
        r.load_observations(r.TICKS, r.FINGERPRINTS, r.CACHE)
    (r.FINGERPRINTS / "match__m1.csv").unlink()
    assert r.load_observations(r.TICKS, r.FINGERPRINTS, r.CACHE)[0].demo.tolist() == ["match__m2"]


def test_cache_refreshes_changed_vectors(tmp_path, monkeypatch):
    _map(tmp_path, monkeypatch, "m1")
    old = r.load_observations(r.TICKS, r.FINGERPRINTS, r.CACHE)[2][0]["pitch"]
    path = _map(tmp_path, monkeypatch, "m1", 15)
    expected = r.tick_vectors(path)["A"]["pitch"]
    assert not np.array_equal(old, expected)
    _, _, vectors = r.load_observations(r.TICKS, r.FINGERPRINTS, r.CACHE)
    np.testing.assert_array_equal(vectors[0]["pitch"], expected)


def test_refresh_metadata_without_rebuilding_vectors(tmp_path, monkeypatch):
    folder = _map(tmp_path, monkeypatch, "m1")
    r.load_observations(r.TICKS, r.FINGERPRINTS, r.CACHE)

    def unexpected(_):
        raise AssertionError("unchanged vectors were recomputed")

    monkeypatch.setattr(r, "tick_vectors", unexpected)
    csv = r.FINGERPRINTS / "match__m1.csv"
    table = pd.read_csv(csv)
    table["habits.x"] = 7
    table.to_csv(csv, index=False)
    assert r.load_observations(r.TICKS, r.FINGERPRINTS, r.CACHE)[1]["habits.x"].tolist() == [7.0]
    pd.DataFrame([{"map": "new"}]).to_parquet(folder / "demo.parquet")
    assert r.load_observations(r.TICKS, r.FINGERPRINTS, r.CACHE)[0]["map"].tolist() == ["new"]


def test_refuse_changed_inputs_during_load(tmp_path, monkeypatch):
    _map(tmp_path, monkeypatch, "m1")
    original = r.tick_vectors

    def replace(folder):
        _map(tmp_path, monkeypatch, "m1", 15)
        return original(folder)

    monkeypatch.setattr(r, "tick_vectors", replace)
    with np.testing.assert_raises_regex(RuntimeError, "inputs changed"):
        r.load_observations(r.TICKS, r.FINGERPRINTS, r.CACHE)
    assert not (tmp_path / "observations_v2.pkl").exists()


def test_unmatched_csv_cannot_add_features(tmp_path, monkeypatch):
    _map(tmp_path, monkeypatch, "m1")
    _map(tmp_path, monkeypatch, "m2")
    csv = r.FINGERPRINTS / "match__m2.csv"
    unrelated = pd.read_csv(csv).assign(player="B")
    unrelated["buy.unrelated"] = 3
    unrelated.to_csv(csv, index=False)
    for _ in range(2):
        obs, features, vectors = r.load_observations(r.TICKS, r.FINGERPRINTS, r.CACHE)
        assert len(obs) == len(features) == len(vectors) == 1
        assert features.columns.tolist() == ["habits.x"]


def test_changing_source_folders_with_one_cache(tmp_path, monkeypatch):
    cache = tmp_path / "new" / "cache"
    for attempt, pitch in enumerate((0, 20, 0)):
        root = tmp_path / str(attempt)
        root.mkdir()
        d = _map(root, monkeypatch, "m", pitch)
        actual = r.load_observations(r.TICKS, r.FINGERPRINTS, cache)
        np.testing.assert_equal(actual[2][0], r.tick_vectors(d)["A"])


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


def test_a_transfer_side_can_be_a_list_of_match_folders():
    obs = pd.DataFrame({"player": ["1", "1", "1", "2"], "name": ["a", "a", "a", "b"],
                        "match": ["p-1", "q-7", "z-3", "p-1"], "demo": ["d1", "d2", "d3", "d1"]})
    pairs = r.transfer_pairs(obs, {"a": (["p-1", "q-7"], ["z-3"])})
    assert pairs[["a", "b", "same"]].values.tolist() == [[2, 0, True], [2, 1, True], [2, 3, False]]
    with pytest.raises(ValueError, match="both match"):
        r.transfer_pairs(obs, {"a": (["p-1", "z"], ["z-3"])})


def test_the_full_dataset_switch_sets_inputs_and_transfers(tmp_path, monkeypatch):
    moves = tmp_path / "transfers.json"
    moves.write_text('{"a": [["p-1"], ["z-3"]]}')
    saved = (r.TICKS, r.FINGERPRINTS, r.CACHE, dict(r.TRANSFERS))
    monkeypatch.setattr(r, "FULL_TRANSFERS", moves)
    try:
        out = r.use_full_dataset(Path("experiments/per_map_norm"))
        assert out == Path("experiments/full_dataset/per_map_norm")
        assert (r.TICKS, r.FINGERPRINTS, r.CACHE) == (r.FULL_TICKS, r.FULL_FINGERPRINTS, r.FULL_CACHE)
        assert r.TRANSFERS == {"a": (["p-1"], ["z-3"])}
        obs = pd.DataFrame({"player": ["1", "1"], "name": ["a", "a"], "match": ["p-1", "z-3"],
                            "demo": ["d1", "d2"]})
        assert r.transfer_pairs(obs)[["a", "b", "same"]].values.tolist() == [[1, 0, True]]
    finally:
        r.TICKS, r.FINGERPRINTS, r.CACHE = saved[:3]
        r.TRANSFERS.clear()
        r.TRANSFERS.update(saved[3])


# ---------- feature kinds ----------


def test_every_feature_group_is_labelled_config_or_behaviour():
    parts = {part for members in r.FEATURE_SETS.values() for group in members for part in group.split(",")}
    assert parts == set(r.GROUP_KIND)
    assert set(r.GROUP_KIND.values()) == {"config", "behaviour"}
    assert r.kinds([r.BASELINE]) == {"behaviour", "config"}
    assert r.kinds(["movement", "inspect"]) == {"behaviour"}
    assert r.kinds(["jump"]) == {"config"}


# ---------- all-maps mode (experiments/full_dataset_all/) ----------


def _transfer_obs():
    names = ["a", "a", "a", "a", "b", "b", "c", "c", "c"]
    match = ["old-1", "old-2", "new-1", "new-2", "old-1", "new-1", "old-2", "new-2", "x-3"]
    return pd.DataFrame({"name": names, "player": names, "match": match, "demo": range(9), "map": "m"})


def test_the_numpy_transfer_rows_equal_the_loop():
    obs = _transfer_obs()
    moves = {"a": ("old", "new"), "c": (["old-2"], ["new-2", "x-3"])}
    loop = r.transfer_pairs(obs, moves)
    fast = r._transfer_rows_numpy(obs, moves)
    pd.testing.assert_frame_equal(loop.astype({"a": int, "b": int}), fast.astype({"a": int, "b": int}))


def test_no_pair_cap_and_no_vectors_outside_the_all_maps_mode():
    assert r.MAX_PAIRS is None and r.VECTORS is None
    pairs = pd.DataFrame({"a": range(10), "b": range(1, 11), "same": [True] + [False] * 9})
    assert r.cap_pairs(pairs, 0) is pairs


def test_the_cap_keeps_the_share_of_positives_and_the_order(monkeypatch):
    monkeypatch.setattr(r, "MAX_PAIRS", 100)
    same = np.r_[np.ones(100, bool), np.zeros(900, bool)]
    pairs = pd.DataFrame({"a": np.arange(1000), "b": np.arange(1000) + 1, "same": same})
    kept = r.cap_pairs(pairs, 0)
    assert len(kept) == 100 and kept["same"].sum() == 10
    assert kept["a"].is_monotonic_increasing
    pd.testing.assert_frame_equal(kept, r.cap_pairs(pairs, 0))  # seeded: the same draw every time
    assert not kept.equals(r.cap_pairs(pairs, 1))  # cross-match draws with its own generator


def test_the_transfer_cap_keeps_every_positive(monkeypatch):
    monkeypatch.setattr(r, "MAX_PAIRS", 50)
    same = np.r_[np.ones(20, bool), np.zeros(500, bool)]
    pairs = pd.DataFrame({"a": np.arange(520), "b": np.arange(520), "same": same, "transfer": "x"})
    kept = r.cap_pairs(pairs, 2)
    assert len(kept) == 50 and kept["same"].sum() == 20


def test_vectors_are_read_from_the_stream_files_in_the_all_maps_mode(tmp_path, monkeypatch):
    ticks, fingerprints, vectors = tmp_path / "ticks", tmp_path / "fp", tmp_path / "vectors"
    folder = ticks / "m1" / "g1"
    folder.mkdir(parents=True)
    fingerprints.mkdir()
    vectors.mkdir()
    pd.DataFrame({"type": ["x"]}).to_parquet(folder / "events.parquet")
    pd.DataFrame({"map": ["de_x"], "steamid": ["1"], "name": ["p"]}).to_parquet(folder / "demo.parquet")
    pd.DataFrame({"player": ["1"], "name": ["p"], "team": ["t"], "match": ["m1"], "habits.a": [1.0]}).to_csv(
        fingerprints / "m1__g1.csv", index=False)
    (vectors / "m1__g1.pkl").write_bytes(__import__("pickle").dumps({"1": {"jump": np.ones(17)}}))
    monkeypatch.setattr(r, "VECTORS", vectors)
    obs, features, tick = r.load_observations(ticks, fingerprints, tmp_path / "cache")
    assert list(obs["player"]) == ["1"] and tick[0]["jump"].sum() == 17


def test_the_parallel_tick_distances_equal_the_loop(tmp_path, monkeypatch):
    obs, fold, pairs, features, tick, player = _toy_experiment()
    obs = obs.assign(demo=obs["demo"].astype(str), map=np.where(obs["demo"] == "0", "m", "n"))
    loop = r.group_distances(pairs, obs, tick, r.Baseline(features, player), fold)
    monkeypatch.setattr(r, "MAX_PAIRS", 10**9)
    monkeypatch.setattr(r, "CACHE", tmp_path)
    monkeypatch.setattr(r, "WORKERS", 2)
    fast = r.group_distances(pairs, obs, tick, r.Baseline(features, player), fold)
    pd.testing.assert_frame_equal(loop, fast)
    pd.testing.assert_frame_equal(loop, r.group_distances(pairs, obs, tick, r.Baseline(features, player), fold))


def test_the_pair_cache_is_not_reused_when_a_vector_changes(tmp_path, monkeypatch):
    """Keyne's case on #218: one pair, same map and player keys, the second movement matrix changes. The old
    cache, keyed on those keys only, still returned the first distance (0)."""
    monkeypatch.setattr(r, "CACHE", tmp_path)
    monkeypatch.setattr(r, "WORKERS", 1)
    obs = pd.DataFrame({"player": ["x", "y"], "demo": ["d0", "d1"], "map": ["m", "m"]})
    a, b = np.array([0]), np.array([1])
    base = np.random.default_rng(3).integers(1, 9, size=(27, 27)).astype(float)
    vectors = {"pitch": [1, 2], "jump": [2, 1], "inspect": [1, 1], "routes": {}}
    first = [{**vectors, "movement": base}, {**vectors, "movement": base.copy()}]
    assert r._tick_columns_parallel(obs, first, a, b)["movement"][0] == 0
    changed = [first[0], {**vectors, "movement": base.T.copy()}]
    cached = r._tick_columns_parallel(obs, changed, a, b)["movement"][0]
    monkeypatch.setattr(r, "CACHE", tmp_path / "clean")
    clean = r._tick_columns_parallel(obs, changed, a, b)["movement"][0]
    assert clean > 0
    assert cached == clean


def test_the_pair_cache_key_follows_the_map_assignment():
    obs = pd.DataFrame({"player": ["x", "y"], "demo": ["d0", "d1"], "map": ["m", "m"]})
    tick = [{"pitch": [1], "jump": [1], "inspect": [1], "movement": np.ones((2, 2)), "routes": {"ct": [1.0]}}] * 2
    a, b = np.array([0]), np.array([1])
    key = r.pair_cache_key(obs, tick, a, b)
    assert key == r.pair_cache_key(obs.copy(), [dict(t) for t in tick], a, b)
    assert key != r.pair_cache_key(obs.assign(map=["m", "n"]), tick, a, b)
    assert key != r.pair_cache_key(obs, [tick[0], {**tick[1], "routes": {"ct": [2.0]}}], a, b)


def test_a_tie_for_first_is_rank_1_with_tied_counted():
    """Keyne's point on #215: rank counts only strictly closer candidates, so a shared first place is rank 1
    too. tied tells the two apart."""
    obs = pd.DataFrame({"player": ["t", "t", "u", "v"], "demo": ["m__a", "m__b", "m__c", "m__d"]})
    pairs = pd.DataFrame({"a": [0, 0, 0], "b": [1, 2, 3], "transfer": "T"})
    shared = r.transfer_ranks(pairs, np.array([0.5, 0.5, 0.9]), obs)
    assert shared[["rank", "tied"]].to_dict("records") == [{"rank": 1, "tied": 1}]
    unique = r.transfer_ranks(pairs, np.array([0.4, 0.5, 0.9]), obs)
    assert unique[["rank", "tied"]].to_dict("records") == [{"rank": 1, "tied": 0}]
