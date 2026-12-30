"""ml/counts.py and ml/mixed.py on synthetic data only (issue #96)."""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ticks"))
import benchmark as bm
import counts
import evaluate as ev
import features as f
import mixed

# ---------- distances ----------


def test_js_is_zero_for_the_same_distribution_and_one_for_disjoint_ones():
    d = counts.js(np.array([[1, 2, 3], [5, 0, 0]]), np.array([[2, 4, 6], [0, 0, 7]]))
    np.testing.assert_allclose(d, [0.0, 1.0], atol=1e-12)


def test_js_is_nan_when_a_side_is_empty():
    assert np.isnan(counts.js(np.array([[0, 0]]), np.array([[1, 1]]))).all()


def test_js_matches_the_tick_features_formula():
    # experiments/tick_features/run.py js(): sqrt((KL(p||m) + KL(q||m)) / 2) in base 2
    p, q = np.array([3.0, 1.0, 0.0, 6.0]), np.array([1.0, 1.0, 4.0, 2.0])
    p, q = p / p.sum(), q / q.sum()
    m = (p + q) / 2
    kl = sum(x * math.log2(x / y) for x, y in zip(p, m, strict=True) if x > 0)
    kl += sum(x * math.log2(x / y) for x, y in zip(q, m, strict=True) if x > 0)
    assert counts.js(p, q)[0] == pytest.approx(math.sqrt(kl / 2))


def test_movement_is_the_symmetrised_row_divergence():
    rng = np.random.default_rng(0)
    a, b = rng.integers(0, 9, (27, 27)), rng.integers(0, 9, (27, 27))
    expected = (f.transition_divergence(a, b) + f.transition_divergence(b, a)) / 2
    assert counts.movement(a.ravel(), b.ravel())[0] == pytest.approx(expected)
    assert counts.movement(a.ravel(), a.ravel())[0] == pytest.approx(0.0, abs=1e-12)
    assert np.isnan(counts.movement(np.zeros(729), a.ravel())[0])


def test_every_group_has_its_size():
    assert counts.SIZES == {"pitch": 30, "inspect": 21, "jump": 17, "movement": 729}
    assert len(counts.columns()) == 797


# ---------- profiles ----------


def test_blend_without_a_cell_or_with_infinite_k_is_the_summed_profile():
    total = np.array([10.0, 30.0, 60.0])
    np.testing.assert_allclose(counts.blend(np.zeros(3), 0, total, 2.0), total)
    np.testing.assert_allclose(counts.blend(np.array([5.0, 0, 0]), 1, total, np.inf), total)


def test_blend_weighs_the_cell_by_n_over_n_plus_k():
    total, cell = np.array([10.0, 30.0, 60.0]), np.array([40.0, 0.0, 0.0])  # 2 maps there
    k = 2.0
    w = 2 / (2 + k)
    expected = (w * cell / cell.sum() + (1 - w) * total / total.sum()) * total.sum()
    np.testing.assert_allclose(counts.blend(cell, 2, total, k), expected)
    # k = 0: the cell's own frequencies, in the scale of the summed profile
    np.testing.assert_allclose(counts.blend(cell, 2, total, 0.0), [100.0, 0.0, 0.0])


def test_straub_k_is_small_when_the_map_matters_and_large_when_it_does_not():
    rng = np.random.default_rng(1)
    rows, index = [], []
    for player in range(8):
        for game in range(12):
            name = ("dust2", "nuke")[game % 2]
            p = [0.8, 0.2] if name == "dust2" else [0.2, 0.8]
            rows.append(np.r_[rng.multinomial(400, p), np.zeros(15)])
            index.append((str(player), f"m/{player}-{game}-{name}"))
    frame = pd.DataFrame(rows, columns=[f"jump.{i}" for i in range(17)],
                         index=pd.MultiIndex.from_tuples(index))
    assert counts.straub_k(frame, "jump") < 0.1
    flat = frame.copy()
    flat.iloc[:, :2] = [rng.multinomial(400, [0.5, 0.5]) for _ in range(len(flat))]
    assert counts.straub_k(flat, "jump") > counts.straub_k(frame, "jump") * 50


# ---------- storage ----------


def test_the_count_table_round_trips(tmp_path):
    vectors = {"7": {"pitch": np.arange(30), "inspect": np.ones(21), "jump": np.arange(17),
                     "movement": np.eye(27)}}
    counts.map_table(vectors).to_csv(tmp_path / "event-a-vs-b__a-vs-b-m1-dust2.csv", index=False)
    loaded = counts.load_counts(["jump", "movement"], tmp_path)
    assert list(loaded.index) == [("7", "event-a-vs-b/a-vs-b-m1-dust2")]
    assert loaded.shape == (1, 17 + 729)
    np.testing.assert_array_equal(counts.block(loaded, "jump")[0], np.arange(17))
    np.testing.assert_array_equal(counts.block(loaded, "movement")[0], np.eye(27).ravel())


def test_a_wrong_size_is_refused():
    with pytest.raises(AssertionError):
        counts.map_table({"7": {"pitch": np.ones(29), "inspect": np.ones(21), "jump": np.ones(17),
                                "movement": np.ones(729)}})


def test_held_out_tick_tables_are_refused(tmp_path):
    folder = tmp_path / "heldout_singapore" / "pgl-major-singapore-2026-x" / "m1"
    folder.mkdir(parents=True)
    (folder / "ticks.parquet").write_bytes(b"")
    with pytest.raises(SystemExit, match="held-out"):
        counts.extract(tmp_path / "heldout_singapore", tmp_path / "out")
    assert not (tmp_path / "out").exists()


def stub_extraction(tmp_path, monkeypatch, maps: dict[str, list[str]]) -> Path:
    """Tick folders <ticks>/<match>/<map>/ holding the given files; map_vectors is stubbed (no Parquet)."""
    ticks = tmp_path / "ticks"
    for folder, files in maps.items():
        (ticks / folder).mkdir(parents=True, exist_ok=True)
        for name in files:
            (ticks / folder / name).write_bytes(b"")
    vector = {"pitch": np.ones(30), "inspect": np.ones(21), "jump": np.ones(17), "movement": np.ones(729)}
    monkeypatch.setattr(counts, "map_vectors", lambda folder: {"7": vector})
    return ticks


def test_a_reused_output_folder_loads_only_the_last_extraction(tmp_path, monkeypatch):
    out = tmp_path / "out"
    first = stub_extraction(tmp_path / "1", monkeypatch, {"event-a/m1-a": ["ticks.parquet"],
                                                          "event-b/m1-b": ["ticks.parquet"]})
    assert counts.extract(first, out) == 2
    second = stub_extraction(tmp_path / "2", monkeypatch, {"event-b/m1-b": ["ticks.parquet"]})
    assert counts.extract(second, out) == 1
    assert len(list(out.glob("*__*.csv"))) == 2  # A's CSV is still in the folder
    loaded = counts.load_counts(["jump"], out)
    assert list(loaded.index.get_level_values(1)) == ["event-b/m1-b"]


def test_split_recordings_stop_the_extraction(tmp_path, monkeypatch):
    out = tmp_path / "out"
    ticks = stub_extraction(tmp_path, monkeypatch, {
        "event-b/m1-b": ["ticks.parquet"],
        "event-c/m1-c": ["ticks-p1.parquet", "ticks-p2.parquet", "ticks-p3.parquet"]})
    with pytest.raises(SystemExit, match="split recordings are not supported"):
        counts.extract(ticks, out)
    assert not out.exists()


def test_an_older_source_record_must_match_the_folder(tmp_path):
    vectors = {"7": {"pitch": np.ones(30), "inspect": np.ones(21), "jump": np.ones(17),
                     "movement": np.ones(729)}}
    for name in ("event-a__m1-a", "event-b__m1-b"):
        counts.map_table(vectors).to_csv(tmp_path / f"{name}.csv", index=False)
    (tmp_path / counts.SOURCE).write_text('{"ticks": "x", "maps": 1}')
    with pytest.raises(SystemExit, match=r"2 count CSVs but source\.json records 1 maps"):
        counts.load_counts(["jump"], tmp_path)
    (tmp_path / counts.SOURCE).write_text('{"ticks": "x", "maps": 2}')
    assert len(counts.load_counts(["jump"], tmp_path)) == 2


# ---------- combination ----------


def test_combine_is_the_mean_of_the_standardised_groups_present():
    d = {"z": np.array([3.0, 5.0, np.nan]), "jump": np.array([0.5, np.nan, np.nan])}
    scale = {"z": (1.0, 2.0), "jump": (0.25, 0.25)}
    out = mixed.combine(d, scale)
    np.testing.assert_allclose(out[:2], [(1.0 + 1.0) / 2, 2.0])
    assert np.isnan(out[2])


def test_training_pairs_keep_every_positive_and_nine_negatives_each():
    player = np.repeat(np.arange(10), 4)
    demo = np.arange(40)
    a, b = mixed.training_pairs(player, demo, np.arange(40), np.random.default_rng(0))
    same = player[a] == player[b]
    assert same.sum() == 10 * 6
    assert (~same).sum() == 9 * 60


def test_a_set_without_count_groups_takes_the_old_path():
    assert not bm.Settings("habits,buy", 0, 10).is_mixed
    assert bm.Settings("habits,buy,jump", 0, 10).is_mixed
    assert counts.split(["habits", "jump", "buy", "movement"]) == (["habits", "buy"], ["jump", "movement"])


# ---------- the benchmark on a synthetic data set ----------

PLAYERS, MATCHES = 36, 6
MAPS = ("dust2", "nuke", "mirage")


@pytest.fixture
def synthetic(tmp_path, monkeypatch):
    """36 players (6 per Zhang fold), 6 matches each over 6 days, 3 maps per match. habits.a is noise;
    each player has his own jump distribution, so only the count group can identify him. Teams change
    at match 3 for the first 4 players (a cross-team row exists)."""
    rng = np.random.default_rng(3)
    fingerprints, count_dir = tmp_path / "fingerprints", tmp_path / "counts"
    fingerprints.mkdir()
    count_dir.mkdir()
    own = rng.dirichlet(np.ones(17), PLAYERS)
    for m in range(MATCHES):
        players = np.arange(PLAYERS)
        match = f"event-2026-match{m}"
        for g, name in enumerate(MAPS):
            map_game = f"x-vs-y-m{g + 1}-{name}"
            rows, vectors = [], {}
            for p in players:
                team = f"team{p // 5}" if (p >= 4 or m < 3) else f"other{p}"
                rows.append({"player": str(p), "name": f"p{p}", "team": team, "match": match,
                             "map_game": map_game, "played_on": f"2026-01-{m + 1:02d}",
                             "habits.a": rng.normal(), "habits.b": rng.normal()})
                vectors[str(p)] = {"pitch": rng.multinomial(300, np.ones(30) / 30),
                                   "inspect": rng.multinomial(50, np.ones(21) / 21),
                                   "jump": rng.multinomial(300, own[p]),
                                   "movement": rng.multinomial(2000, np.ones(729) / 729)}
            pd.DataFrame(rows).to_csv(fingerprints / f"{match}__{map_game}.csv", index=False)
            counts.map_table(vectors).to_csv(count_dir / f"{match}__{map_game}.csv", index=False)
    monkeypatch.setattr(ev, "FINGERPRINTS", fingerprints)
    bm.data_of.cache_clear()
    bm.mixed_of.cache_clear()
    yield fingerprints, count_dir
    bm.data_of.cache_clear()
    bm.mixed_of.cache_clear()


def settings(features: str, synthetic) -> bm.Settings:
    fingerprints, count_dir = synthetic
    return bm.Settings(features, seed=0, resamples=20, fingerprints=str(fingerprints), counts=str(count_dir))


def auc_of(records: list[dict]) -> float:
    return next(r["value"] for r in records if r["metric"] == "auc")


@pytest.mark.parametrize("row", ["lomo", "chrono", "xteam"])
@pytest.mark.parametrize("config", ["global", "k2", "straub"])
def test_the_count_group_carries_identity_in_the_profile_rows(synthetic, row, config):
    old, _ = bm.trial_task((row, config, settings("habits", synthetic)))
    new, _ = bm.trial_task((row, config, settings("habits,jump", synthetic)))
    assert auc_of(new) > 0.9
    assert auc_of(new) > auc_of(old) + 0.2
    assert all(r.get("unavailable") is None for r in new)


def test_zhang_rows_run_for_a_mixed_set(synthetic):
    records, _ = bm.zhang_task((("zhang-a", "zhang-b"), ("global", "k2", "straub"), settings("habits,jump",
                                                                                            synthetic)))
    frame = pd.DataFrame(records)
    a = frame[frame["evaluation"].str.startswith("Zhang Test A") & (frame["metric"] == "auc")]
    assert a["value"].iloc[0] > 0.9
    b = frame[frame["evaluation"].str.startswith("Zhang Test B")]
    assert len(b) and b["value"].notna().all()
    assert set(b["config"]) == {"any", "global", "k2", "straub"}


def test_a_count_only_set_runs(synthetic):
    records, _ = bm.trial_task(("lomo", "global", settings("jump", synthetic)))
    assert auc_of(records) > 0.9


def test_a_noise_group_does_not_identify(synthetic):
    records, _ = bm.trial_task(("lomo", "global", settings("movement", synthetic)))
    assert auc_of(records) < 0.7


# ---------- order of the z-scored columns (Keyne's case in #212) ----------


def write_constant_habit(tmp_path, monkeypatch, with_b: bool = True):
    """18 players, three matches, two maps each. habits.a is constant per player (no spread within a
    player, so past_standard drops it), habits.b varies, every player has his own jump distribution."""
    rng = np.random.default_rng(5)
    fingerprints, count_dir = tmp_path / "fingerprints", tmp_path / "counts"
    fingerprints.mkdir()
    count_dir.mkdir()
    own = rng.dirichlet(np.ones(17), 18)
    level = rng.normal(size=18)
    for m in range(3):
        match = f"event-2026-match{m}"
        for g, name in enumerate(("dust2", "nuke")):
            map_game = f"x-vs-y-m{g + 1}-{name}"
            rows, vectors = [], {}
            for p in range(18):
                rows.append({"player": str(p), "name": f"p{p}", "team": f"team{p // 5}", "match": match,
                             "map_game": map_game, "played_on": f"2026-01-{m + 1:02d}",
                             "habits.a": level[p], "habits.b": level[p] + rng.normal()})
                if not with_b:
                    del rows[-1]["habits.b"]
                vectors[str(p)] = {"pitch": rng.multinomial(300, np.ones(30) / 30),
                                   "inspect": rng.multinomial(50, np.ones(21) / 21),
                                   "jump": rng.multinomial(300, own[p]),
                                   "movement": rng.multinomial(2000, np.ones(729) / 729)}
            pd.DataFrame(rows).to_csv(fingerprints / f"{match}__{map_game}.csv", index=False)
            counts.map_table(vectors).to_csv(count_dir / f"{match}__{map_game}.csv", index=False)
    monkeypatch.setattr(ev, "FINGERPRINTS", fingerprints)
    bm.data_of.cache_clear()
    bm.mixed_of.cache_clear()
    return count_dir


@pytest.fixture
def constant_habit(tmp_path, monkeypatch):
    return write_constant_habit(tmp_path, monkeypatch)


def distance_vectors(data: mixed.Mixed, config: str) -> dict:
    return {(p, d.name): d.sort_index() for p, d in mixed.lomo(data, config, 0)}


@pytest.mark.parametrize("config", ["straub", "global", "k2"])
def test_swapping_the_z_columns_changes_no_distance(constant_habit, config):
    data = mixed.Mixed.load("habits,jump", constant_habit)
    swapped = mixed.replace(data, raw=data.raw[list(reversed(data.raw.columns))])
    before, after = distance_vectors(data, config), distance_vectors(swapped, config)
    assert len(before) == 108 and before.keys() == after.keys()
    for key, d in before.items():
        pd.testing.assert_series_equal(d, after[key], rtol=1e-12, atol=0)


def test_zhang_test_a_keeps_the_count_group_when_no_habit_is_usable(tmp_path, monkeypatch):
    """habits.a alone has no spread within a player: the z group is empty, the jump group still scores."""
    constant_habit = write_constant_habit(tmp_path, monkeypatch, with_b=False)
    records, _ = bm.zhang_task((("zhang-a",), ("global",),
                                bm.Settings("habits,jump", seed=0, resamples=20,
                                            fingerprints=str(ev.FINGERPRINTS), counts=str(constant_habit))))
    frame = pd.DataFrame(records)
    a = frame[frame["evaluation"].str.startswith("Zhang Test A") & (frame["metric"] == "auc")]
    assert len(a) and a["value"].notna().all()
    bm.data_of.cache_clear()
    bm.mixed_of.cache_clear()
