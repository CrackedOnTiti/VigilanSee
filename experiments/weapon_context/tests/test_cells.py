"""experiments/weapon_context/cells.py on synthetic data only."""
import importlib.util
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("weapon_cells", HERE / "cells.py")
cells = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cells)


def test_bursts_split_on_the_gap_and_on_a_class_change():
    ticks = np.array([0, 10, 20, 100, 110, 200, 205])
    classes = np.array(["rifle", "rifle", "rifle", "rifle", "rifle", "rifle", "pistol"], dtype=object)
    out = cells.burst_lengths(ticks, classes)
    assert out["rifle"][2] == 1 and out["rifle"][1] == 1 and out["rifle"][0] == 1  # 3, 2, 1 shots
    assert out["pistol"][0] == 1 and out["sniper"].sum() == 0
    long = cells.burst_lengths(np.arange(0, 20 * 10, 10), np.array(["smg"] * 20, dtype=object))
    assert long["smg"][-1] == 1  # 20 shots count in the 11+ bin


def test_the_grid_is_fixed_in_absolute_units():
    c = cells.grid_counts(np.array([0.0, 255.0, 256.0, -1.0]), np.array([0.0, 0.0, 0.0, 0.0]))
    assert c == Counter({(0, 0): 2, (1, 0): 1, (-1, 0): 1})


def test_blend_is_shrink_counts_with_the_cell_rescaled_to_its_rounds():
    cell, parent = np.array([30.0, 10.0]), np.array([0.5, 0.5])
    blended = cells.blend(cell, 4, parent)
    w = 4 / (4 + cells.K)
    np.testing.assert_allclose(blended, w * cell / cell.sum() + (1 - w) * parent)
    sparse = cells.sparse_blend(Counter({"a": 30, "b": 10}), 4, {"a": 0.5, "b": 0.5})
    assert sparse["a"] == pytest.approx(blended[0]) and sparse["b"] == pytest.approx(blended[1])
    np.testing.assert_array_equal(cells.blend(np.zeros(2), 4, parent), parent)


def level(rounds, ticks, occupancy=None, fights=None, paths=0):
    return {"rounds": rounds, "ticks": ticks, "occupancy": Counter(occupancy or {}),
            "fights": Counter(fights or {}), "n_paths": paths, "routes": None}


def levels_with(rifle_t: dict) -> dict:
    out = {"T": level(12, 20000, {(0, 0): 10, (1, 1): 10}), "CT": level(12, 20000, {(5, 5): 20})}
    for s in ("T", "CT"):
        for c in cells.FIVE:
            out[(s, c)] = level(0, 0)
    out[("T", "rifle")] = rifle_t
    return out


def test_a_thin_cell_stands_on_its_side_and_a_used_one_is_blended():
    thin = levels_with(level(2, 5000, {(0, 0): 50}))
    prof, used = cells.layer2_profile(thin, "occupancy")
    assert used[("T", "rifle")] == "map x side" and prof[("T", "rifle")] == prof["T"]
    full = levels_with(level(6, 5000, {(0, 0): 50}))
    prof, used = cells.layer2_profile(full, "occupancy")
    w = 6 / (6 + cells.K)
    assert used[("T", "rifle")] == "cell"
    assert prof[("T", "rifle")][(0, 0)] == pytest.approx(w + (1 - w) * prof["T"][(0, 0)])
    assert prof["map"] == {(0, 0): 0.25, (1, 1): 0.25, (5, 5): 0.5}
    thin_side = levels_with(level(6, 5000, {(0, 0): 50}))
    thin_side["T"]["rounds"] = 2
    prof, used = cells.layer2_profile(thin_side, "occupancy")
    assert prof["T"] == prof["map"] and used[("T", "pistol")] == "map"


def test_route_pair_is_the_median_nearest_template_distance_both_ways():
    rng = np.random.default_rng(1)
    def paths(n):  # stored paths are resampled once, as player_record does
        return np.stack([cells.f.resample_path(np.cumsum(rng.normal(size=(40, 2)) * 50, axis=0), 32)
                         for _ in range(n)])
    pa, pb = paths(5), paths(4)
    ta, tb = pa[:2], pb[:3]
    ab = np.median([cells.f.nearest_template_distance(p, tb)[0] for p in pa])
    ba = np.median([cells.f.nearest_template_distance(p, ta)[0] for p in pb])
    assert cells.route_pair((pa, ta), (pb, tb)) == pytest.approx((ab + ba) / 2)


def blocks(**values):
    return {b: values.get(b) for b in cells.BLOCKS}


def record(held: dict) -> dict:
    layer1 = {c: {"rounds": held.get(c, 0), "ticks": 3000 * held.get(c, 0),
                  **blocks(dist_dealt=np.array([1.0, 3.0]) + (c == "sniper"),
                           shot_speed=np.array([2.0, 2.0]))}
              for c in cells.FIVE}
    return {"layer1": layer1, "levels": levels_with(level(0, 0)), "class_ticks": {}}


def test_layer1_compares_only_shared_classes_and_falls_back_to_pooled():
    rifle_only, sniper_only = record({"rifle": 5}), record({"sniper": 5})
    both = record({"rifle": 5, "sniper": 5})
    p = [cells.layer1_profile(r["layer1"])[0] for r in (rifle_only, sniper_only, both)]
    pairs = pd.DataFrame({"a": [0, 0], "b": [1, 2]})
    out = cells.pair_layers(pairs, [rifle_only, sniper_only, both], p, [None] * 3, np.array([False, False]))
    assert not out["l1_shared"][0] and out["l1_shared"][1]  # rifle vs sniper: nothing shared
    assert out["layer1"][0] == pytest.approx(cells.pooled_distance(p[0], p[1]))
    assert out["layer1"][1] == pytest.approx(out["layer1 rifle"][1]) and np.isnan(out["layer1 sniper"][1])
    assert np.isnan(out["occupancy"]).all()  # not the same map: no Layer 2


def test_sniper_players_ignore_other_and_need_thirty_percent():
    obs = pd.DataFrame({"player": ["a", "a", "b"]})
    recs = [{"class_ticks": {"sniper": 20, "rifle": 80}}, {"class_ticks": {"sniper": 20, "rifle": 0}},
            {"class_ticks": {"sniper": 29, "rifle": 71}}]
    assert cells.sniper_players(obs, recs) == {"a"}


def test_held_out_folders_are_refused(tmp_path):
    with pytest.raises(SystemExit, match="held-out"):
        cells.map_records(tmp_path / "heldout_singapore" / "a-match" / "m1")


def test_shots_exactly_32_ticks_apart_start_a_new_burst():
    """Keyne's point on #216: the cut-off is strict, as "under 0.5 s" says."""
    rifle = np.array(["rifle"] * 3, dtype=object)
    apart = cells.burst_lengths(np.array([0, 32, 64]), rifle)
    assert apart["rifle"][0] == 3  # three bursts of one shot
    close = cells.burst_lengths(np.array([0, 31, 62]), rifle)
    assert close["rifle"][2] == 1  # one burst of three shots


def test_only_shots_on_live_alive_ticks_count():
    """Keyne's point on #216: post-round shots (and shots with no live, alive tick row) are dropped."""
    shots = pd.DataFrame({"tick": [10, 20, 30, 40]})
    rows = pd.DataFrame({"live_alive": [True, False, None, True]})
    assert cells.live_shots(shots, rows)["tick"].tolist() == [10, 40]
