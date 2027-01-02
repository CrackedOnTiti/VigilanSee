"""experiments/weapon_context/run.py on synthetic ticks only."""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("weapon_context_run", HERE / "run.py")
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)


def test_every_name_has_one_class_and_an_unknown_one_stops():
    assert sum(len(v) for v in run._NAMES.values()) == len(run.WEAPON_CLASS)
    assert set(run.WEAPON_CLASS.values()) == set(run.SIX)
    assert list(run.classes_of(pd.Series(["AWP", None, "Zeus x27", "MP9"]))) == ["sniper", "", "other", "smg"]
    with pytest.raises(run.UnknownWeaponError, match="Laser Gun"):
        run.classes_of(pd.Series(["AK-47", "Laser Gun"]))


def test_three_classes_pool_the_rest():
    six = np.array(["sniper", "rifle", "smg", "pistol", "heavy", "other", ""], dtype=object)
    assert list(run.three(six)) == ["sniper", "rifle", "rest", "rest", "rest", "rest", ""]


def synthetic_player(rounds: int = 4, per_round: int = 2200) -> tuple[pd.DataFrame, np.ndarray, pd.Series]:
    """One player: each round 200 freeze ticks, then live ticks, half with an AWP, half with an AK-47,
    one reload on each weapon, one inspect while holding the AK-47."""
    rows = []
    tick = 0
    for r in range(rounds):
        for k in range(per_round):
            phase = "freeze" if k < 200 else "live"
            weapon = "AWP" if k < 200 + (per_round - 200) // 2 else "AK-47"
            rows.append({"tick": tick, "round": r, "phase": phase, "steamid": "1", "alive": True,
                         "weapon": weapon, "ammo": 10, "vx": 200.0 * (k % 7 == 0), "vy": 0.0,
                         "yaw": float(k % 5), "btn_forward": k % 3 == 0, "btn_back": False,
                         "btn_left": k % 4 == 0, "btn_right": False,
                         "btn_reload": k in (500, 1500), "btn_inspect": k == 1600, "btn_use": False,
                         "airborne": False, "ducking": False, "walking": k % 2 == 0})
            tick += 1
    t = pd.DataFrame(rows)
    bounds = run.f.round_bounds(t)
    return t, bounds["start"].to_numpy(), bounds["freeze_end"]


def test_player_cells_split_time_switches_and_inspects_by_class():
    t, starts, freeze_end = synthetic_player()
    cells = run.player_cells(t, starts, freeze_end)
    role = cells["role"]
    assert sum(role[f"share_{c}"] for c in run.SIX) == pytest.approx(1.0)
    assert role["share_sniper"] == pytest.approx(0.5) and role["share_rifle"] == pytest.approx(0.5)
    assert role["sniper_rounds"] == 1.0  # the AWP is held in every freeze time
    # per round one AWP -> AK-47 switch in live play; AK-47 -> AWP happens in freeze time, not counted
    assert role["switches_per_round"] == pytest.approx(1.0)
    assert cells["cell_ticks"]["sniper"] == cells["cell_ticks"]["rifle"] == 4 * 1000
    assert cells["cell_ticks"]["rest"] == 0 and cells["cell_rounds"]["rifle"] == 4
    assert cells["inspect"]["rifle"][:-1].sum() == 4 and cells["inspect"]["sniper"][:-1].sum() == 0
    assert cells["inspect"]["sniper"][-1] == 4  # four rounds holding the AWP without an inspect with it
    minutes_rifle = 4 * 1000 / 64 / 60
    assert cells["habits_class"]["rifle"]["reload_per_min"] == pytest.approx(4 / minutes_rifle)
    assert cells["habits_class"]["sniper"]["switch_per_min"] == pytest.approx(4 / (4 * 1000 / 64 / 60))
    assert cells["habits_class"]["rifle"]["switch_per_min"] == pytest.approx(0.0)  # AK -> AWP in freeze
    assert cells["habits"]["clip_at_reload"] == 10.0
    pooled = run.f.transition_counts(run.f.movement_states(
        t["vx"], t["vy"], t["yaw"], t["alive"] & (t["phase"] == "live")
        & np.r_[False, np.diff(t["tick"]) == 1]))
    kept = sum(cells["movement"][c] for c in run.THREE)
    # two transitions lost per class change: the first tick of a run has no state (its turn needs the tick
    # before it in the same class)
    assert (kept <= pooled).all() and pooled.sum() - kept.sum() == 2 * 4


def test_a_thin_cell_falls_back_to_the_pooled_values():
    t, starts, freeze_end = synthetic_player(rounds=2)  # 2 rounds < MIN_ROUNDS: every cell is thin
    rec = run.player_cells(t, starts, freeze_end)
    pooled_move, pooled_inspect = np.ones((27, 27)), np.arange(21)
    frame, move, insp, fell = run.conditioned([rec], [pooled_move], [pooled_inspect])
    assert fell.tolist() == [[True, True, True]]
    assert frame.loc[0, "rifle.reload_per_min"] == rec["habits"]["reload_per_min"]
    assert move[0]["sniper"] is pooled_move and insp[0]["rest"] is pooled_inspect
    t, starts, freeze_end = synthetic_player(rounds=4)
    rec = run.player_cells(t, starts, freeze_end)
    frame, move, _, fell = run.conditioned([rec], [pooled_move], [pooled_inspect])
    assert fell.tolist() == [[False, False, True]]
    assert frame.loc[0, "rifle.reload_per_min"] == rec["habits_class"]["rifle"]["reload_per_min"]
    assert move[0]["rest"] is pooled_move


def test_class_distances_average_the_classes_that_exist():
    a = {c: np.eye(27) for c in run.THREE}
    b = {"sniper": np.eye(27), "rifle": np.ones((27, 27)), "rest": np.zeros((27, 27))}
    ia = {c: np.r_[np.ones(20), 0] for c in run.THREE}
    ib = {"sniper": np.r_[np.ones(20), 0], "rifle": np.r_[np.ones(20), 0], "rest": np.zeros(21)}
    dm, di = run.class_distances(pd.DataFrame({"a": [0], "b": [1]}), [a, b], [ia, ib])
    expected = (run.movement_distance(np.eye(27), np.eye(27))
                + run.movement_distance(np.eye(27), np.ones((27, 27)))) / 2
    assert dm[0] == pytest.approx(expected) and di[0] == pytest.approx(0.0)


def test_held_out_folders_are_refused(tmp_path):
    with pytest.raises(SystemExit, match="held-out"):
        run.map_cells(tmp_path / "heldout_singapore" / "a-match" / "m1")
