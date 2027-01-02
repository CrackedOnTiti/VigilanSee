# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Do the tick-level features improve player identification? First comparison on the 14 extracted maps.

Inputs (run first: ml/ticks/extract_ticks.py, then experiments/tick_features/fingerprints.py):
  data/ticks/<match>/<map_game>/{ticks,events,demo}.parquet     tick tables
  data/tick_features/fingerprints/<match>__<map_game>.csv       habits,buy recomputed (baseline)

One observation = one player on one map. Every feature set scores the SAME pairs of observations with a
distance (smaller = more likely the same player); nothing is trained beyond standardisation.

Feature groups and their pair distance:
  habits,buy  the benchmark's Zhang Test A pair distance (z-scores and pooled within-player variance)
  pitch       Jensen-Shannon distance of the pitch histograms while moving
  inspect     JS distance of [first-inspect delay hist, inspect interval hist, rounds without inspect]
  jump        JS distance of [scroll-burst length hist (1..16), spacebar presses]
  movement    symmetrised weighted row KL of the 27 x 27 transition counts (features.transition_divergence)
  routes      opening routes per side, nearest-template distance both ways (same map name only)
Combinations: mean of the groups' distances, each standardised (mean / std) on the training pairs;
a group missing for a pair (routes on two different maps) is left out of that pair's mean.

Identity-disjoint fitting: players are split in FOLDS folds. Everything fitted for a pair (habits,buy
z-scores and pooled variance, the standardisation of every group's distance) comes only from players
outside the folds of the pair's two players. That includes the reference distances the standardisation
reads: for a pair from folds (a, b), a reference pair from folds (c, d) gets its habits,buy distance
fitted on the folds outside {a, b, c, d}.

Tests (same pairs for every feature set):
  all          Zhang Test A style: every same-player pair, 9 different-player pairs per positive, 25% of
               them from the same demo (zhang.sample_pairs on feature/benchmark)
  cross-match  same, but both kinds of pairs come from two different matches (no same-day pairs)
  transfer     each transfer player's maps after the team change against his maps before (positives) and
               every other player's maps (negatives), the query's match excluded; plus the rank of the
               true player among all candidates (candidate distance = mean over its maps)
Metrics: AUC and detect@5% (impostors flagged at the threshold that flags 5% of genuine pairs), with 95%
intervals from an identity bootstrap: a positive weighs as often as its player is drawn, a negative as
often as both its players are (copied from feature/benchmark's ml/zhang.py and ml/metrics.py).

Usage (repo root): uv run experiments/tick_features/run.py [--resamples 1000]
  [--ticks DIR] [--fingerprints DIR] [--cache DIR] [--out DIR] [--transfers FILE]
Writes <out>/{results,transfer_ranks}.csv (default experiments/tick_features/); caches per-map vectors
and the scored pairs in <cache> (default data/tick_features/). The defaults are the 14-map run.
--transfers: a JSON file {name: [before prefix, after prefix]} replacing TRANSFERS, for another set of
matches. With no transfer pair in the data, the transfer test is skipped.

All-maps mode (experiments/full_dataset_all/), only when the environment variable FULL_DATASET is "all"
and a script calls use_full_dataset(); without it nothing below applies:
  inputs      outputs under experiments/full_dataset_all/, transfers from its transfers.json, cache in
              data/full_dataset/tick_features_all/. Each map's tick vectors are read from
              data/full_dataset/tick_vectors/<match>__<map_game>.pkl, written by experiments/full_dataset_all/
              stream.py with tick_vectors() on the full tick table (deleted after, for disk).
  pair cap    sample_pairs() and transfer_pairs() first build their pairs as above. Then, when a test
              holds more than MAX_PAIRS = 500,000 pairs, cap_pairs() keeps a random subset, drawn with its
              own generator numpy default_rng([SEED, 2, kind]) (kind 0 all, 1 cross-match, 2 transfer), so
              the protocol's shared generator draws as before. all and cross-match: positives and
              negatives each keep the same share, MAX_PAIRS / pairs, rounded down, so the 1:9 ratio holds.
              transfer: every positive is kept and the negatives are drawn down to MAX_PAIRS minus the
              positives. The kept pairs stay in their original order. transfer_pairs() builds its rows with
              numpy (same rows, same order: tests/test_run.py checks it against the loop).
  computing   group_distances() computes the tick groups' distances in WORKERS processes and caches them
              per exact pair list (data/full_dataset/tick_features_all/pairs/). Same function per pair:
              no number changes.
"""
import argparse
import hashlib
import itertools
import json
import multiprocessing
import os
import pickle
import sys
import types
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml" / "ticks"))
import features as f  # noqa: E402
import schema  # noqa: E402

TICKS, FINGERPRINTS = Path("data/ticks"), Path("data/tick_features/fingerprints")
CACHE, OUT = Path("data/tick_features"), Path("experiments/tick_features")
# V1 rerun inputs (experiments/V1_RERUN.md): re-extracted tick tables, command-based habits
V1_TICKS, V1_FINGERPRINTS = Path("data/v1/ticks"), Path("data/v1/fingerprints")
V1_CACHE = Path("data/v1/tick_features")
FULL_TICKS, FULL_FINGERPRINTS = Path("data/full_dataset/ticks"), Path("data/full_dataset/fingerprints")
FULL_CACHE, FULL_OUT = Path("data/full_dataset/tick_features"), Path("experiments/full_dataset")
FULL_TRANSFERS = FULL_OUT / "transfers.json"  # written by experiments/full_dataset/manifest.py
ALL_MAPS = os.environ.get("FULL_DATASET") == "all"  # all-maps mode, see the module text
if ALL_MAPS:
    FULL_CACHE, FULL_OUT = Path("data/full_dataset/tick_features_all"), Path("experiments/full_dataset_all")
    FULL_TRANSFERS = FULL_OUT / "transfers.json"  # written by experiments/full_dataset_all/checkpoint.py
FULL_VECTORS = Path("data/full_dataset/tick_vectors")
VECTORS: Path | None = None  # set by use_full_dataset() in all-maps mode
MAX_PAIRS: int | None = None  # set by use_full_dataset() in all-maps mode
ALL_MAX_PAIRS, WORKERS = 500_000, 4
SEED, FOLDS, RESAMPLES = 0, 5, 1000
NEGATIVES_PER_POSITIVE, SAME_DEMO_SHARE = 9, 0.25
GAP_CAP = 9.0  # ml/evaluate.py: one feature counts at most 3 pooled standard deviations
FALSE_ALARMS = 0.05
ROUTE_POINTS, ROUTE_THRESHOLD = 32, 250.0  # resampled points per route; template merge distance (units)
BASELINE, TICK_GROUPS = "habits,buy", ("pitch", "inspect", "jump", "movement", "routes")
# Where each feature group comes from. config: set partly by key bindings and game config (buy binds,
# jump on the scroll wheel or the spacebar), so someone playing on another person's account with the
# same config inherits it. behaviour: how the player plays. habits,buy is one distance over both kinds.
GROUP_KIND = {"habits": "behaviour", "buy": "config", "pitch": "behaviour", "inspect": "behaviour",
              "jump": "config", "movement": "behaviour", "routes": "behaviour"}


def kinds(members: list[str]) -> set[str]:
    """The kinds of the feature groups in a set; habits,buy counts as habits and buy."""
    return {GROUP_KIND[part] for group in members for part in group.split(",")}


FEATURE_SETS = {
    BASELINE: [BASELINE], **{g: [g] for g in TICK_GROUPS},
    "tick (all groups)": list(TICK_GROUPS),
    "tick without routes": [g for g in TICK_GROUPS if g != "routes"],
    "habits,buy + tick": [BASELINE, *TICK_GROUPS],
    # ablations: which groups carry the gain when added to the baseline
    **{f"habits,buy + {g}": [BASELINE, g] for g in TICK_GROUPS if g != "routes"},
    "habits,buy + jump + movement": [BASELINE, "jump", "movement"],
    "habits,buy + jump + movement + inspect": [BASELINE, "jump", "movement", "inspect"],
}
# Team changes inside the 14 maps: match folder prefixes before / after. kyxsan has no map before his
# move (only the BLAST match is extracted), so he can't be used.
TRANSFERS = {"Jimpphat": ("iem-rio", "blast-bounty"), "Brollan": ("iem-rio", "iem-beijing"),
             "MartinezSa": ("pgl-astana", "iem-beijing"), "xfl0ud": ("pgl-astana", "esports-world-cup")}


# ---------- observations ----------

def tick_vectors(d: Path) -> dict[str, dict]:
    """Per player of one map: count vectors of the four histogram groups and opening routes per side."""
    t, e = schema.read(d / "ticks.parquet"), schema.read(d / "events.parquet")
    t = t.astype({"steamid": str})
    bounds = f.round_bounds(t)
    starts = bounds["start"].to_numpy()
    out = {}
    for sid, unsorted in t.groupby("steamid", observed=True):
        rows = unsorted.sort_values("tick")
        tick = rows["tick"].to_numpy()
        alive = rows["alive"].to_numpy(bool)
        live = rows["phase"].astype(str).to_numpy() == "live"
        speed = np.hypot(rows["vx"].to_numpy(float), rows["vy"].to_numpy(float))
        inspect = f.inspect_rhythm(tick[f.rising(rows["btn_inspect"].to_numpy(bool) & alive)], starts)
        scroll = tick[rows["btn_scroll_jump"].to_numpy(bool) & alive]
        contiguous = np.r_[False, np.diff(tick) == 1]
        out[sid] = {
            "pitch": f.pitch_histogram(rows["pitch"].to_numpy(), alive & live & (speed >= f.STILL_SPEED)),
            "inspect": np.r_[inspect["first"], inspect["interval"],
                             inspect["rounds"] - inspect["rounds_with_inspect"]],
            "jump": np.r_[f.jump_bursts(scroll)["length_hist"],
                          f.rising(rows["btn_jump"].to_numpy(bool) & alive).sum()],
            "movement": f.transition_counts(
                f.movement_states(rows["vx"], rows["vy"], rows["yaw"], alive & live & contiguous)),
            "routes": {},
        }
    side_at = t.set_index(["steamid", "tick"])["side"].astype(str)
    freeze_end = bounds["freeze_end"].dropna().astype(int)
    paths: dict[tuple[str, str], list] = {}
    for (sid, rnd), path in f.opening_paths(t, e).items():
        side = side_at.get((sid, int(freeze_end[rnd])))
        if side is None:  # not in the round's first live tick: no starting side, skip this route only
            continue
        paths.setdefault((sid, side), []).append(path)
    for (sid, side), group in paths.items():
        templates, _, _ = f.route_templates(group, ROUTE_THRESHOLD, ROUTE_POINTS)
        out[sid]["routes"][side] = (np.stack([f.resample_path(p, ROUTE_POINTS) for p in group]), templates)
    return out


def _inputs(ticks, fingerprints):
    """Snapshot the inventory to detect changes while loading."""
    inventory = {}
    for csv in sorted(fingerprints.glob("*.csv")):
        folder = ticks.joinpath(*csv.stem.split("__", 1))
        vectors = folder / "ticks.parquet" if VECTORS is None else VECTORS / f"{csv.stem}.pkl"
        files = (vectors, folder / "events.parquet", folder / "demo.parquet", csv)
        inventory[files] = tuple((s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
                                 for s in map(Path.stat, files))
    return inventory


def _digest(files):
    hashes = []
    for path in files:
        with path.open("rb") as stream:
            hashes.append(hashlib.file_digest(stream, "sha256").digest())
    return tuple(hashes)


def _map_rows(csv, demo, vectors):
    table = pd.read_csv(csv, dtype={"player": str})
    table = table[table["player"].isin(vectors)]
    obs = table[["player", "name", "team", "match"]].copy()
    obs["map"] = str(schema.read(demo)["map"].iloc[0])
    obs["demo"] = csv.stem
    features = [c for c in table.columns if c.startswith(("habits.", "buy."))]
    return obs, table[features].astype(float)


def use_v1(folder: Path) -> Path:
    """Make the V1 rerun inputs the defaults of this module (experiments/V1_RERUN.md) and return the
    folder's v1/ output folder. Scripts call it only with --v1; without it nothing changes."""
    global TICKS, FINGERPRINTS, CACHE
    TICKS, FINGERPRINTS, CACHE = V1_TICKS, V1_FINGERPRINTS, V1_CACHE
    return folder / "v1"


def use_full_dataset(folder: Path) -> Path:
    """Make the full-dataset inputs (experiments/full_dataset/) the defaults of this module, transfers
    included, and return the folder's output folder under experiments/full_dataset/. Scripts call it only
    with --full-dataset; without it nothing changes."""
    global TICKS, FINGERPRINTS, CACHE, VECTORS, MAX_PAIRS
    TICKS, FINGERPRINTS, CACHE = FULL_TICKS, FULL_FINGERPRINTS, FULL_CACHE
    if ALL_MAPS:
        VECTORS, MAX_PAIRS = FULL_VECTORS, ALL_MAX_PAIRS
    TRANSFERS.clear()
    TRANSFERS.update({name: tuple(sides) for name, sides in json.loads(FULL_TRANSFERS.read_text()).items()})
    return FULL_OUT / folder.name


def load_observations(ticks: Path | None = None, fingerprints: Path | None = None,
                      cache_dir: Path | None = None) -> tuple[pd.DataFrame, pd.DataFrame, list[dict]]:
    """Keep matching observations in CSV order. Cache each map by content. A path left out is the
    module default (TICKS, FINGERPRINTS, CACHE), read at call time."""
    ticks = TICKS if ticks is None else ticks
    fingerprints = FINGERPRINTS if fingerprints is None else fingerprints
    cache_dir = CACHE if cache_dir is None else cache_dir
    cache = cache_dir / "observations_v2.pkl"
    previous = pd.read_pickle(cache) if cache.exists() else {}
    before = _inputs(ticks, fingerprints)
    current = {}
    rows, base, tick = [], [], []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for files, hashes in zip(before, pool.map(_digest, before), strict=True):
            tick_path, _, demo, csv = files
            key = csv.stem
            old = previous.get(key)
            if old is not None and old[0] == hashes:
                _, vectors, obs, features = old
            else:
                # Only ticks and events affect the expensive per-player vectors.
                reuse = old is not None and old[0][:2] == hashes[:2]
                if reuse:
                    vectors = old[1]
                elif tick_path.suffix == ".pkl":  # all-maps mode: tick_vectors() written by the stream
                    vectors = pickle.loads(tick_path.read_bytes())
                else:
                    vectors = tick_vectors(tick_path.parent)
                obs, features = _map_rows(csv, demo, vectors)
            current[key] = (hashes, vectors, obs, features)
            if obs.empty:
                continue
            rows.append(obs)
            base.append(features)
            tick.extend(vectors[player] for player in obs["player"])
    if before != _inputs(ticks, fingerprints):
        raise RuntimeError("Tick inputs changed during loading. Retry on stable files.")
    if previous.keys() != current.keys() or any(current[k][0] != previous[k][0] for k in current):
        cache_dir.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=cache_dir, delete_on_close=False) as tmp:
            pd.to_pickle(current, tmp)
            tmp.close()
            Path(tmp.name).replace(cache)
    if not rows:
        return pd.DataFrame(), pd.DataFrame(), []
    return pd.concat(rows, ignore_index=True), pd.concat(base, ignore_index=True), tick


# ---------- pair distances ----------

def js(p: np.ndarray, q: np.ndarray) -> float:
    """Jensen-Shannon distance (base 2, in [0, 1]) of two count vectors; NaN if one is empty."""
    p, q = np.asarray(p, float).ravel(), np.asarray(q, float).ravel()
    if p.sum() == 0 or q.sum() == 0:
        return np.nan
    p, q = p / p.sum(), q / q.sum()
    m = (p + q) / 2

    def kl(x: np.ndarray) -> float:
        keep = x > 0
        return float((x[keep] * np.log2(x[keep] / m[keep])).sum())
    return float(np.sqrt(max(kl(p) + kl(q), 0.0) / 2))


def route_distance(a: dict, b: dict) -> float:
    """Mean over the sides both have: median nearest-template distance of a's routes to b's templates and
    of b's routes to a's, averaged. Callers only pass observations on the same map."""
    sides = [s for s in ("T", "CT") if s in a and s in b]
    if not sides:
        return np.nan
    per_side = []
    for s in sides:
        (paths_a, tmpl_a), (paths_b, tmpl_b) = a[s], b[s]
        ab = np.median([f.nearest_template_distance(p, tmpl_b)[0] for p in paths_a])
        ba = np.median([f.nearest_template_distance(p, tmpl_a)[0] for p in paths_b])
        per_side.append((ab + ba) / 2)
    return float(np.mean(per_side))


def tick_distance(group: str, a: dict, b: dict, same_map: bool) -> float:
    if group == "movement":
        if a["movement"].sum() == 0 or b["movement"].sum() == 0:
            return np.nan
        return (f.transition_divergence(a["movement"], b["movement"])
                + f.transition_divergence(b["movement"], a["movement"])) / 2
    if group == "routes":
        return route_distance(a["routes"], b["routes"]) if same_map else np.nan
    return js(a[group], b[group])


class Baseline:
    """habits,buy pair distance with z-scores and pooled variance fitted on training players only."""

    def __init__(self, features: pd.DataFrame, player: np.ndarray):
        self.features, self.player, self.cache = features, player, {}

    def fit(self, train: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        key = train.tobytes()
        if key not in self.cache:
            rows = self.features[train]
            mean, std = rows.mean(), rows.std()
            usable = std > 0
            z_train = ((rows.loc[:, usable] - mean[usable]) / std[usable]).fillna(0)
            pooled = z_train.groupby(self.player[train]).var().mean().to_numpy()
            keep = pooled > 0
            cols = usable[usable].index[keep]
            z = ((self.features[cols] - mean[cols]) / std[cols]).fillna(0).to_numpy()
            self.cache[key] = (z, pooled[keep])
        return self.cache[key]

    def distance(self, a: int, b: int, train: np.ndarray) -> float:
        return float(self.distances(np.array([a]), np.array([b]), train)[0])

    def distances(self, a: np.ndarray, b: np.ndarray, train: np.ndarray) -> np.ndarray:
        z, pooled = self.fit(train)
        return np.sqrt(np.minimum((z[a] - z[b]) ** 2 / (2 * pooled), GAP_CAP).sum(axis=1))


# ---------- pairs ----------

def sample_pairs(obs: pd.DataFrame, rng: np.random.Generator, cross_match: bool) -> pd.DataFrame:
    """Every same-player pair and 9 different-player pairs per positive (zhang.sample_pairs: 25% of the
    negatives from the same demo). cross_match: only pairs from two different matches, no same-demo quota."""
    i, j = np.triu_indices(len(obs), 1)
    player, demo, match = (obs[c].to_numpy() for c in ("player", "demo", "match"))
    same = player[i] == player[j]
    ok = match[i] != match[j] if cross_match else np.ones(len(i), bool)
    same_demo = ~same & (demo[i] == demo[j]) & ok
    other = ~same & ~same_demo & ok
    wanted = NEGATIVES_PER_POSITIVE * (same & ok).sum()
    quota = 0 if cross_match else round(SAME_DEMO_SHARE * wanted)
    demo_taken = rng.permutation(np.flatnonzero(same_demo))[:quota]
    other_taken = rng.permutation(np.flatnonzero(other))[:wanted - len(demo_taken)]
    picked = np.r_[np.flatnonzero(same & ok), demo_taken, other_taken].astype(int)
    return cap_pairs(pd.DataFrame({"a": i[picked], "b": j[picked], "same": same[picked]}), int(cross_match))


def cap_pairs(pairs: pd.DataFrame, kind: int) -> pd.DataFrame:
    """All-maps mode only (MAX_PAIRS set): the pair cap of the module text. Otherwise the pairs unchanged."""
    if MAX_PAIRS is None or len(pairs) <= MAX_PAIRS:
        return pairs
    rng = np.random.default_rng([SEED, 2, kind])
    same = pairs["same"].to_numpy(bool)
    pos, neg = np.flatnonzero(same), np.flatnonzero(~same)
    if kind == 2:
        keep_pos, n_neg = pos, MAX_PAIRS - len(pos)
    else:
        share = MAX_PAIRS / len(pairs)
        keep_pos, n_neg = rng.choice(pos, int(len(pos) * share), replace=False), int(len(neg) * share)
    keep = np.sort(np.r_[keep_pos, rng.choice(neg, n_neg, replace=False)])
    return pairs.iloc[keep].reset_index(drop=True)


def _starts(match: pd.Series, prefixes: str | list[str]) -> pd.Series:
    """Rows whose match folder starts with the prefix, or with any of a list of prefixes."""
    return match.str.startswith(tuple([prefixes] if isinstance(prefixes, str) else prefixes))


def transfer_pairs(obs: pd.DataFrame, transfers: dict | None = None) -> pd.DataFrame:
    """Each transfer player's after-maps (query, column a) against his before-maps and every other
    player's maps outside the query's match. Each side is a match folder prefix or a list of them.
    `transfers` left out: the module's TRANSFERS, read at call time. Raises ValueError if a name matches
    more than one SteamID or if a before prefix and an after prefix match a common match."""
    transfers = TRANSFERS if transfers is None else transfers
    matches = obs["match"].drop_duplicates()
    for name, (before, after) in transfers.items():
        ids = sorted(obs.loc[obs["name"].str.lower() == name.lower(), "player"].unique())
        if len(ids) > 1:
            raise ValueError(f"transfer {name!r} matches several SteamIDs: {ids}")
        common = sorted(set(matches[_starts(matches, before)]) & set(matches[_starts(matches, after)]))
        if common:
            raise ValueError(f"transfer {name!r}: before {before!r} and after {after!r} both match {common}")
    if MAX_PAIRS is not None:
        return cap_pairs(_transfer_rows_numpy(obs, transfers), 2)
    rows = []
    for name, (before, after) in transfers.items():
        mine = obs["name"].str.lower() == name.lower()
        queries = np.flatnonzero(mine & _starts(obs["match"], after))
        own = np.flatnonzero(mine & _starts(obs["match"], before))
        for q in queries:
            others = np.flatnonzero(~mine & (obs["match"] != obs["match"].iloc[q]))
            rows += [{"a": q, "b": b, "same": True, "transfer": name} for b in own]
            rows += [{"a": q, "b": b, "same": False, "transfer": name} for b in others]
    return pd.DataFrame(rows)


def _transfer_rows_numpy(obs: pd.DataFrame, transfers: dict) -> pd.DataFrame:
    """transfer_pairs()'s rows built with numpy: same rows, same order, same columns."""
    match = obs["match"].to_numpy()
    parts = []
    for name, (before, after) in transfers.items():
        mine = (obs["name"].str.lower() == name.lower()).to_numpy()
        queries = np.flatnonzero(mine & _starts(obs["match"], after).to_numpy())
        own = np.flatnonzero(mine & _starts(obs["match"], before).to_numpy())
        for q in queries:
            others = np.flatnonzero(~mine & (match != match[q]))
            b = np.r_[own, others].astype(int)
            parts.append(pd.DataFrame({"a": np.full(len(b), q, dtype=int), "b": b,
                                       "same": np.r_[np.ones(len(own), bool), np.zeros(len(others), bool)],
                                       "transfer": name}))
    if not parts:
        return pd.DataFrame({"a": np.zeros(0, int), "b": np.zeros(0, int), "same": np.zeros(0, bool),
                             "transfer": np.zeros(0, str)})
    return pd.concat(parts, ignore_index=True)


# ---------- scoring ----------

def held_out(folds) -> str:
    """Column of group_distances holding the habits,buy distance fitted without these folds."""
    return f"{BASELINE} without folds {','.join(str(int(x)) for x in sorted(set(folds)))}"


def group_distances(pairs: pd.DataFrame, obs: pd.DataFrame, tick: list[dict], base: Baseline,
                    fold: np.ndarray) -> pd.DataFrame:
    """Raw distance of every group for every pair (NaN where a group is undefined). Extra held_out()
    columns: the pair's habits,buy distance also fitted without other folds, for when the pair is a
    standardisation reference of a pair from those folds."""
    same_map = obs["map"].to_numpy()
    a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
    if MAX_PAIRS is not None:  # all-maps mode: the same loop, in processes, cached
        out = _tick_columns_parallel(obs, tick, a, b)
    else:
        out = {g: np.full(len(pairs), np.nan) for g in TICK_GROUPS}
        for k, (i, j) in enumerate(zip(a, b, strict=True)):
            for g in TICK_GROUPS:
                out[g][k] = tick_distance(g, tick[i], tick[j], same_map[i] == same_map[j])
    own = [frozenset(x) for x in np.c_[fold[a], fold[b]].tolist()]
    baseline = {BASELINE: np.full(len(pairs), np.nan)}
    folds = np.unique(fold).tolist()
    for size in range(1, len(folds)):  # leave at least one fold to fit on
        for excluded in map(frozenset, itertools.combinations(folds, size)):
            train = ~np.isin(fold, list(excluded))
            exact = np.array([o == excluded for o in own], bool)
            wider = np.array([o < excluded for o in own], bool)
            if exact.any():
                baseline[BASELINE][exact] = base.distances(a[exact], b[exact], train)
            if wider.any():
                column = baseline[held_out(excluded)] = np.full(len(pairs), np.nan)
                column[wider] = base.distances(a[wider], b[wider], train)
    return pd.DataFrame({BASELINE: baseline.pop(BASELINE), **out, **baseline}, index=pairs.index)


_SHARED: dict = {}


def _tick_chunk(bounds: tuple[int, int]) -> dict[str, np.ndarray]:
    tick, same_map, a, b = (_SHARED[k] for k in ("tick", "same_map", "a", "b"))
    lo, hi = bounds
    out = {g: np.full(hi - lo, np.nan) for g in TICK_GROUPS}
    for k, (i, j) in enumerate(zip(a[lo:hi], b[lo:hi], strict=True)):
        for g in TICK_GROUPS:
            out[g][k] = tick_distance(g, tick[i], tick[j], same_map[i] == same_map[j])
    return out


PAIR_CACHE = "pairs_v2"  # v1 was keyed on map and player only, so changed vectors reused old distances


def _canonical(value, digest) -> None:
    """Feeds one tick vector (arrays, lists, numbers, dicts of them) to digest, the same way every run."""
    if isinstance(value, dict):
        digest.update(b"{")
        for key in sorted(value, key=repr):
            digest.update(repr(key).encode())
            _canonical(value[key], digest)
        digest.update(b"}")
    elif isinstance(value, (list, tuple)) and any(isinstance(v, (dict, list, tuple, np.ndarray)) for v in value):
        digest.update(b"[")
        for v in value:
            _canonical(v, digest)
        digest.update(b"]")
    else:
        array = np.ascontiguousarray(np.asarray(value, dtype=float))
        digest.update(repr(array.shape).encode())
        digest.update(array.tobytes())


def _observation_digest(vectors: dict, map_name) -> str:
    digest = hashlib.sha256(repr(map_name).encode())
    for group in TICK_GROUPS:
        digest.update(group.encode())
        _canonical(vectors[group], digest)
    return digest.hexdigest()


def pair_cache_key(obs: pd.DataFrame, tick: list[dict], a: np.ndarray, b: np.ndarray) -> str:
    """The pair cache's file name: the cache version, the groups, and for each side of each pair its map,
    player, map assignment and tick vectors, so a changed input never reuses an old distance."""
    maps, demos, players = obs["map"].to_numpy(), obs["demo"].to_numpy(), obs["player"].astype(str).to_numpy()
    used = np.unique(np.r_[a, b]).tolist()
    side = {i: f"{demos[i]}|{players[i]}|{_observation_digest(tick[i], maps[i])}" for i in used}
    digest = hashlib.sha256(f"{PAIR_CACHE}\n{TICK_GROUPS!r}\n".encode())
    for part in (a, b):
        digest.update("\n".join(side[i] for i in part.tolist()).encode())
        digest.update(b"\0")
    return digest.hexdigest()


def _tick_columns_parallel(obs: pd.DataFrame, tick: list[dict], a: np.ndarray, b: np.ndarray) -> dict:
    """group_distances()'s tick loop over WORKERS forked processes, cached on pair_cache_key()."""
    a, b = np.asarray(a, dtype=int), np.asarray(b, dtype=int)  # an empty test can come as object
    path = CACHE / PAIR_CACHE / f"{pair_cache_key(obs, tick, a, b)}.pkl"
    if path.exists():
        return pickle.loads(path.read_bytes())
    _SHARED.update(tick=tick, same_map=obs["map"].to_numpy(), a=a, b=b)
    edges = np.linspace(0, len(a), WORKERS * 8 + 1).astype(int)
    # the scripts load this file with spec_from_file_location, so its module may not be importable by name:
    # the workers find _tick_chunk through a stand-in module under that name, only while the pool runs
    previous = sys.modules.get(__name__)
    stand_in = types.ModuleType(__name__)
    stand_in._tick_chunk = _tick_chunk
    sys.modules[__name__] = stand_in
    try:
        with ProcessPoolExecutor(WORKERS, mp_context=multiprocessing.get_context("fork")) as pool:
            parts = list(pool.map(_tick_chunk, zip(edges[:-1], edges[1:], strict=True)))
    finally:
        if previous is None:
            del sys.modules[__name__]
        else:
            sys.modules[__name__] = previous
        _SHARED.clear()
    out = {g: np.concatenate([p[g] for p in parts]) if parts else np.full(0, np.nan) for g in TICK_GROUPS}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(pickle.dumps(out))
    tmp.replace(path)
    return out


def reference_distances(ref_dist: pd.DataFrame, ref_folds: np.ndarray, fa: int, fb: int) -> pd.DataFrame:
    """The reference pairs for a pair from folds (fa, fb): those whose players are all outside fa and fb,
    with their habits,buy distance fitted without fa and fb as well (their held_out() column)."""
    groups = [BASELINE, *TICK_GROUPS]
    train = ~np.isin(ref_folds, [fa, fb]).any(axis=1)
    ref = ref_dist.loc[train, groups].copy()
    columns = pd.Series([held_out((fa, fb, c, d)) for c, d in ref_folds[train].tolist()], index=ref.index)
    for column, index in columns.groupby(columns).groups.items():
        ref.loc[index, BASELINE] = ref_dist.loc[index, column]
    return ref


def standardised(dist: pd.DataFrame, pairs: pd.DataFrame, reference: pd.DataFrame, ref_dist: pd.DataFrame,
                 fold: np.ndarray) -> pd.DataFrame:
    """Each group's distance in units of its mean / std over the reference pairs whose players are all
    outside the folds of the pair's two players (identity-disjoint, reference_distances())."""
    groups = [BASELINE, *TICK_GROUPS]
    ref_folds = np.c_[fold[reference["a"]], fold[reference["b"]]]
    out = pd.DataFrame(np.nan, index=dist.index, columns=groups)
    pair_folds = np.c_[fold[pairs["a"]], fold[pairs["b"]]]
    for fa, fb in {tuple(sorted(x)) for x in pair_folds.tolist()}:
        rows = (np.sort(pair_folds, axis=1) == [fa, fb]).all(axis=1)
        ref = reference_distances(ref_dist, ref_folds, fa, fb)
        mean, std = ref.mean(), ref.std()
        out.loc[rows] = ((dist.loc[rows, groups] - mean) / std).to_numpy()
    return out


def set_distance(z: pd.DataFrame, groups: list[str]) -> np.ndarray:
    """Mean of the standardised groups available for each pair (NaN if none)."""
    return z[groups].mean(axis=1, skipna=True).to_numpy()


class Ranked:
    """Copied from feature/benchmark ml/metrics.py: pairs sorted once, weighted AUC / detect@5% per pass."""

    def __init__(self, similarity: np.ndarray, same: np.ndarray):
        self.order = np.argsort(-similarity, kind="stable")
        self.similarity, self.same = similarity[self.order], same[self.order]
        self.starts = np.flatnonzero(np.r_[True, self.similarity[1:] != self.similarity[:-1]])

    def metrics(self, weights: np.ndarray) -> tuple[float, float]:
        if not len(self.order):
            return np.nan, np.nan
        w = weights[self.order]
        positive = np.add.reduceat(w * self.same, self.starts)
        negative = np.add.reduceat(w * ~self.same, self.starts)
        p, n = positive.sum(), negative.sum()
        if p == 0 or n == 0:
            return np.nan, np.nan
        tp = np.cumsum(positive)
        area = (negative * (tp - positive / 2)).sum() / (p * n)
        return area, self.detection(w, n)

    def detection(self, w: np.ndarray, negatives: float) -> float:
        genuine = w[self.same] > 0
        distance, count = -self.similarity[self.same][genuine], np.cumsum(w[self.same][genuine])
        position = (count[-1] - 1) * (1 - FALSE_ALARMS)
        low = int(position)
        at = np.minimum(np.searchsorted(count, [low, low + 1], side="right"), len(count) - 1)
        threshold = distance[at[0]] + (position - low) * (distance[at[1]] - distance[at[0]])
        return w[~self.same & (-self.similarity > threshold)].sum() / negatives


def replicates(distance: np.ndarray, keep: np.ndarray, *, same: np.ndarray, pa: np.ndarray,
               pb: np.ndarray, draws: np.ndarray) -> tuple[tuple[float, float], np.ndarray]:
    """Point (AUC, detect@5%) and one row per bootstrap draw (NaN when a draw has no positive), with the
    identity weighting of feature/benchmark ml/zhang.py measure(): a positive weighs m[a], a negative
    m[a] * m[b], negatives rescaled to the sample's ratio."""
    d, s, a, b = distance[keep], same[keep], pa[keep], pb[keep]
    ranked = Ranked(-d, s)
    ratio = (~s).sum() / max(s.sum(), 1)
    reps = np.full((len(draws), 2), np.nan)
    for r, m in enumerate(draws):
        w = m[a] * np.where(s, 1.0, m[b])
        neg = w[~s].sum()
        if neg > 0 and w[s].sum() > 0:
            w[~s] *= ratio * w[s].sum() / neg
            reps[r] = ranked.metrics(w)
    return ranked.metrics(np.ones(len(d))), reps


def _interval(reps: np.ndarray) -> np.ndarray:
    """A missing metric has no interval when no bootstrap draw can estimate it."""
    valid = np.isfinite(reps).any(axis=0)
    bounds = np.full((2, reps.shape[1]), np.nan)
    if valid.any():
        bounds[:, valid] = np.nanpercentile(reps[:, valid], [2.5, 97.5], axis=0)
    return bounds


def measure(distance: np.ndarray, *, same: np.ndarray, pa: np.ndarray, pb: np.ndarray,
            draws: np.ndarray) -> dict:
    """AUC and detect@5% with 95% identity-bootstrap intervals, on the pairs where `distance` exists."""
    keep = np.isfinite(distance)
    point, reps = replicates(distance, keep, same=same, pa=pa, pb=pb, draws=draws)
    lo, hi = _interval(reps)
    s, a = same[keep], pa[keep]
    return {"auc": point[0], "auc_lo": lo[0], "auc_hi": hi[0], "detect": point[1], "detect_lo": lo[1],
            "detect_hi": hi[1], "pos": int(s.sum()), "neg": int((~s).sum()),
            "pos_players": len(np.unique(a[s])), "players": len(np.unique(np.r_[a, pb[keep]]))}


def paired(distance: np.ndarray, reference: np.ndarray, *, same: np.ndarray, pa: np.ndarray,
           pb: np.ndarray, draws: np.ndarray) -> dict:
    """Difference (set minus reference) in AUC and detect@5% on the pairs both score, with its 95%
    interval from the same bootstrap draws: overlapping marginal intervals can hide a consistent gain."""
    keep = np.isfinite(distance) & np.isfinite(reference)
    p1, r1 = replicates(distance, keep, same=same, pa=pa, pb=pb, draws=draws)
    p0, r0 = replicates(reference, keep, same=same, pa=pa, pb=pb, draws=draws)
    lo, hi = _interval(r1 - r0)
    return {"d_auc": p1[0] - p0[0], "d_auc_lo": lo[0], "d_auc_hi": hi[0],
            "d_detect": p1[1] - p0[1], "d_detect_lo": lo[1], "d_detect_hi": hi[1]}


def transfer_ranks(pairs: pd.DataFrame, distance: np.ndarray, obs: pd.DataFrame) -> pd.DataFrame:
    """Rank of the true player (1 = closest) among all candidates, per query map: a candidate's distance
    is the mean of the pair distances from the query to its maps (undefined pairs skipped). Rank counts only
    the candidates strictly closer, so a tie for first is rank 1 as well: tied is the number of other
    candidates at exactly the true player's distance (rank 1 with tied 0 is a unique first place)."""
    frame = pairs.assign(d=distance, candidate=obs["player"].to_numpy()[pairs["b"]]).dropna(subset=["d"])
    rows = []
    for (name, q), g in frame.groupby(["transfer", "a"]):
        per = g.groupby("candidate")["d"].mean()
        truth = obs["player"].iloc[q]
        if truth not in per.index:
            continue
        rows.append({"player": name, "query": obs["demo"].iloc[q].split("__")[1],
                     "rank": int((per < per[truth]).sum() + 1), "tied": int((per == per[truth]).sum() - 1),
                     "candidates": len(per)})
    return pd.DataFrame(rows)


def main(resamples: int, *, ticks: Path = TICKS, fingerprints: Path = FINGERPRINTS, cache: Path = CACHE,
         out: Path = OUT, transfers: dict = TRANSFERS) -> None:
    obs, features, tick = load_observations(ticks, fingerprints, cache)
    ids, player = np.unique(obs["player"], return_inverse=True)
    fold_of = np.random.default_rng([SEED, 1]).permutation(len(ids)) % FOLDS
    fold = fold_of[player]
    base = Baseline(features, player)
    rng = np.random.default_rng(SEED)
    draws = rng.multinomial(len(ids), np.full(len(ids), 1 / len(ids)), resamples).astype(float)
    print(f"{len(obs)} observations, {len(ids)} players, {obs['demo'].nunique()} maps, "
          f"{obs.groupby('player').size().value_counts().sort_index().to_dict()} (maps per player: players)")

    tests = {"all": sample_pairs(obs, rng, cross_match=False),
             "cross-match": sample_pairs(obs, rng, cross_match=True),
             "transfer": transfer_pairs(obs, transfers)}
    if tests["transfer"].empty:  # no team change inside these matches
        del tests["transfer"]
    raw = {name: group_distances(p, obs, tick, base, fold) for name, p in tests.items()}
    results, ranks, groups = [], [], []
    for name, pairs in tests.items():
        # standardisation reference: the test's own pairs, except for transfer (its pairs all involve the
        # 4 query players): the 'all' pairs.
        ref = "all" if name == "transfer" else name
        z = standardised(raw[name], pairs, tests[ref], raw[ref], fold)
        a, b, same = (pairs[c].to_numpy() for c in ("a", "b", "same"))
        on = {"same": same, "pa": player[a], "pb": player[b], "draws": draws}
        reference = raw[name][BASELINE].to_numpy()
        for label, members in FEATURE_SETS.items():
            distance = set_distance(z, members) if len(members) > 1 else raw[name][members[0]].to_numpy()
            delta = {} if label == BASELINE else paired(distance, reference, **on)
            results.append({"test": name, "features": label, **measure(distance, **on), **delta})
            if name == "transfer":
                ranks.append(transfer_ranks(pairs, distance, obs).assign(features=label))
        # the baseline on the pairs where routes exist (same map), to read the routes row fairly
        routes_ok = raw[name]["routes"].notna().to_numpy()
        for label in (BASELINE, "routes"):
            distance = np.where(routes_ok, raw[name][label].to_numpy(), np.nan)
            results.append({"test": name, "features": f"{label} [same-map pairs]",
                            **measure(distance, **on)})
        groups.append(raw[name].assign(test=name, same=same, same_match=(obs["match"].to_numpy()[a]
                                                                          == obs["match"].to_numpy()[b])))
    table = pd.DataFrame(results)
    rank_table = pd.concat(ranks, ignore_index=True) if ranks else pd.DataFrame(
        columns=["player", "query", "rank", "tied", "candidates", "features"])
    out.mkdir(parents=True, exist_ok=True)
    table.round(4).to_csv(out / "results.csv", index=False)
    rank_table.to_csv(out / "transfer_ranks.csv", index=False)
    pd.concat(groups).to_pickle(cache / "pair_distances.pkl")  # per-pair data stays in data/

    show = table.assign(
        AUC=lambda t: t.apply(lambda r: f"{r.auc:.3f} ({r.auc_lo:.3f}-{r.auc_hi:.3f})", axis=1),
        detect=lambda t: t.apply(lambda r: f"{r.detect:.0%} ({r.detect_lo:.0%}-{r.detect_hi:.0%})", axis=1))
    print(show.pivot(index="features", columns="test", values="AUC").reindex(
        [*FEATURE_SETS, f"{BASELINE} [same-map pairs]", "routes [same-map pairs]"]).to_string())
    print(show.pivot(index="features", columns="test", values="detect").reindex(
        [*FEATURE_SETS, f"{BASELINE} [same-map pairs]", "routes [same-map pairs]"]).to_string())
    print(table.groupby("test")[["pos", "neg", "pos_players", "players"]].max().to_string())
    print(table.dropna(subset=["d_auc"]).assign(
        delta=lambda t: t.apply(lambda r: f"AUC {r.d_auc:+.3f} ({r.d_auc_lo:+.3f} to {r.d_auc_hi:+.3f}), "
                                f"detect {r.d_detect:+.0%} ({r.d_detect_lo:+.0%} to {r.d_detect_hi:+.0%})",
                                axis=1)).pivot(index="features", columns="test", values="delta").to_string())
    print(table[table["features"].str.contains("routes")][["test", "features", "pos", "neg", "pos_players"]]
          .to_string(index=False))
    if rank_table.empty:
        return
    summary = rank_table.groupby(["features", "player"])["rank"].mean().unstack()
    summary["mean rank"] = rank_table.groupby("features")["rank"].mean()
    summary["candidates"] = rank_table.groupby("features")["candidates"].median()
    first = rank_table["rank"] == 1
    summary["first, unique"] = (first & (rank_table["tied"] == 0)).groupby(rank_table["features"]).sum()
    summary["first, shared"] = (first & (rank_table["tied"] > 0)).groupby(rank_table["features"]).sum()
    print(summary.reindex(list(FEATURE_SETS)).round(1).to_string())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Tick features vs habits,buy on the extracted maps.")
    cli.add_argument("--resamples", type=int, default=RESAMPLES)
    cli.add_argument("--ticks", type=Path, default=TICKS, help="tick tables, <match>/<map_game>/")
    cli.add_argument("--fingerprints", type=Path, default=FINGERPRINTS, help="habits,buy CSVs")
    cli.add_argument("--cache", type=Path, default=CACHE, help="per-map vectors and scored pairs")
    cli.add_argument("--out", type=Path, default=OUT, help="results.csv and transfer_ranks.csv")
    cli.add_argument("--transfers", type=Path, help="JSON {name: [before prefix, after prefix]}")
    args = cli.parse_args()
    moves = {k: tuple(v) for k, v in json.loads(args.transfers.read_text()).items()} \
        if args.transfers else TRANSFERS
    main(args.resamples, ticks=args.ticks, fingerprints=args.fingerprints, cache=args.cache, out=args.out,
         transfers=moves)
