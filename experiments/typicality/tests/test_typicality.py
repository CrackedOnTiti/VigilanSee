"""experiments/typicality/run.py on synthetic distances only."""
import importlib.util
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

RUN = Path(__file__).resolve().parents[1] / "run.py"
_spec = importlib.util.spec_from_file_location("typicality_run", RUN)
ty = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ty)
tf = ty.tf


def _synthetic(seed=0):
    """10 players in 5 folds, 3 maps each (map names alternate), every pair of maps; smaller distances for
    the same player, every held_out() column of habits,buy present."""
    rng = np.random.default_rng(seed)
    player = np.repeat(np.arange(10), 3)
    fold = player % 5
    maps = np.array(["ancient", "mirage"])[np.arange(len(player)) % 2]
    a, b = np.triu_indices(len(player), 1)
    pairs = pd.DataFrame({"a": a, "b": b, "same": player[a] == player[b]})
    shift = np.where(pairs["same"], -1.0, 0.0)
    groups = [tf.BASELINE, *tf.TICK_GROUPS]
    dist = pd.DataFrame({g: rng.normal(size=len(pairs)) + shift for g in groups})
    for size in range(1, 5):
        for excluded in itertools.combinations(range(5), size):
            dist[tf.held_out(excluded)] = dist[tf.BASELINE] + rng.normal(scale=0.1, size=len(pairs))
    return pairs, dist, fold, maps


def test_typicality_is_the_share_of_genuine_distances_strictly_below():
    genuine = np.array([1.0, 2.0, 3.0, 4.0, np.nan])
    out = ty.typicality(np.array([0.5, 2.0, 2.5, 9.0, np.nan]), genuine)
    assert out[:4].tolist() == [0.0, 0.25, 0.5, 1.0]
    assert np.isnan(out[4])
    assert np.isnan(ty.typicality(np.array([1.0]), np.array([]))).all()


def test_held_out_pairs_never_enter_a_reference():
    pairs, dist, fold, maps = _synthetic()
    scored, _ = ty.fold_typicality(dist, pairs, pairs, dist, fold, maps=maps)
    pair_folds = np.sort(np.c_[fold[pairs["a"]], fold[pairs["b"]]], axis=1)
    held = (pair_folds == [0, 1]).all(axis=1)
    # Change every reference pair that involves a player of fold 0 or 1, the held-out folds of `held`.
    touched = np.isin(np.c_[fold[pairs["a"]], fold[pairs["b"]]], [0, 1]).any(axis=1)
    changed = dist.copy()
    changed.loc[touched] = np.random.default_rng(1).normal(size=(touched.sum(), dist.shape[1])) * 50
    changed.loc[held] = dist.loc[held]
    again, _ = ty.fold_typicality(dist, pairs, pairs, changed, fold, maps=maps)
    assert np.allclose(scored.loc[held].to_numpy(), again.loc[held].to_numpy(), equal_nan=True)
    other = (pair_folds == [2, 3]).all(axis=1)
    assert not np.allclose(scored.loc[other, "pooled"], again.loc[other, "pooled"])


def test_each_context_uses_its_own_reference():
    pairs, dist, fold, maps = _synthetic()
    scored, sizes = ty.fold_typicality(dist, pairs, pairs, dist, fold, maps=maps)
    same_map = maps[pairs["a"]] == maps[pairs["b"]]
    pair_folds = np.sort(np.c_[fold[pairs["a"]], fold[pairs["b"]]], axis=1)
    rows = (pair_folds == [0, 1]).all(axis=1)
    train = ~np.isin(np.c_[fold[pairs["a"]], fold[pairs["b"]]], [0, 1]).any(axis=1)
    z = tf.standardised(dist, pairs, pairs, dist, fold)
    d = tf.set_distance(z, ty.BEST)
    # the reference of a different-map pair from folds (0, 1): genuine training pairs on different maps,
    # with their distances standardised without folds 0 and 1
    ref = tf.reference_distances(dist, np.c_[fold[pairs["a"]], fold[pairs["b"]]], 0, 1)
    z_train = (ref - ref.mean()) / ref.std()
    genuine = pairs.loc[train, "same"].to_numpy() & ~same_map[train]
    expected = ty.typicality(d[rows & ~same_map], tf.set_distance(z_train, ty.BEST)[genuine])
    assert np.allclose(scored.loc[rows & ~same_map, "by context"], expected)
    assert {s["reference"] for s in sizes} == {"pooled", "same map", "different maps"}


def test_the_pooled_score_never_reverses_the_order_of_two_pairs_from_the_same_folds():
    pairs, dist, fold, maps = _synthetic()
    scored, _ = ty.fold_typicality(dist, pairs, pairs, dist, fold, maps=maps)
    pair_folds = np.sort(np.c_[fold[pairs["a"]], fold[pairs["b"]]], axis=1)
    for fa, fb in {tuple(x) for x in pair_folds.tolist()}:
        part = scored[(pair_folds == [fa, fb]).all(axis=1)].sort_values("distance")
        assert part["pooled"].is_monotonic_increasing


def test_shares_count_genuine_and_impostor_pairs_above_each_cut():
    score = np.array([0.5, 0.92, 0.96, 0.995, 0.2, 0.99, np.nan])
    same = np.array([True, True, True, True, False, False, True])
    pa = np.array([0, 1, 2, 3, 0, 1, 2])
    pb = np.array([0, 1, 2, 3, 1, 2, 3])
    found = ty.shares(score, same=same, pa=pa, pb=pb, draws=np.ones((2, 4)))
    rows = {(r["class"], r["cut"]): r for r in found}
    assert rows[("genuine", 0.90)]["share"] == 3 / 4
    assert rows[("genuine", 0.99)]["share"] == 1 / 4
    assert rows[("impostor", 0.95)]["share"] == 1 / 2
    assert rows[("genuine", 0.90)]["pairs"] == 4  # the pair without a score is left out


def test_unrepresented_context_reports_zero_coverage():
    pairs, dist, fold, maps = _synthetic()
    same_map = maps[pairs["a"]] == maps[pairs["b"]]
    # Training has only same-map pairs, evaluation has only different-map pairs.
    train, test = pairs[same_map], pairs[~same_map]
    scored, _ = ty.fold_typicality(dist[~same_map], test, train, dist[same_map], fold, maps=maps)
    player = np.arange(len(maps)) // 3
    on = {"same": test["same"].to_numpy(), "pa": player[test["a"]], "pb": player[test["b"]],
          "draws": np.ones((2, 10))}
    score = scored["by context"].to_numpy()
    assert np.isfinite(scored["pooled"]).all()
    result = tf.measure(score, **on)
    assert result["pos"] == result["neg"] == result["players"] == 0
    assert np.isnan(result["auc"])
    assert np.isnan(tf.paired(score, scored["distance"].to_numpy(), **on)["d_auc"])
    rows = ty.shares(score, **on)
    assert len(rows) == 2 * len(ty.CUTS)
    assert all(r["pairs"] == 0 and np.isnan(r["share"]) for r in rows)


def test_report_shows_unavailable_score_and_per_score_counts(monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location("typicality_tables", RUN.with_name("tables.py"))
    tables = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tables)
    row = {"test": "transfer", "score": "distance", "pos": "2", "neg": "4", "pos_players": "2",
           "auc": "0.75", "auc_lo": "0.5", "auc_hi": "1", "d_auc": ""}
    missing = {**row, "score": "by context", "pos": "0", "neg": "0", "pos_players": "0", "auc": ""}
    monkeypatch.setattr(tables, "read", lambda name: [row, missing] if name == "auc.csv" else [])
    tables.main()
    output = capsys.readouterr().out
    assert "| by context | unavailable |" in output
    assert "| transfer | by context | 0 | 0 | 0 |" in output
