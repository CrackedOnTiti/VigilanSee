# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Weapon context: is the role a fingerprint, and do behaviour features identify better within one weapon
class? On the 250 maps of experiments/full_dataset/, same protocol, observations, pairs, folds, seeds and
bootstrap draws as experiments/tick_features/run.py --full-dataset and experiments/full_dataset/followups/
groups.py (this script imports both and repeats their setup in the same order, so the best set must come
out identical to experiments/full_dataset/tick_features/results.csv: check.csv).

Fixed before any run (committed before the run that uses them):

Weapon classes (WEAPON_CLASS), from ticks.weapon (active_weapon_name) only:
  sniper  AWP, SSG 08, SCAR-20, G3SG1
  rifle   AK-47, M4A4, M4A1-S, Galil AR, FAMAS, AUG, SG 553
  smg     MAC-10, MP9, MP7, MP5-SD, UMP-45, P90, PP-Bizon
  pistol  Glock-18, USP-S, P2000, P250, Five-SeveN, Tec-9, CZ75-Auto, Desert Eagle, R8 Revolver,
          Dual Berettas
  heavy   Nova, XM1014, Sawed-Off, MAG-7, M249, Negev
  other   every knife (knife, knife_t and the named knives, Bayonet, Karambit, Shadow Daggers...), the
          grenades (High Explosive Grenade, Flashbang, Smoke Grenade, Molotov, Incendiary Grenade, Decoy
          Grenade), C4 Explosive, and Zeus x27. Reading taken: the request lists knife, grenades and C4;
          the Zeus shares the knife slot in CS2 (ml/ticks/features.py KNIVES), so it goes here.
  Any other name on a tick stops the run (UnknownWeaponError). A tick with no weapon has no class and is left
  out of every class (it still counts in the pooled values). The event tables' weapon names
  (weapon_ak47, ak47...) are not used, so they are not mapped.
  Conditioning uses three classes: sniper, rifle, and rest (smg, pistol, heavy and other pooled).

Cells. A cell is (player, map, class of the three). It is used if the player holds that class on at least
MIN_TICKS live, alive ticks (60 s at 64 ticks/s) spread over at least MIN_ROUNDS rounds. Otherwise it falls
back to the player's pooled value for that group on that map: the pooled habits columns for habits, the
pooled count vector of experiments/tick_features/ for movement and inspect. One rule for the three groups.
fallback.csv counts the fallbacks per class over the scored player-maps.

Groups (per player-map):
  role        8 numbers, one fitted distance like habits,buy (tick_features Baseline: z-scores and pooled
              within-player variance from training players only): the share of live, alive ticks in each
              of the six classes; the share of rounds with a sniper; weapon switches per round (changes of
              ticks.weapon on live, alive ticks, rounds = rounds with a live, alive tick). Reading taken for
              "rounds a sniper is bought": the tick tables hold no purchase event, so a round counts when
              the player holds a sniper on an alive tick of its freeze time or of its first 20 s of live
              play. A sniper kept from the previous round or picked up early also counts.
  habits      recomputed from the tick tables (HABIT_RATES, HABIT_SHARES), as ml/vectors/habits.py does from
              the demo: reload, inspect, use, jump (airborne turns on), crouch (ducking turns on) and weapon
              switch per minute on alive ticks outside freeze time; walk, back, strafe-only and W+strafe
              shares of the ticks where a move key is held; knife-out share; median ammo at an AK-47 / M4A4
              reload. The 12 pooled columns are "habits (ticks)". The best set keeps the fingerprint habits
              of tick_features; habits (ticks) exists so that the conditioned and unconditioned habits come
              from the same code. habits_check.csv gives, per column, the correlation between the two.
  conditioned habits   the 10 rates and shares computed on the ticks of each class (a switch belongs to the
              class of the weapon switched from), 30 columns, plus the pooled knife-out share and clip at
              reload, all in one fitted distance.
  conditioned movement  the 27 x 27 transition counts of tick_features on the live, alive, contiguous ticks
              of each class (a transition needs both ticks in the class), one symmetrised divergence per
              class, the mean over the three classes.
  conditioned inspect   tick_features' inspect vector on the inspects made holding each class: first-inspect
              delay and interval histograms, and the rounds where the class was held on an alive tick
              without an inspect with it; one Jensen-Shannon distance per class, the mean over the classes
              where it exists.
  jump, buy and sensitivity stay as they are (buy: its own fitted distance on the buy columns, as groups.py;
  sensitivity: groups.py's |ln step ratio|, standardised the same way).

Sets (mean of the standardised groups, as tick_features): the best set (habits,buy + jump + movement +
inspect); best + role; U = habits (ticks) + buy + jump + movement + inspect, unconditioned; C = conditioned
habits + buy + jump + conditioned movement + conditioned inspect; C + role. Each also with sensitivity.
Role alone on its raw distance. Paired differences on the pairs both score: best + role vs best, C vs U,
C + role vs U, C + role vs C, U vs best; and the same with sensitivity in both sets.

Team changes (team_change.csv): the transfer test against the same subset as #215 Part 3 (cross-match pairs
with a transfer player on either side, genuine pairs inside one team only). Each transfer player's main
class before and after the move: the class of the six with the most live, alive ticks over his maps on that
side. Players split into "main class changed" and "unchanged". Drop = AUC on transfer pairs minus AUC on
the same-players pairs, restricted to the pairs of that subgroup's players (a transfer query of the player;
a same-players pair with the player on either side), interval from the same 1,000 player draws (groups.py
drop()). Groups: habits (ticks), movement, inspect, their conditioned versions, the behaviour trio
unconditioned and conditioned, role alone, U and C. Report only, no conclusion.

Usage (repo root, after experiments/tick_features/run.py --full-dataset has built its cache and
experiments/mouse_sensitivity/run.py --full-dataset):
  uv run experiments/weapon_context/run.py inventory     # weapon names and classes, stops on an unknown one
  uv run experiments/weapon_context/run.py extract [--workers 3]   # per-map cells into data/weapon_context/
  uv run experiments/weapon_context/run.py score [--resamples 1000]
Writes experiments/weapon_context/results/*.csv. No SteamID is written: players appear only as public
HLTV names (transfer_roles.csv) or in aggregates.
"""
import argparse
import contextlib
import importlib.util
import json
import pickle
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
EXP = ROOT / "experiments"
CELLS = ROOT / "data" / "weapon_context" / "cells"
sys.path.insert(0, str(ROOT / "ml" / "ticks"))
import features as f  # noqa: E402
import schema  # noqa: E402

TICKRATE = f.TICKRATE
MIN_TICKS, MIN_ROUNDS = 60 * TICKRATE, 3
SNIPER_WINDOW = 20 * TICKRATE  # first 20 s of live play
HELD_OUT = re.compile(r"singapore|major|heldout", re.IGNORECASE)

SIX = ("sniper", "rifle", "smg", "pistol", "heavy", "other")
THREE = ("sniper", "rifle", "rest")
_NAMES = {
    "sniper": ["AWP", "SSG 08", "SCAR-20", "G3SG1"],
    "rifle": ["AK-47", "M4A4", "M4A1-S", "Galil AR", "FAMAS", "AUG", "SG 553"],
    "smg": ["MAC-10", "MP9", "MP7", "MP5-SD", "UMP-45", "P90", "PP-Bizon"],
    "pistol": ["Glock-18", "USP-S", "P2000", "P250", "Five-SeveN", "Tec-9", "CZ75-Auto", "Desert Eagle",
               "R8 Revolver", "Dual Berettas"],
    "heavy": ["Nova", "XM1014", "Sawed-Off", "MAG-7", "M249", "Negev"],
    "other": ["knife", "knife_t", "Bayonet", "Karambit", "Shadow Daggers", "Butterfly Knife", "M9 Bayonet",
              "Skeleton Knife", "Talon Knife", "Stiletto Knife", "Flip Knife", "Nomad Knife",
              "Huntsman Knife", "Kukri Knife", "Ursus Knife", "Survival Knife", "Classic Knife",
              "Paracord Knife", "Falchion Knife", "Navaja Knife", "Gut Knife", "Bowie Knife",
              "High Explosive Grenade", "Flashbang", "Smoke Grenade", "Molotov", "Incendiary Grenade",
              "Decoy Grenade", "C4 Explosive", "Zeus x27"],
}
WEAPON_CLASS = {name: klass for klass, names in _NAMES.items() for name in names}
KNIVES = "Knife|Bayonet|Karambit|Daggers"  # ml/vectors/habits.py
RIFLES_30 = {"AK-47", "M4A4"}  # ml/vectors/habits.py
HABIT_RATES = ("reload", "inspect", "use", "jumps", "crouch", "switch")
HABIT_SHARES = ("walk_frac", "back_frac", "strafe_only_frac", "w_plus_strafe_frac")
PER_CLASS = [f"{r}_per_min" for r in HABIT_RATES] + list(HABIT_SHARES)  # the 10 conditioned columns
POOLED_ONLY = ["knife_out_frac", "clip_at_reload"]
HABITS_T = PER_CLASS + POOLED_ONLY  # the 12 pooled columns
ROLE = [f"share_{c}" for c in SIX] + ["sniper_rounds", "switches_per_round"]


class UnknownWeaponError(ValueError):
    pass


def classes_of(weapons: pd.Series) -> np.ndarray:
    """Class of the six per tick ("" where no weapon); UnknownWeaponError on a name not in the table."""
    names = weapons.astype(object)
    unknown = sorted(set(names.dropna()) - WEAPON_CLASS.keys())
    if unknown:
        raise UnknownWeaponError(f"weapon names with no class: {unknown}")
    return names.map(WEAPON_CLASS).fillna("").to_numpy(dtype=object)


def three(six: np.ndarray) -> np.ndarray:
    return np.where(np.isin(six, ["sniper", "rifle"]), six, np.where(six == "", "", "rest"))


# ---------- per player-map extraction ----------

def _rate(edges: np.ndarray, mask: np.ndarray) -> float:
    minutes = mask.sum() / TICKRATE / 60
    return float(edges[mask].sum() / minutes) if minutes > 0 else np.nan


def _share(flag: np.ndarray, mask: np.ndarray) -> float:
    return float(flag[mask].mean()) if mask.any() else np.nan


def habit_values(rows: dict, mask: np.ndarray) -> dict:
    """The 10 rates and shares on the ticks of `mask` (alive, outside freeze time, maybe one class)."""
    out = {f"{name}_per_min": _rate(rows["edges"][name], mask) for name in HABIT_RATES}
    moving = mask & rows["moving"]
    out |= {name: _share(rows["shares"][name], moving) for name in HABIT_SHARES}
    return out


def player_cells(rows: pd.DataFrame, starts: np.ndarray, freeze_end: pd.Series) -> dict:
    """Everything the score step needs for one player on one map. `rows`: his ticks, sorted by tick."""
    tick = rows["tick"].to_numpy()
    rnd = rows["round"].to_numpy()
    alive = rows["alive"].to_numpy(bool)
    phase = rows["phase"].astype(str).to_numpy()
    live, freeze = phase == "live", phase == "freeze"
    play, live_alive = alive & ~freeze, alive & live
    six = classes_of(rows["weapon"])
    cls3 = three(six)
    weapon = rows["weapon"].astype(object).fillna("").to_numpy(dtype=object)
    switch = np.concatenate([[False], weapon[1:] != weapon[:-1]]).astype(bool)  # any change (habits.py)
    from_cls3 = np.concatenate([[""], cls3[:-1]]).astype(object)  # class of the weapon switched from
    btn = {k: rows[f"btn_{k}"].to_numpy(bool) for k in ("forward", "back", "left", "right")}
    strafe = btn["left"] | btn["right"]
    data = {"edges": {"reload": f.rising(rows["btn_reload"].to_numpy(bool)),
                      "inspect": f.rising(rows["btn_inspect"].to_numpy(bool)),
                      "use": f.rising(rows["btn_use"].to_numpy(bool)),
                      "jumps": f.rising(rows["airborne"].to_numpy(bool)),
                      "crouch": f.rising(rows["ducking"].to_numpy(bool)),
                      "switch": switch},
            "moving": btn["forward"] | btn["back"] | strafe,
            "shares": {"walk_frac": rows["walking"].to_numpy(bool), "back_frac": btn["back"],
                       "strafe_only_frac": strafe & ~btn["forward"] & ~btn["back"],
                       "w_plus_strafe_frac": btn["forward"] & strafe}}
    pooled = habit_values(data, play)
    pooled["knife_out_frac"] = _share(pd.Series(weapon).str.contains(KNIVES).to_numpy(bool), play)
    reloads = data["edges"]["reload"] & np.isin(weapon, list(RIFLES_30))
    ammo = rows["ammo"].to_numpy(float)[reloads]
    pooled["clip_at_reload"] = float(np.nanmedian(ammo)) if np.isfinite(ammo).any() else np.nan
    per_class = {}
    for c in THREE:
        held = play & (cls3 == c)
        values = habit_values(data, held)
        minutes = held.sum() / TICKRATE / 60  # switches away from the class, per minute holding it
        values["switch_per_min"] = float((switch & play & (from_cls3 == c)).sum() / minutes) if minutes \
            else np.nan
        per_class[c] = values
    # movement and inspect per class
    contiguous = np.r_[False, np.diff(tick) == 1]
    vx, vy, yaw = rows["vx"], rows["vy"], rows["yaw"]
    inspect_ticks = f.rising(rows["btn_inspect"].to_numpy(bool) & alive)
    movement, inspect, cell_ticks, cell_rounds = {}, {}, {}, {}
    for c in THREE:
        mine = cls3 == c
        movement[c] = f.transition_counts(f.movement_states(vx, vy, yaw, live_alive & contiguous & mine))
        r = f.inspect_rhythm(tick[inspect_ticks & mine], starts)
        held_rounds = len(np.unique(rnd[alive & mine]))
        inspect[c] = np.r_[r["first"], r["interval"], max(held_rounds - int(r["rounds_with_inspect"]), 0)]
        cell_ticks[c] = int((live_alive & mine).sum())
        cell_rounds[c] = len(np.unique(rnd[live_alive & mine]))
    # role
    rounds = np.unique(rnd[live_alive])
    class_ticks = {c: int((live_alive & (six == c)).sum()) for c in SIX}
    total = sum(class_ticks.values())
    end = freeze_end.reindex(rnd).to_numpy(float)
    early = alive & (six == "sniper") & (freeze | (live & (tick <= end + SNIPER_WINDOW)))
    role = {f"share_{c}": (class_ticks[c] / total if total else np.nan) for c in SIX}
    role["sniper_rounds"] = len(np.intersect1d(np.unique(rnd[early]), rounds)) / len(rounds) if len(rounds) \
        else np.nan
    role["switches_per_round"] = float((switch & live_alive).sum() / len(rounds)) if len(rounds) else np.nan
    return {"role": role, "habits": pooled, "habits_class": per_class, "movement": movement,
            "inspect": inspect, "cell_ticks": cell_ticks, "cell_rounds": cell_rounds,
            "class_ticks": class_ticks}


COLUMNS = ["tick", "round", "phase", "steamid", "alive", "weapon", "ammo", "vx", "vy", "yaw", "btn_forward",
           "btn_back", "btn_left", "btn_right", "btn_reload", "btn_inspect", "btn_use", "airborne",
           "ducking", "walking"]


def map_cells(folder: Path) -> dict:
    """player_cells() for every player of one tick-table folder, keyed by SteamID (kept in data/ only)."""
    if HELD_OUT.search(str(folder)):
        raise SystemExit(f"held-out map refused: {folder}")
    t = schema.read(folder / "ticks.parquet")[COLUMNS].astype({"steamid": str})
    bounds = f.round_bounds(t)
    starts = bounds["start"].to_numpy()
    return {sid: player_cells(rows.sort_values("tick"), starts, bounds["freeze_end"])
            for sid, rows in t.groupby("steamid", observed=True)}


def _extract_one(folder: Path) -> str:
    out = CELLS / f"{folder.parent.name}__{folder.name}.pkl"
    if out.exists():
        return f"{folder.name}: present"
    cells = map_cells(folder)
    tmp = out.with_suffix(".part")
    tmp.write_bytes(pickle.dumps(cells))
    tmp.replace(out)
    return f"{folder.name}: {len(cells)} players"


def usable_folders(ticks: Path) -> list[Path]:
    """The tick folders of the manifest's usable maps (status ok), held-out names refused."""
    manifest = pd.read_csv(EXP / "full_dataset" / "manifest.csv")
    ok = manifest[manifest["status"].astype(str).str.startswith("ok")]
    folders = [ticks / m / s for m, s in zip(ok["match"], ok["map_game"], strict=True)]
    refused = [str(d) for d in folders if HELD_OUT.search(str(d))]
    if refused:
        raise SystemExit(f"held-out maps refused: {refused}")
    return [d for d in folders if (d / "ticks.parquet").exists()]


# ---------- fallback and conditioned frames ----------

def cell_ok(record: dict, c: str) -> bool:
    return record["cell_ticks"][c] >= MIN_TICKS and record["cell_rounds"][c] >= MIN_ROUNDS


def conditioned(records: list[dict], pooled_move: list, pooled_inspect: list) -> tuple:
    """Per observation: conditioned habits frame (30 + 2 columns), movement and inspect vectors per class,
    each thin cell replaced by its pooled value; and the fallback flags (observations x THREE)."""
    rows, move, insp, fell = [], [], [], []
    for rec, pm, pi in zip(records, pooled_move, pooled_inspect, strict=True):
        ok = {c: cell_ok(rec, c) for c in THREE}
        row = {}
        for c in THREE:
            source = rec["habits_class"][c] if ok[c] else rec["habits"]
            row |= {f"{c}.{k}": source[k] for k in PER_CLASS}
        row |= {k: rec["habits"][k] for k in POOLED_ONLY}
        rows.append(row)
        move.append({c: rec["movement"][c] if ok[c] else pm for c in THREE})
        insp.append({c: rec["inspect"][c] if ok[c] else pi for c in THREE})
        fell.append([not ok[c] for c in THREE])
    return pd.DataFrame(rows), move, insp, np.array(fell, bool)


def movement_distance(a: np.ndarray, b: np.ndarray) -> float:
    """tick_features tick_distance('movement'): symmetrised divergence, NaN if a side is empty."""
    if a.sum() == 0 or b.sum() == 0:
        return np.nan
    return (f.transition_divergence(a, b) + f.transition_divergence(b, a)) / 2


def js(p: np.ndarray, q: np.ndarray) -> float:
    """tick_features js(): Jensen-Shannon distance, base 2, NaN if a side is empty."""
    p, q = np.asarray(p, float).ravel(), np.asarray(q, float).ravel()
    if p.sum() == 0 or q.sum() == 0:
        return np.nan
    p, q = p / p.sum(), q / q.sum()
    m = (p + q) / 2

    def kl(x: np.ndarray) -> float:
        keep = x > 0
        return float((x[keep] * np.log2(x[keep] / m[keep])).sum())
    return float(np.sqrt(max(kl(p) + kl(q), 0.0) / 2))


def class_distances(pairs: pd.DataFrame, move: list, insp: list) -> tuple[np.ndarray, np.ndarray]:
    """Conditioned movement and inspect distances: the mean over the classes where the distance exists."""
    a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
    dm, di = np.full(len(a), np.nan), np.full(len(a), np.nan)
    for k, (i, j) in enumerate(zip(a, b, strict=True)):
        m = [movement_distance(move[i][c], move[j][c]) for c in THREE]
        s = [js(insp[i][c], insp[j][c]) for c in THREE]
        dm[k] = np.nanmean(m) if np.isfinite(m).any() else np.nan
        di[k] = np.nanmean(s) if np.isfinite(s).any() else np.nan
    return dm, di


# ---------- scoring ----------

def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@contextlib.contextmanager
def tick_groups(tf, groups: tuple):
    """tf.group_distances and tf.standardised read TICK_GROUPS at call time: compute only these."""
    old = tf.TICK_GROUPS
    tf.TICK_GROUPS = groups
    try:
        yield
    finally:
        tf.TICK_GROUPS = old


def main_classes(obs: pd.DataFrame, records: list[dict], side: np.ndarray, transfers: dict) -> pd.DataFrame:
    """Per transfer player (his public HLTV name, the key of transfers.json): main class (most live,
    alive ticks of the six) before and after the move."""
    rows = []
    lower = obs["name"].str.lower().to_numpy()
    for name in sorted(transfers, key=str.lower):
        row = {"player": name}
        mine = lower == name.lower()
        for s, label in ((0, "before"), (1, "after")):
            idx = np.flatnonzero(mine & (side == s))
            ticks = Counter()
            for i in idx:
                ticks.update(records[i]["class_ticks"])
            total = sum(ticks.values())
            main = max(SIX, key=lambda c: ticks[c]) if total else ""
            row |= {f"maps_{label}": len(idx), f"main_{label}": main,
                    f"sniper_share_{label}": ticks["sniper"] / total if total else np.nan}
        row["changed"] = row["main_before"] != row["main_after"]
        rows.append(row)
    return pd.DataFrame(rows)


SETS = {
    "best set": ["habits,buy", "jump", "movement", "inspect"],
    "best set + role": ["habits,buy", "jump", "movement", "inspect", "role"],
    "U (unconditioned)": ["habits_t", "buy", "jump", "movement", "inspect"],
    "C (conditioned)": ["habits_c", "buy", "jump", "movement_c", "inspect_c"],
    "C + role": ["habits_c", "buy", "jump", "movement_c", "inspect_c", "role"],
}
PAIRED = [("best set + role", "best set"), ("C (conditioned)", "U (unconditioned)"),
          ("C + role", "U (unconditioned)"), ("C + role", "C (conditioned)"),
          ("U (unconditioned)", "best set")]
SINGLE = ["role", "habits_t", "habits_c", "movement", "movement_c", "inspect", "inspect_c", "buy", "jump"]
CHANGE = {"habits (ticks)": ["habits_t"], "movement": ["movement"], "inspect": ["inspect"],
          "conditioned habits": ["habits_c"], "conditioned movement": ["movement_c"],
          "conditioned inspect": ["inspect_c"],
          "behaviour, unconditioned": ["habits_t", "movement", "inspect"],
          "behaviour, conditioned": ["habits_c", "movement_c", "inspect_c"], "role": ["role"],
          "U (unconditioned)": SETS["U (unconditioned)"], "C (conditioned)": SETS["C (conditioned)"]}
SENS = "sensitivity"


def with_sens(members: list[str]) -> list[str]:
    return [*members, SENS]


FITTED = ("buy", "habits_t", "habits_c", "role")  # fitted distances on their own columns


def raw_distances(tf, tests: dict, obs, tick, fitted: dict, fold, log_step, move_c, insp_c) -> dict:
    """Raw distance of every group for the pairs of each test (fitted ones with their held-out columns)."""
    raw = {}
    for name, pairs in tests.items():
        with tick_groups(tf, ("inspect", "jump", "movement")):
            base = tf.group_distances(pairs, obs, tick, fitted["habits,buy"], fold)
        with tick_groups(tf, ()):
            own = {g: tf.group_distances(pairs, obs, tick, fitted[g], fold) for g in FITTED}
        dm, di = class_distances(pairs, move_c, insp_c)
        a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
        raw[name] = {"base": base, "own": own, "movement_c": dm, "inspect_c": di,
                     SENS: np.abs(log_step[a] - log_step[b])}
        print(f"  distances: {name}, {len(pairs)} pairs", flush=True)
    return raw


def score(resamples: int) -> None:
    tf = _load("tick_features_run", EXP / "tick_features" / "run.py")
    groups = _load("followups_groups", EXP / "full_dataset" / "followups" / "groups.py")
    groups.tf = tf  # one module, so use_full_dataset's TRANSFERS reach move_sides
    tf.use_full_dataset(EXP / "full_dataset")
    obs, features, tick = tf.load_observations()
    if obs["match"].str.contains(HELD_OUT).any():
        raise SystemExit("held-out map in the observations")
    ids, player = np.unique(obs["player"], return_inverse=True)
    fold = (np.random.default_rng([tf.SEED, 1]).permutation(len(ids)) % tf.FOLDS)[player]
    rng = np.random.default_rng(tf.SEED)
    draws = rng.multinomial(len(ids), np.full(len(ids), 1 / len(ids)), resamples).astype(float)
    tests = {"all": tf.sample_pairs(obs, rng, cross_match=False),
             "cross-match": tf.sample_pairs(obs, rng, cross_match=True),
             "transfer": tf.transfer_pairs(obs)}
    print(f"{len(obs)} observations, {len(ids)} players, {obs['demo'].nunique()} maps", flush=True)

    records = []
    for demo, sid in zip(obs["demo"], obs["player"].astype(str), strict=True):
        cells = pickle.loads((CELLS / f"{demo}.pkl").read_bytes())  # our own cache, written by extract
        records.append(cells[sid])
    habits_t = pd.DataFrame([r["habits"] for r in records])[HABITS_T]
    role = pd.DataFrame([r["role"] for r in records])[ROLE]
    habits_c, move_c, insp_c, fell = conditioned(records, [t["movement"] for t in tick],
                                                 [t["inspect"] for t in tick])
    write_checks(obs, features, habits_t, records, tick, fell)

    fitted = {"habits,buy": tf.Baseline(features, player),
              "buy": tf.Baseline(features[[c for c in features.columns if c.startswith("buy.")]], player),
              "habits_t": tf.Baseline(habits_t, player), "habits_c": tf.Baseline(habits_c, player),
              "role": tf.Baseline(role, player)}
    raw = raw_distances(tf, tests, obs, tick, fitted, fold, groups.sensitivity_log_steps(obs), move_c, insp_c)

    rows, paired_rows, checks, dist_of, on_of = [], [], [], {}, {}
    published = pd.read_csv(EXP / "full_dataset" / "tick_features" / "results.csv").set_index(
        ["test", "features"])
    for name, pairs in tests.items():
        ref = "all" if name == "transfer" else name
        r, rr = raw[name], raw[ref]
        with tick_groups(tf, ("inspect", "jump", "movement")):
            z = tf.standardised(r["base"], pairs, tests[ref], rr["base"], fold)
        with tick_groups(tf, ()):
            for g in FITTED:
                z[g] = tf.standardised(r["own"][g], pairs, tests[ref], rr["own"][g], fold)["habits,buy"]
        for g in ("movement_c", "inspect_c", SENS):
            z[g] = groups.standardise_column(r[g], pairs, tests[ref], rr[g], fold)
        single = {g: r["base"][g].to_numpy() for g in ("jump", "movement", "inspect")}
        single |= {"movement_c": r["movement_c"], "inspect_c": r["inspect_c"]}
        single |= {g: r["own"][g]["habits,buy"].to_numpy() for g in FITTED}
        a, b, same = (pairs[c].to_numpy() for c in ("a", "b", "same"))
        on = {"same": same, "pa": player[a], "pb": player[b], "draws": draws}
        dist = {g: single[g] for g in SINGLE}
        for label, members in SETS.items():
            dist[label] = tf.set_distance(z, members)
            dist[f"{label} + sensitivity"] = tf.set_distance(z, with_sens(members))
        for label in [*SINGLE, *SETS, *(f"{s} + sensitivity" for s in SETS)]:
            rows.append({"test": name, "features": label, **tf.measure(dist[label], **on)})
        for new, old in PAIRED:
            for suffix in ("", " + sensitivity"):
                paired_rows.append({"test": name, "set": new + suffix, "against": old + suffix,
                                    **tf.paired(dist[new + suffix], dist[old + suffix], **on)})
        checks.append({"test": name, "auc_here": tf.measure(dist["best set"], **on)["auc"],
                       "auc_tick_features": published.loc[(name, "habits,buy + jump + movement + inspect"),
                                                          "auc"]})
        change = {label: (single[m[0]] if len(m) == 1 else tf.set_distance(z, m)) for label, m in
                  CHANGE.items()}
        dist_of[name], on_of[name] = change, on
        print(f"  scored: {name}", flush=True)
    team_change(obs, records, tests, dist_of, on_of, groups)
    write(rows, paired_rows, checks)


def team_change(obs: pd.DataFrame, records: list[dict], tests: dict, dist_of: dict, on_of: dict,
                groups) -> None:
    side = groups.move_sides(obs)
    roles = main_classes(obs, records, side, groups.tf.TRANSFERS)
    OUT.mkdir(parents=True, exist_ok=True)
    roles.round(4).to_csv(OUT / "transfer_roles.csv", index=False)
    name = obs["name"].str.lower().to_numpy()
    cross = tests["cross-match"]
    a, b, same = (cross[c].to_numpy() for c in ("a", "b", "same"))
    moved = side >= 0
    keep = (moved[a] | moved[b]) & ~(same & (side[a] != side[b]))  # groups.py's same-players subset
    ta = tests["transfer"]["a"].to_numpy()
    rows = []
    subsets = {"all transfer players": roles["player"],
               "main class changed": roles.loc[roles["changed"], "player"],
               "main class unchanged": roles.loc[~roles["changed"], "player"]}
    for subset, names in subsets.items():
        mine = np.isin(name, [n.lower() for n in names])
        on_t = {k: (v[mine[ta]] if k != "draws" else v) for k, v in on_of["transfer"].items()}
        sel = keep & (mine[a] | mine[b])
        on_c = {k: (v[sel] if k != "draws" else v) for k, v in on_of["cross-match"].items()}
        for label in CHANGE:
            d_t, d_c = dist_of["transfer"][label][mine[ta]], dist_of["cross-match"][label][sel]
            rows.append({"players": subset, "n_players": len(names), "features": label,
                         "pos_transfer": int(on_t["same"].sum()), "pos_same_players": int(on_c["same"].sum()),
                         **groups.drop(d_t, on_t, d_c, on_c)})
    pd.DataFrame(rows).round(4).to_csv(OUT / "team_change.csv", index=False)
    print(pd.DataFrame(rows).round(4).to_string(index=False))


def write_checks(obs, features, habits_t, records, tick, fell) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for c in HABITS_T:
        fp = features.get(f"habits.{c}")
        if fp is None:
            continue
        both = pd.concat([fp, habits_t[c]], axis=1).dropna()
        rows.append({"column": c, "pearson": both.iloc[:, 0].corr(both.iloc[:, 1]),
                     "spearman": both.iloc[:, 0].corr(both.iloc[:, 1], method="spearman"), "n": len(both)})
    pd.DataFrame(rows).round(4).to_csv(OUT / "habits_check.csv", index=False)
    fb = pd.DataFrame({"class": THREE, "cells": len(fell), "fallback": fell.sum(axis=0)})
    fb["share"] = fb["fallback"] / fb["cells"]
    fb.round(4).to_csv(OUT / "fallback.csv", index=False)
    kept = [sum(r["movement"][c].sum() for c in THREE) / t["movement"].sum()
            for r, t in zip(records, tick, strict=True) if t["movement"].sum() > 0]
    pd.DataFrame([{"what": "movement transitions kept inside one class, share of the pooled ones",
                   "median": np.median(kept), "q25": np.quantile(kept, 0.25), "q75": np.quantile(kept, 0.75),
                   "player_maps": len(kept)}]).round(4).to_csv(OUT / "movement_kept.csv", index=False)
    print(fb.to_string(index=False), flush=True)


def write(rows: list, paired_rows: list, checks: list) -> None:
    for file, table in (("results", rows), ("paired", paired_rows), ("check", checks)):
        pd.DataFrame(table).round(4).to_csv(OUT / f"{file}.csv", index=False)
    print(pd.DataFrame(rows)[["test", "features", "auc", "auc_lo", "auc_hi", "pos", "neg"]].round(4)
          .to_string(index=False))
    print(pd.DataFrame(paired_rows).round(4).to_string(index=False))
    print(pd.DataFrame(checks).round(4).to_string(index=False))


# ---------- inventory and extraction ----------

def inventory(ticks: Path) -> None:
    """Every weapon name on a live, alive tick of the usable maps, its class and tick count. Stops on an
    unknown name before anything else runs."""
    import pyarrow.parquet as pq  # noqa: PLC0415
    seen = Counter()
    for folder in usable_folders(ticks):
        t = pq.read_table(folder / "ticks.parquet", columns=["weapon", "alive", "phase"]).to_pandas()
        live = t[t["alive"] & (t["phase"].astype(str) == "live")]
        seen.update(live["weapon"].astype(object).dropna().value_counts().to_dict())
    classes_of(pd.Series(list(seen)))  # raises UnknownWeaponError
    table = pd.DataFrame([{"weapon": w, "class": WEAPON_CLASS[w], "live_ticks": n} for w, n in seen.items()])
    OUT.mkdir(parents=True, exist_ok=True)
    table.sort_values(["class", "live_ticks"], ascending=[True, False]).to_csv(OUT / "weapon_classes.csv",
                                                                               index=False)
    unseen = sorted(WEAPON_CLASS.keys() - seen.keys())
    (OUT / "weapon_classes_unseen.json").write_text(json.dumps(unseen, indent=1) + "\n")
    print(table.groupby("class")["live_ticks"].sum().to_string())


def extract(ticks: Path, workers: int) -> None:
    CELLS.mkdir(parents=True, exist_ok=True)
    folders = usable_folders(ticks)
    with ProcessPoolExecutor(workers) as pool:
        for k, message in enumerate(pool.map(_extract_one, folders), 1):
            print(f"  {k}/{len(folders)} {message}", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Weapon context on the full dataset.")
    cli.add_argument("step", choices=["inventory", "extract", "score"])
    cli.add_argument("--workers", type=int, default=3)
    cli.add_argument("--resamples", type=int, default=1000)
    cli.add_argument("--ticks", type=Path, default=ROOT / "data" / "full_dataset" / "ticks")
    args = cli.parse_args()
    if args.step == "inventory":
        inventory(args.ticks)
    elif args.step == "extract":
        extract(args.ticks, args.workers)
    else:
        score(args.resamples)
