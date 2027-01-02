# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Weapon cells: a profile in two layers, per weapon class across maps and per cell map x side x class.

Thierry's idea on PR #216: paths, peeks and aggression depend on the weapon held, the map and the side
together. Same 250 maps, observations, pairs, folds, seed 0 and 1,000 player draws as experiments/
tick_features/run.py --full-dataset and experiments/weapon_context/run.py (imported, same setup order:
the best set must come out as published, check.csv). Positions, angles, weapons, buttons and events of the
tick tables only: no line of sight, no map geometry, no spray or recoil.

Fixed before any run (committed before the run that uses them):

Classes. The table of run.py (#216). The cells and Layer 1 use the five weapon classes: sniper, rifle, smg,
pistol, heavy (shotguns and machine guns; "pump" in the request). "other" (knives, grenades, C4, Zeus)
makes no cell and no Layer 1 class and is never a main class; its ticks count only in the side and map
levels of Layer 2. The class of a tick is the class of ticks.weapon; the class of an event is the class the
player holds on his tick row of the event tick. The class of a round's opening path is the round's primary
class: the weapon class (not other) the player holds on most live, alive ticks of that round; a round with
none has no class for its path.
Side: ticks.side (T / CT) of the tick; a round's side is the side on the player's first live tick of it.

Reading taken for "profile". The protocol is pairwise (pair rules of tick_features): one observation (a
player on a map) against another. So a game's profile is the other observation of the pair, and every level
of the fallback chain is built inside one observation. "pooled" in the chain is then the observation's
whole map, the same level as "map": the chain is cell (map x side x class) -> map x side -> map. Layer 1's
"across maps" is the class level of one map, its fallback the observation's five classes pooled.

Minimum and shrinkage. A level is used when it holds at least MIN_ROUNDS = 3 rounds and MIN_TICKS = 1,920
live, alive ticks (30 s) of its own data (for a cell: holding that class on that side). Below it, the
level is skipped and its parent stands in. A used level is blended into its parent with w = n / (n + k),
n = its rounds, K = 2 (ml/ticks/features.shrink_counts with the cell rescaled to n, as ml/counts.blend
does; the repo's k = 2 counts maps for a per-map profile, here the unit is rounds). Probabilities:
p = w p_level + (1 - w) p_parent, from the top: p_map, then p_side, then p_cell. fallback.csv counts, per
class, how many observation cells used each level (the most specific level that passed).

Layer 1, per weapon class (five blocks of counts, and a sixth for the sniper class):
  dist_dealt   distance (x, y, z) between the player and his victim at each damage he deals (hurt events
               with him as actor), histogram DIST_EDGES
  dist_taken   the same at each damage he takes from a player (world damage left out)
  shots        every shot block counts only the shots on a live, alive tick of his (as the presence counts):
               shots after the round end no longer count (fix after Keyne's check on #216)
  shot_speed   his horizontal speed at each shot, histogram SPEED_EDGES (20 = still, 150 = walk)
  shot_crouch  shots ducking and not ducking
  bursts       shots per engagement: shots of one class less than BURST_GAP = 32 ticks (0.5 s) apart form one
               burst (the shot events have no target, so the gap rule alone is used); length 1..10, 11+.
               The cut-off is strict: shots exactly 32 ticks apart start a new burst
  first_damage time from the round's first live tick to his first damage dealt or taken from a player in
               that round, histogram FIRST_EDGES (seconds); the class held at that damage
  still        sniper only: live, alive ticks holding it while still (< 20 u/s) and while moving
Distance: per class and block the Jensen-Shannon distance of the blended probabilities, the mean over the
blocks both sides have; then the mean over the classes both observations hold in at least one round.

Layer 2, per cell map x side x class (same map only), on a fixed grid of GRID = 256 game units over x, y
(absolute coordinates; z is not used, so stacked floors share a bin):
  occupancy    live, alive ticks per bin while holding the class (side and map levels: every class)
  fights       his own position at each damage he deals or takes from a player, per bin
  routes       his opening paths (features.opening_paths: freeze end to first contact, death or 20 s), as
               tick_features routes, kept per side and primary class: templates (ROUTE_THRESHOLD 250,
               32 points) and the median nearest-template distance both ways. A cell's route distance is
               used when both cells hold at least MIN_PATHS = 3 paths and is blended with the side's route
               distance with w = n / (n + K), n = the smaller path count; otherwise the side's distance.
Distances: Jensen-Shannon of the blended occupancy and fights distributions per shared cell; routes as
above; each component the mean over shared cells. Layer 2 = mean of its three standardised components.

Scoring only on what both share. Layer 1 compares the classes both observations hold (at least one round,
even if the class then falls back); Layer 2 the cells (side, class) both hold. A pair with no shared class
is scored on the pooled level only (Layer 1: the pooled blocks; Layer 2: the map-level occupancy and
fights and the side-level routes): "fallback only". no_shared.csv counts these pairs per test.

Sniper players. A player is a sniper player when at least SNIPER_SHARE = 30 % of his live, alive ticks
with a weapon class (other left out) are with a sniper, over all his maps.

Runs and sets, on the three tests (all, cross-match, transfer), paired on the same pairs:
  full pairs   Layer 1 alone; best set; best + L1; each with sensitivity.
  same map     pairs whose two maps have the same map name: Layer 2 and its three components alone; Layer 1
               alone; best; best + L2; best + L1 + L2; each with sensitivity.
  per class    rifle on every pair; sniper on pairs whose two players are sniper players; smg, pistol and
               heavy. For class c: the pairs where both observations pass the minimum at class c (Layer 1)
               or at a cell of class c on a side they share (Layer 2, same map), with Layer 1 or Layer 2
               computed on class c only. A class is reported only where it has at least MIN_GENUINE = 20
               genuine pairs; class_counts.csv gives the counts for every class.
  team changes the transfer pairs against the same-players cross-match pairs of #215 Part 3 (groups.py
               rule), for Layer 1 (full pairs) and Layer 2 (same map), with best and best + layer. Drop =
               transfer AUC minus same-players AUC, interval from the same draws (groups.drop).
Every row gives pairs (positive, negative) and players. Report only, no conclusion.
results.csv has a layer column: 1 or 2 on the per-class rows (the layer of the block: each block has its own
best set baseline on its own pairs), none on the full-pairs and same-map rows.

Usage (repo root, after experiments/tick_features/run.py --full-dataset and experiments/mouse_sensitivity/
run.py --full-dataset):
  uv run experiments/weapon_context/cells.py extract [--workers 3]   # per map into data/weapon_context/
  uv run experiments/weapon_context/cells.py score [--resamples 1000]
Writes experiments/weapon_context/cells/*.csv. No SteamID is written.
"""
import argparse
import importlib.util
import pickle
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
EXP = ROOT / "experiments"
OUT = HERE / "cells"
CACHE = ROOT / "data" / "weapon_context" / "cells_v3"  # v2: bursts joined at 32 ticks, post-round shots


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


wc = _load("weapon_context_run", HERE / "run.py")
f, schema = wc.f, wc.schema
TICKRATE = f.TICKRATE

FIVE = ("sniper", "rifle", "smg", "pistol", "heavy")
MIN_ROUNDS, MIN_TICKS, K = 3, 30 * TICKRATE, 2.0
GRID = 256.0
BURST_GAP = 32
MIN_PATHS, ROUTE_POINTS, ROUTE_THRESHOLD = 3, 32, 250.0
SNIPER_SHARE, MIN_GENUINE = 0.30, 20
DIST_EDGES = np.array([0, 250, 500, 750, 1000, 1250, 1500, 2000, 2500, 3000, 4000, np.inf])
SPEED_EDGES = np.array([0, 20, 50, 100, 150, 200, 250, np.inf])
FIRST_EDGES = np.array([0, 5, 10, 15, 20, 25, 30, 40, 50, 60, 80, 120, np.inf])
BURST_BINS = 11
BLOCKS = ("dist_dealt", "dist_taken", "shot_speed", "shot_crouch", "bursts", "first_damage", "still")
COLUMNS = ["tick", "round", "phase", "steamid", "side", "x", "y", "z", "vx", "vy", "alive", "weapon",
           "ducking"]


def hist(values, edges) -> np.ndarray:
    return np.histogram(np.asarray(values, float), edges)[0].astype(float)


# ---------- extraction ----------

def burst_lengths(ticks: np.ndarray, classes: np.ndarray) -> dict[str, np.ndarray]:
    """Per class: histogram of burst lengths (1..10, 11+).

    A burst ends at a gap of BURST_GAP ticks or more, or at a class change."""
    out = {c: np.zeros(BURST_BINS) for c in FIVE}
    if not len(ticks):
        return out
    order = np.argsort(ticks, kind="stable")
    ticks, classes = ticks[order], classes[order]
    start = np.r_[True, (np.diff(ticks) >= BURST_GAP) | (classes[1:] != classes[:-1])]
    ids = np.cumsum(start) - 1
    lengths = np.bincount(ids)
    for b, length in enumerate(lengths):
        c = classes[np.flatnonzero(ids == b)[0]]
        if c in out:
            out[c][min(length, BURST_BINS) - 1] += 1
    return out


def live_shots(shots: pd.DataFrame, rows: pd.DataFrame) -> pd.DataFrame:
    """The shots whose shooter's tick row (rows, aligned with shots) is live and alive, as the presence
    counts: a shot with no tick row, after the round end or while dead is dropped."""
    return shots[rows["live_alive"].astype("boolean").fillna(False).to_numpy(bool)]


def grid_counts(x: np.ndarray, y: np.ndarray) -> Counter:
    gx, gy = np.floor(np.asarray(x) / GRID).astype(int), np.floor(np.asarray(y) / GRID).astype(int)
    keys, counts = np.unique(np.c_[gx, gy], axis=0, return_counts=True) if len(gx) else ([], [])
    return Counter({(int(a), int(b)): int(n) for (a, b), n in zip(keys, counts, strict=True)})


def empty_level() -> dict:
    return {"rounds": 0, "ticks": 0, "occupancy": Counter(), "fights": Counter(), "paths": []}


def map_records(folder: Path) -> dict:
    """Layer 1 counts per class and Layer 2 levels per side and cell, for every player of one map."""
    if wc.HELD_OUT.search(str(folder)):
        raise SystemExit(f"held-out map refused: {folder}")
    t = schema.read(folder / "ticks.parquet")[COLUMNS].astype({"steamid": str})
    e = schema.read(folder / "events.parquet")
    t["six"] = wc.classes_of(t["weapon"])
    t["five"] = np.where(np.isin(t["six"], FIVE), t["six"], "")
    t["speed"] = np.hypot(t["vx"].to_numpy(float), t["vy"].to_numpy(float))
    t["live_alive"] = t["alive"].to_numpy(bool) & (t["phase"].astype(str) == "live")
    first_live = t[t["phase"].astype(str) == "live"].groupby("round")["tick"].min()
    key = t.set_index(["steamid", "tick"])
    hurt = e[(e["type"].astype(str) == "hurt") & e["steamid"].notna() & e["target_steamid"].notna()].copy()
    hurt = hurt.astype({"steamid": str, "target_steamid": str})
    pos = ["x", "y", "z"]
    at = key.reindex(list(zip(hurt["steamid"], hurt["tick"], strict=True)))
    to = key.reindex(list(zip(hurt["target_steamid"], hurt["tick"], strict=True)))
    hurt["dist"] = np.linalg.norm(at[pos].to_numpy(float) - to[pos].to_numpy(float), axis=1)
    hurt["attacker_five"], hurt["target_five"] = at["five"].to_numpy(), to["five"].to_numpy()
    for c in ("x", "y"):
        hurt[f"attacker_{c}"], hurt[f"target_{c}"] = at[c].to_numpy(float), to[c].to_numpy(float)
    hurt["attacker_side"] = at["side"].astype(str).to_numpy()
    hurt["target_side"] = to["side"].astype(str).to_numpy()
    hurt = hurt[np.isfinite(hurt["dist"])]
    shots = e[(e["type"].astype(str) == "shot") & e["steamid"].notna()].astype({"steamid": str})
    shot_rows = key.reindex(list(zip(shots["steamid"], shots["tick"], strict=True)))
    shots = shots.assign(five=shot_rows["five"].to_numpy(), speed=shot_rows["speed"].to_numpy(float),
                         ducking=shot_rows["ducking"].to_numpy(dtype=object))
    shots = live_shots(shots, shot_rows)
    paths = f.opening_paths(t, e)
    out = {}
    for sid, rows in t.groupby("steamid", observed=True):
        out[sid] = player_record(sid, rows.sort_values("tick"), hurt, shots, paths, first_live)
    return out


def player_record(sid: str, rows: pd.DataFrame, hurt: pd.DataFrame, shots: pd.DataFrame, paths: dict,
                  first_live: pd.Series) -> dict:
    live = rows[rows["live_alive"]]
    rnd_side = live.groupby("round")["side"].first().astype(str)
    primary = live[live["five"] != ""].groupby("round")["five"].agg(lambda s: s.value_counts().idxmax())
    layer1 = {c: {"rounds": 0, "ticks": 0, **{b: None for b in BLOCKS}} for c in FIVE}
    for c in FIVE:
        mine = live[live["five"] == c]
        layer1[c]["rounds"], layer1[c]["ticks"] = int(mine["round"].nunique()), len(mine)
    dealt = hurt[hurt["steamid"] == sid]
    taken = hurt[hurt["target_steamid"] == sid]
    my_shots = shots[shots["steamid"] == sid]
    bursts = burst_lengths(my_shots["tick"].to_numpy(), my_shots["five"].to_numpy(dtype=object))
    contact = pd.concat([dealt[["round", "tick", "attacker_five"]].rename(columns={"attacker_five": "five"}),
                         taken[["round", "tick", "target_five"]].rename(columns={"target_five": "five"})])
    first = contact.sort_values("tick").groupby("round").first()
    first["s"] = (first["tick"] - first_live.reindex(first.index).to_numpy(float)) / TICKRATE
    for c in FIVE:
        block = layer1[c]
        block["dist_dealt"] = hist(dealt.loc[dealt["attacker_five"] == c, "dist"], DIST_EDGES)
        block["dist_taken"] = hist(taken.loc[taken["target_five"] == c, "dist"], DIST_EDGES)
        s = my_shots[my_shots["five"] == c]
        block["shot_speed"] = hist(s["speed"], SPEED_EDGES)
        duck = s["ducking"].astype("boolean").fillna(False).to_numpy(bool)
        block["shot_crouch"] = np.array([(~duck).sum(), duck.sum()], float)
        block["bursts"] = bursts[c]
        block["first_damage"] = hist(first.loc[first["five"] == c, "s"].dropna(), FIRST_EDGES)
        if c == "sniper":
            held = live[live["five"] == "sniper"]
            still = (held["speed"] < f.STILL_SPEED).to_numpy()
            block["still"] = np.array([still.sum(), (~still).sum()], float)
    levels = layer2_levels(sid, live, dealt, taken, paths, rnd_side, primary)
    class_ticks = {c: layer1[c]["ticks"] for c in FIVE}
    return {"layer1": layer1, "levels": levels, "class_ticks": class_ticks}


def layer2_levels(sid: str, live: pd.DataFrame, dealt: pd.DataFrame, taken: pd.DataFrame, paths: dict,
                  rnd_side: pd.Series, primary: pd.Series) -> dict:
    """Layer 2 levels per side (all classes) and per (side, class); the map level is the sum of the sides."""
    levels = {}
    for side in ("T", "CT"):
        here = live[live["side"].astype(str) == side]
        levels[side] = empty_level()
        for c in FIVE:
            levels[(side, c)] = empty_level()
        for name, part in [(side, here), *(((side, c), here[here["five"] == c]) for c in FIVE)]:
            levels[name]["rounds"], levels[name]["ticks"] = int(part["round"].nunique()), len(part)
            levels[name]["occupancy"] = grid_counts(part["x"].to_numpy(float), part["y"].to_numpy(float))
        for who, frame in (("attacker", dealt), ("target", taken)):
            mine = frame[frame[f"{who}_side"] == side]
            levels[side]["fights"].update(grid_counts(mine[f"{who}_x"], mine[f"{who}_y"]))
            for c in FIVE:
                cell = mine[mine[f"{who}_five"] == c]
                levels[(side, c)]["fights"].update(grid_counts(cell[f"{who}_x"], cell[f"{who}_y"]))
    for (who, rnd), path in paths.items():
        if who != sid or rnd not in rnd_side.index:
            continue
        side = rnd_side[rnd]
        levels[side]["paths"].append(f.resample_path(path, ROUTE_POINTS))
        if rnd in primary.index:
            levels[(side, primary[rnd])]["paths"].append(f.resample_path(path, ROUTE_POINTS))
    for level in levels.values():
        group = level.pop("paths")
        level["n_paths"] = len(group)
        level["routes"] = None
        if group:
            templates, _, _ = f.route_templates(group, ROUTE_THRESHOLD, ROUTE_POINTS)
            level["routes"] = (np.stack(group), templates)
    return levels


def _extract_one(folder: Path) -> str:
    out = CACHE / f"{folder.parent.name}__{folder.name}.pkl"
    if out.exists():
        return f"{folder.name}: present"
    records = map_records(folder)
    tmp = out.with_suffix(".part")
    tmp.write_bytes(pickle.dumps(records))
    tmp.replace(out)
    return f"{folder.name}: {len(records)} players"


def extract(ticks: Path, workers: int) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    folders = wc.usable_folders(ticks)
    with ProcessPoolExecutor(workers) as pool:
        for k, message in enumerate(pool.map(_extract_one, folders), 1):
            print(f"  {k}/{len(folders)} {message}", flush=True)


# ---------- profiles: minimum, shrinkage, fallback ----------

def passes(level: dict) -> bool:
    return level["rounds"] >= MIN_ROUNDS and level["ticks"] >= MIN_TICKS


def blend(counts: np.ndarray, rounds: int, parent: np.ndarray, k: float = K) -> np.ndarray:
    """features.shrink_counts with the counts rescaled to `rounds`: w = n / (n + k), n = rounds."""
    counts = np.asarray(counts, float)
    if counts.sum() == 0 or rounds == 0:
        return np.asarray(parent, float)
    return f.shrink_counts(counts * (rounds / counts.sum()), parent, k)


def sparse_blend(level: Counter, rounds: int, parent: dict, k: float = K) -> dict:
    """blend() on sparse grid counts; `parent` already a probability dict."""
    total = sum(level.values())
    if total == 0 or rounds == 0:
        return dict(parent)
    w = rounds / (rounds + k)
    keys = set(level) | set(parent)
    return {b: w * level.get(b, 0) / total + (1 - w) * parent.get(b, 0.0) for b in keys}


def probs(counts: Counter) -> dict:
    total = sum(counts.values())
    return {b: n / total for b, n in counts.items()} if total else {}


def layer2_profile(levels: dict, component: str) -> tuple[dict, str]:
    """Blended distributions per side and cell for "occupancy" or "fights", and the level each cell used.
    Map level = both sides summed; a side or cell below the minimum stands on its parent."""
    whole = Counter()
    for side in ("T", "CT"):
        whole.update(levels[side][component])
    p_map = probs(whole)
    out, used = {}, {}
    for side in ("T", "CT"):
        lv = levels[side]
        p_side = sparse_blend(lv[component], lv["rounds"], p_map) if passes(lv) else p_map
        out[side] = p_side
        for c in FIVE:
            cell = levels[(side, c)]
            if passes(cell):
                out[(side, c)] = sparse_blend(cell[component], cell["rounds"], p_side)
                used[(side, c)] = "cell"
            else:
                out[(side, c)], used[(side, c)] = p_side, ("map x side" if passes(lv) else "map")
    out["map"] = p_map
    return out, used


def layer1_profile(layer1: dict) -> tuple[dict, dict]:
    """Blended probabilities per class and block; a class below the minimum stands on the pooled level."""
    pooled = {}
    for b in BLOCKS:
        parts = [layer1[c][b] for c in FIVE if layer1[c][b] is not None]
        pooled[b] = np.sum(parts, axis=0) if parts else None
    pooled["still"] = layer1["sniper"]["still"]
    p_pool = {b: (v / v.sum() if v is not None and v.sum() else None) for b, v in pooled.items()}
    out, used = {"pooled": p_pool}, {}
    for c in FIVE:
        lv = layer1[c]
        ok = passes(lv)
        used[c] = "class" if ok else "pooled"
        out[c] = {}
        for b in BLOCKS:
            parent = p_pool.get(b)
            if lv[b] is None or parent is None:
                out[c][b] = None
            else:
                out[c][b] = blend(lv[b], lv["rounds"], parent) if ok else parent
    return out, used


# ---------- distances ----------

def sparse_js(p: dict, q: dict) -> float:
    if not p or not q:
        return np.nan
    keys = list(set(p) | set(q))
    a = np.array([p.get(k, 0.0) for k in keys])
    b = np.array([q.get(k, 0.0) for k in keys])
    return wc.js(a, b)


def held(rec: dict, c: str) -> bool:
    return rec["layer1"][c]["rounds"] > 0


def class_distance(pa: dict, pb: dict, c: str) -> float:
    """Mean JS over the blocks both have at class c; NaN if none."""
    blocks = [wc.js(pa[c][b], pb[c][b]) for b in BLOCKS if pa[c][b] is not None and pb[c][b] is not None]
    blocks = [d for d in blocks if np.isfinite(d)]
    return float(np.mean(blocks)) if blocks else np.nan


def _mean(values) -> float:
    values = [d for d in values if np.isfinite(d)]
    return float(np.mean(values)) if values else np.nan


def pooled_distance(pa: dict, pb: dict) -> float:
    blocks = [wc.js(pa["pooled"][b], pb["pooled"][b]) for b in BLOCKS
              if pa["pooled"][b] is not None and pb["pooled"][b] is not None]
    blocks = [d for d in blocks if np.isfinite(d)]
    return float(np.mean(blocks)) if blocks else np.nan


def side_route(la: dict, lb: dict) -> float:
    if la["routes"] is None or lb["routes"] is None:
        return np.nan
    return route_pair(la["routes"], lb["routes"])


def route_pair(a: tuple, b: tuple) -> float:
    """tick_features route_distance for one side: median nearest-template distance both ways, averaged."""
    (paths_a, tmpl_a), (paths_b, tmpl_b) = a, b
    ab = np.median([f.nearest_template_distance(p, tmpl_b)[0] for p in paths_a])
    ba = np.median([f.nearest_template_distance(p, tmpl_a)[0] for p in paths_b])
    return float((ab + ba) / 2)


def cell_route(la: dict, lb: dict, ca: dict, cb: dict) -> float:
    """A cell's route distance blended with its side's, w = n / (n + K), n = smaller path count."""
    side = side_route(la, lb)
    n = min(ca["n_paths"], cb["n_paths"])
    if n < MIN_PATHS:
        return side
    w = n / (n + K)
    cell = route_pair(ca["routes"], cb["routes"])
    return w * cell + (1 - w) * side if np.isfinite(side) else cell


def shared_cells(ra: dict, rb: dict, classes=FIVE) -> list:
    return [(s, c) for s in ("T", "CT") for c in classes
            if ra["levels"][(s, c)]["rounds"] > 0 and rb["levels"][(s, c)]["rounds"] > 0]


def cell_values(ra: dict, rb: dict, pa: dict, pb: dict, cell: tuple) -> tuple[float, float, float]:
    """(occupancy, fights, routes) distances of one shared cell."""
    side = cell[0]
    return (sparse_js(pa["occupancy"][cell], pb["occupancy"][cell]),
            sparse_js(pa["fights"][cell], pb["fights"][cell]),
            cell_route(ra["levels"][side], rb["levels"][side], ra["levels"][cell], rb["levels"][cell]))


def map_fallback(ra: dict, rb: dict, pa: dict, pb: dict) -> tuple[float, float, float]:
    """A same-map pair with no shared cell: map-level occupancy and fights, side-level routes."""
    sides = [side_route(ra["levels"][s], rb["levels"][s]) for s in ("T", "CT")]
    return (sparse_js(pa["occupancy"]["map"], pb["occupancy"]["map"]),
            sparse_js(pa["fights"]["map"], pb["fights"]["map"]), _mean(sides))


# ---------- scoring ----------

def sniper_players(obs: pd.DataFrame, records: list[dict]) -> set:
    ticks = {}
    for p, rec in zip(obs["player"], records, strict=True):
        ticks.setdefault(p, Counter()).update(rec["class_ticks"])
    return {p for p, t in ticks.items() if sum(t.values()) and t["sniper"] / sum(t.values()) >= SNIPER_SHARE}


def fallback_counts(obs: pd.DataFrame, l1_used: list, l2_used: list, records: list) -> pd.DataFrame:
    rows = []
    for c in FIVE:
        held_n = sum(held(r, c) for r in records)
        rows.append({"layer": "1", "class": c, "observations": len(records), "holding": held_n,
                     **{f"{lvl} level": sum(u[c] == lvl and held(r, c)
                                            for u, r in zip(l1_used, records, strict=True))
                        for lvl in ("class", "pooled")}})
        cells = [(u, r) for u, r in zip(l2_used, records, strict=True)]
        for s in ("T", "CT"):
            rows.append({"layer": "2", "class": c, "side": s, "observations": len(records),
                         "holding": sum(r["levels"][(s, c)]["rounds"] > 0 for _, r in cells),
                         **{lvl: sum(u[(s, c)] == lvl and r["levels"][(s, c)]["rounds"] > 0 for u, r in cells)
                            for lvl in ("cell", "map x side", "map")}})
    del obs
    return pd.DataFrame(rows)


COMPONENTS = ("occupancy", "fights", "routes")


def pair_layers(pairs: pd.DataFrame, records: list, p1: list, p2: list, same_map: np.ndarray) -> dict:
    """Raw Layer 1 and Layer 2 component distances for the pairs, overall (with the fallback-only rule for
    a pair with nothing shared) and per class (NaN where the class or its cells are not shared). Layer 2 is
    NaN off the same map."""
    n = len(pairs)
    names = ["layer1", *COMPONENTS, *(f"{g} {c}" for c in FIVE for g in ("layer1", *COMPONENTS))]
    out = {k: np.full(n, np.nan) for k in names}
    out["l1_shared"], out["l2_shared"] = np.zeros(n, bool), np.zeros(n, bool)
    for k, (i, j) in enumerate(zip(pairs["a"], pairs["b"], strict=True)):
        ra, rb = records[i], records[j]
        shared = [c for c in FIVE if held(ra, c) and held(rb, c)]
        per_class = {c: class_distance(p1[i], p1[j], c) for c in shared}
        for c, d in per_class.items():
            out[f"layer1 {c}"][k] = d
        out["l1_shared"][k] = bool(shared)
        out["layer1"][k] = _mean(per_class.values()) if shared else pooled_distance(p1[i], p1[j])
        if not same_map[k]:
            continue
        cells = shared_cells(ra, rb)
        out["l2_shared"][k] = bool(cells)
        values = {cell: cell_values(ra, rb, p2[i], p2[j], cell) for cell in cells}
        overall = [_mean(v[m] for v in values.values()) for m in range(3)] if cells else \
            map_fallback(ra, rb, p2[i], p2[j])
        for m, comp in enumerate(COMPONENTS):
            out[comp][k] = overall[m]
            for c in {cell[1] for cell in cells}:
                out[f"{comp} {c}"][k] = _mean(v[m] for cell, v in values.items() if cell[1] == c)
    return out


def class_pairs(pairs: pd.DataFrame, records: list, l1_used: list, l2_used: list, c: str, same_map) -> dict:
    """Pairs where both observations pass the minimum at class c: Layer 1 (any pair), Layer 2 (same map,
    a side where both cells of class c pass)."""
    a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
    l1 = np.array([l1_used[i][c] == "class" and l1_used[j][c] == "class" and held(records[i], c)
                   and held(records[j], c) for i, j in zip(a, b, strict=True)], dtype=bool)
    l2 = np.array([bool(sm) and any(l2_used[i][(s, c)] == "cell" and l2_used[j][(s, c)] == "cell"
                                    for s in ("T", "CT")) for i, j, sm in zip(a, b, same_map, strict=True)],
                  dtype=bool)  # an empty test stays a boolean mask
    return {"layer1": l1, "layer2": l2}


def profiles(obs: pd.DataFrame) -> tuple[list, list, list, list, list]:
    """Records of every observation from the cache, with their Layer 1 and Layer 2 profiles."""
    records = []
    for demo, sid in zip(obs["demo"], obs["player"].astype(str), strict=True):
        records.append(pickle.loads((CACHE / f"{demo}.pkl").read_bytes())[sid])  # our own cache
    p1, l1_used = map(list, zip(*(layer1_profile(r["layer1"]) for r in records), strict=True))
    p2, l2_used = [], []
    for r in records:
        occ, used = layer2_profile(r["levels"], "occupancy")
        fights, _ = layer2_profile(r["levels"], "fights")
        p2.append({"occupancy": occ, "fights": fights})
        l2_used.append(used)
    return records, p1, l1_used, p2, l2_used


def score(resamples: int) -> None:
    tf = wc._load("tick_features_run", EXP / "tick_features" / "run.py")
    groups = wc._load("followups_groups", EXP / "full_dataset" / "followups" / "groups.py")
    groups.tf = tf
    tf.use_full_dataset(EXP / "full_dataset")
    # the 250-map run's observations from its cache: data/full_dataset/ now also holds the all-maps stream
    # (the all-maps mode, experiments/full_dataset_all/, loads every usable map instead)
    if getattr(tf, "ALL_MAPS", False):
        obs, features, tick = tf.load_observations()
    else:
        frozen = wc._load("followups_frozen", EXP / "full_dataset" / "followups" / "frozen.py")
        obs, features, tick = frozen.load()
    if obs["match"].str.contains(wc.HELD_OUT).any():
        raise SystemExit("held-out map in the observations")
    ids, player = np.unique(obs["player"], return_inverse=True)
    fold = (np.random.default_rng([tf.SEED, 1]).permutation(len(ids)) % tf.FOLDS)[player]
    rng = np.random.default_rng(tf.SEED)
    draws = rng.multinomial(len(ids), np.full(len(ids), 1 / len(ids)), resamples).astype(float)
    tests = {"all": tf.sample_pairs(obs, rng, cross_match=False),
             "cross-match": tf.sample_pairs(obs, rng, cross_match=True),
             "transfer": tf.transfer_pairs(obs)}
    print(f"{len(obs)} observations, {len(ids)} players, {obs['demo'].nunique()} maps", flush=True)
    records, p1, l1_used, p2, l2_used = profiles(obs)
    OUT.mkdir(parents=True, exist_ok=True)
    fallback_counts(obs, l1_used, l2_used, records).to_csv(OUT / "fallback.csv", index=False)
    snipers = sniper_players(obs, records)
    log_step = groups.sensitivity_log_steps(obs)
    maps = obs["map"].to_numpy()
    raw = {}
    with wc.tick_groups(tf, ("inspect", "jump", "movement")):
        for name, pairs in tests.items():
            a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
            base = tf.group_distances(pairs, obs, tick, tf.Baseline(features, player), fold)
            same_map = maps[a] == maps[b]
            raw[name] = {"base": base, "same_map": same_map, "sens": np.abs(log_step[a] - log_step[b]),
                         **pair_layers(pairs, records, p1, p2, same_map)}
            for c in FIVE:
                raw[name][f"pass {c}"] = class_pairs(pairs, records, l1_used, l2_used, c, same_map)
            print(f"  distances: {name}, {len(pairs)} pairs", flush=True)
    results, paired, checks, no_shared, counts, change = [], [], [], [], [], {}
    published = pd.read_csv(EXP / "full_dataset" / "tick_features" / "results.csv").set_index(
        ["test", "features"])
    for name, pairs in tests.items():
        ref = "all" if name == "transfer" else name
        r, rr = raw[name], raw[ref]
        with wc.tick_groups(tf, ("inspect", "jump", "movement")):
            z = tf.standardised(r["base"], pairs, tests[ref], rr["base"], fold)
        extra = ["layer1", "occupancy", "fights", "routes", "sens",
                 *(f"{g} {c}" for c in FIVE for g in ("layer1", "occupancy", "fights", "routes"))]
        for g in extra:
            z[g] = groups.standardise_column(r[g], pairs, tests[ref], rr[g], fold)
        z["layer2"] = tf.set_distance(z, ["occupancy", "fights", "routes"])
        for c in FIVE:
            z[f"layer2 {c}"] = tf.set_distance(z, [f"occupancy {c}", f"fights {c}", f"routes {c}"])
        a, b, same = (pairs[c].to_numpy() for c in ("a", "b", "same"))
        on = {"same": same, "pa": player[a], "pb": player[b], "draws": draws}
        best = ["habits,buy", "jump", "movement", "inspect"]
        checks.append({"test": name, "auc_here": tf.measure(tf.set_distance(z, best), **on)["auc"],
                       "auc_tick_features": published.loc[(name, "habits,buy + jump + movement + inspect"),
                                                          "auc"]})
        no_shared.append({"test": name, "pairs": len(pairs), "same map pairs": int(r["same_map"].sum()),
                          "no shared class (layer 1 fallback only)": int((~r["l1_shared"]).sum()),
                          "same map, no shared cell (layer 2 fallback only)":
                              int((r["same_map"] & ~r["l2_shared"]).sum())})
        rows, prs, dist_change = evaluate(tf, z, r, on, name, best, snipers, obs, a, b, counts)
        results += rows
        paired += prs
        change[name] = (dist_change, on)
        print(f"  scored: {name}", flush=True)
    team = team_change(obs, tests, change, groups)
    write(results, paired, checks, no_shared, counts, team)


def write(results, paired, checks, no_shared, counts, team) -> None:
    for file, table in (("results", results), ("paired", paired), ("check", checks), ("no_shared", no_shared),
                        ("class_counts", counts), ("team_change", team)):
        pd.DataFrame(table).round(4).to_csv(OUT / f"{file}.csv", index=False)
    print(pd.DataFrame(results)[["test", "pairs", "features", "auc", "auc_lo", "auc_hi", "pos", "neg",
                                 "pos_players"]].round(4).to_string(index=False))
    print(pd.DataFrame(paired).round(4).to_string(index=False))
    print(pd.DataFrame(checks).round(4).to_string(index=False))


def _sub(on: dict, keep: np.ndarray) -> dict:
    return {k: (v[keep] if k != "draws" else v) for k, v in on.items()}


def evaluate(tf, z, r, on, name, best, snipers, obs, a, b, counts) -> tuple[list, list, dict]:
    """Rows of one test: full pairs, same-map pairs, per class."""
    rows, paired = [], []
    sens = ["sens"]
    sets_full = {"layer 1 alone": ("raw", r["layer1"]), "best set": best, "best + L1": [*best, "layer1"]}
    sets_map = {"layer 2 alone": ["occupancy", "fights", "routes"],
                "occupancy alone": ("raw", r["occupancy"]),
                "fights alone": ("raw", r["fights"]), "routes alone": ("raw", r["routes"]),
                "layer 1 alone": ("raw", r["layer1"]), "best set": best, "best + L2": [*best, "layer2"],
                "best + L1 + L2": [*best, "layer1", "layer2"], "best + L1": [*best, "layer1"]}

    def dist(spec):
        return spec[1] if isinstance(spec, tuple) else tf.set_distance(z, spec)

    def run(subset: str, sets: dict, keep: np.ndarray, pairs_to: list[tuple[str, str]], layer: str = "none"):
        o = _sub(on, keep)
        d = {}
        for label, spec in sets.items():
            d[label] = dist(spec)[keep]
            if not isinstance(spec, tuple):
                d[f"{label} + sensitivity"] = tf.set_distance(z, [*spec, *sens])[keep]
        for label, values in d.items():
            rows.append({"test": name, "pairs": subset, "layer": layer, "features": label,
                         **tf.measure(values, **o)})
        for new, old in pairs_to:
            for suffix in ("", " + sensitivity"):
                if new + suffix in d and old + suffix in d:
                    paired.append({"test": name, "pairs": subset, "set": new + suffix,
                                   "against": old + suffix,
                                   **tf.paired(d[new + suffix], d[old + suffix], **o)})
        return d

    everything = np.ones(len(a), bool)
    d_full = run("all pairs", sets_full, everything, [("best + L1", "best set")])
    d_map = run("same map", sets_map, r["same_map"],
                [("best + L2", "best set"), ("best + L1 + L2", "best set"), ("best + L1 + L2", "best + L1")])
    sniper_pair = np.isin(obs["player"].to_numpy()[a], list(snipers)) & np.isin(
        obs["player"].to_numpy()[b], list(snipers))
    for c in FIVE:
        scope = sniper_pair if c == "sniper" else everything
        for layer, keep in (("layer 1", r[f"pass {c}"]["layer1"] & scope),
                            ("layer 2", r[f"pass {c}"]["layer2"] & scope)):
            genuine = int((on["same"] & keep).sum())
            counts.append({"test": name, "class": c, "layer": layer,
                           "pairs scope": "sniper players" if c == "sniper" else "all players",
                           "pairs passing": int(keep.sum()), "genuine pairs": genuine,
                           "players in genuine pairs": len(np.unique(on["pa"][on["same"] & keep])),
                           "reported": genuine >= MIN_GENUINE})
            if genuine < MIN_GENUINE:
                continue
            g = "layer1" if layer == "layer 1" else "layer2"
            run(f"{c}, both pass ({'sniper players' if c == 'sniper' else 'all players'})",
                {f"{layer} {c} alone": ("raw", r[f"{g} {c}"] if g == "layer1" else z[f"{g} {c}"].to_numpy()),
                 "best set": best, f"best + {layer} {c}": [*best, f"{g} {c}"]},
                keep, [(f"best + {layer} {c}", "best set")], layer=layer.removeprefix("layer "))
    change = {"best set": d_full["best set"], "layer 1": d_full["layer 1 alone"],
              "best + L1": d_full["best + L1"],
              "layer 2 (same map)": dist(sets_map["layer 2 alone"]),
              "best set (same map)": dist(best), "best + L2 (same map)": dist(sets_map["best + L2"]),
              "same_map": r["same_map"]}
    del d_map
    return rows, paired, change


def team_change(obs: pd.DataFrame, tests: dict, change: dict, groups) -> list:
    side = groups.move_sides(obs)
    cross = tests["cross-match"]
    a, b, same = (cross[c].to_numpy() for c in ("a", "b", "same"))
    moved = side >= 0
    keep = (moved[a] | moved[b]) & ~(same & (side[a] != side[b]))  # groups.py's same-players subset
    d_t, on_t = change["transfer"]
    d_c, on_c = change["cross-match"]
    rows = []
    for label in ("best set", "layer 1", "best + L1", "layer 2 (same map)", "best set (same map)",
                  "best + L2 (same map)"):
        kt = np.ones(len(on_t["same"]), bool)
        kc = keep.copy()
        if "same map" in label:
            kt, kc = d_t["same_map"], keep & d_c["same_map"]
        ot, oc = _sub(on_t, kt), _sub(on_c, kc)
        rows.append({"features": label, "pos_transfer": int(ot["same"].sum()),
                     "neg_transfer": int((~ot["same"]).sum()),
                     "players_transfer": len(np.unique(ot["pa"][ot["same"]])),
                     "pos_same_players": int(oc["same"].sum()), "neg_same_players": int((~oc["same"]).sum()),
                     "players_same_players": len(np.unique(oc["pa"][oc["same"]])),
                     **groups.drop(d_t[label][kt], ot, d_c[label][kc], oc)})
    return rows


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Weapon cells on the full dataset.")
    cli.add_argument("step", choices=["extract", "score"])
    cli.add_argument("--workers", type=int, default=3)
    cli.add_argument("--resamples", type=int, default=1000)
    cli.add_argument("--ticks", type=Path, default=ROOT / "data" / "full_dataset" / "ticks")
    args = cli.parse_args()
    if args.step == "extract":
        extract(args.ticks, args.workers)
    else:
        score(args.resamples)
    sys.exit(0)
