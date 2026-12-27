# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5"]
# ///
"""Level-1 evaluation on data/fingerprints/ — the proof test of ADR 0012, comparable to Zhang 2026.

Every test is a set of *trials*: a held-out map of a player is compared to every candidate profile
(profile = mean and spread of a player's per-map fingerprints). Tests only differ in which maps may
build the profiles — never maps from the same match as the query (same day, same config).

Main criterion = VERIFICATION, the product question (ADR 0007 / 0012): was this map played by the
account's owner? Genuine = query vs its own player's profile, impostor = query vs anyone else's.
  detect@5%FA      impostors flagged when only 5% of the real player's maps raise a false alarm
  AUC / EER        genuine vs impostor distances (Zhang's metric)
Secondary: identification top-1 / top-3 among all players (1:N — who is it, ADR 0013).
Every rate comes with its 95% interval (bootstrap over players, see metrics.py).

Scores (--score):
  euclid           distance to the player's mean map, one scale for everyone
  own              deviation from the player's OWN distribution (ADR 0012 level 1): every feature gap in
                   units of that player's usual spread, pulled toward the average spread when he has few maps,
                   and capped at 3 of his standard deviations per feature

Rows:
  all maps               leave-one-match-out: profile from every other match, past or future
  past: …                the prior art's protocol — every profile built only from maps played BEFORE the
                         query (a real client only has the past):
    all maps             every earlier map
    whole match          same, one decision per query match (distances averaged over its 2–3 maps)
    N matches in a row   one decision on N consecutive matches of the same player — a friend who plays
                         N matches on the account (distances averaged over them; a candidate counts only
                         with a distance in every match, column "full coverage" = share that does)
    last K maps          history of K maps, Zhang's "history@K"                        (cold start)
    N–M days before      only maps played N to M days before the query                  (time drift)
  cross-event            profile from other tournaments only                            (patch / weeks)
  cross-team             profile from the player's old team, query with his new one     (person vs team)

Flags (off by default: without them the output above is unchanged):
  --context-k K   per-map profiles: a query on map m is compared to each candidate's map-m profile, his
                  global one pulled toward his maps on m with w = n / (n + K). K = a number, inf, or
                  buhlmann (one K per feature, measured on the profile data). inf = the global profile.
  --strict        no leak: the query's match leaves EVERY candidate's profile, and z-scoring and the
                  shrinkage prior are measured without it (past_trials already works this way)
  --map-centred   with --strict: every feature minus its population average on that map, measured on the
                  profile data only (also applies to the chronological rows)

Usage: uv run ml/evaluate.py [vectors] [--score own] [--context-k K] [--strict] [--map-centred]
       e.g. habits | habits,buy   (default: habits,buy)
"""
import argparse
import itertools
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from metrics import Trial, report, summary

FINGERPRINTS = Path("data/fingerprints")
HISTORY_SIZES = [1, 3, 5, 10]  # "last K maps" rows
STREAKS = [2, 3, 5]  # "N matches in a row" rows
COVERAGE = "full coverage"  # their column: share of candidates with a distance in every match of the run
TIME_GAPS = {"1–7": (1, 7), "8–30": (8, 30), "31–90": (31, 90), "> 90": (91, 10_000)}  # days before the query
ENROLMENT_DRAWS = 20  # random enrolment sets per query and size (effects.py)
DEFAULT_VECTORS = ["habits", "buy"]
SCORINGS = ["euclid", "own"]
DEFAULT_SCORING = "own"
PRIOR_MAPS = 10  # shrinkage: the average within-player spread weighs as much as 10 of the player's own maps
GAP_CAP = 9.0  # one feature counts at most 3 of the player's own standard deviations (squared): a few
# features jumping after a real context change (transfer) must not decide alone — tuned 2026-09-30

# own_rows(player, map_game) -> mask of the rows allowed in the true player's profile, or None to skip
OwnRows = Callable[[str, str], np.ndarray | None]
# pick(query day) -> the maps every profile may use for that query (chronological protocol)
Pick = Callable[[np.datetime64], pd.DataFrame]
# map name -> every candidate's cell on that map: mean, shrunk variance, number of maps
Cells = dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]


@dataclass(frozen=True)
class Context:
    """Per-map profiles (--context-k). k: one number, one per feature (Series), or a function measuring
    one per feature on the raw profile data (buhlmann_k)."""
    k: float | pd.Series | Callable[[pd.DataFrame], pd.Series]

    def per_feature(self, rows: pd.DataFrame, columns: pd.Index) -> np.ndarray:
        """k of every feature in `columns`; `rows` = the raw profile data a function k measures it on."""
        k = self.k(rows) if callable(self.k) else self.k
        return k.reindex(columns).to_numpy() if isinstance(k, pd.Series) else np.full(len(columns), float(k))


def load_fingerprints(vectors: list[str]) -> tuple[pd.DataFrame, pd.Series, pd.DataFrame]:
    """Per-map features of the chosen vectors, indexed by (player, map_game), the match of each map,
    and each row's player name, (normalised) team and day played. Demo parts of a map (-p1/-p2) are averaged.
    map_game is made unique as '<match>/<demo name>': the same teams can replay the same map later on."""
    raw = pd.concat([pd.read_csv(f, dtype={"player": str}) for f in sorted(FINGERPRINTS.glob("*.csv"))])
    raw["map_game"] = raw["match"] + "/" + raw["map_game"]
    columns = [c for c in raw.columns if c.split(".")[0] in vectors]
    per_map = raw.groupby(["player", "map_game"])[columns].mean().dropna(how="all")
    match_of = raw.drop_duplicates("map_game").set_index("map_game")["match"]
    who = raw.groupby(["player", "map_game"])[["name", "team", "played_on"]].first().reindex(per_map.index)
    return per_map, match_of, who.assign(team=merge_rebrands(who))


def merge_rebrands(who: pd.DataFrame) -> pd.Series:
    """One team key per roster: names sharing >= 3 players are the same team ('Team Spirit' / 'Spirit',
    rebrand 'Sharks' → 'DENDELE'). A core of 3 moving together to a new org also counts as the same team."""
    rosters = who.groupby("team").apply(lambda rows: set(rows.index.get_level_values(0)))
    key = {team: team for team in rosters.index}
    for a, b in itertools.combinations(rosters.index, 2):
        if len(rosters[a] & rosters[b]) >= 3:
            key[b] = key[a]
    return who["team"].map(key)


def standardise(features: pd.DataFrame) -> pd.DataFrame:
    """z-score each feature; constant features dropped, missing values set to the average (0)."""
    z = (features - features.mean()) / features.std()
    return z.dropna(axis=1, how="all").fillna(0)


def discriminability(z: pd.DataFrame) -> pd.Series:
    """Variance between players / variance within a player, per feature (> 1 = separates people)."""
    per_player = z.groupby(level=0)
    return (per_player.mean().var() / per_player.var().mean()).sort_values(ascending=False)


def event_of(match: str) -> str:
    """Tournament of a match folder: 'iem-cologne-major-2026-vitality-vs-…' → 'iem-cologne-major-2026'."""
    found = re.match(r"^(.*?-20\d\d)-", match)
    return found.group(1) if found else match


def shrink(variance: np.ndarray, maps: np.ndarray, prior: np.ndarray) -> np.ndarray:
    """(players, features) variances pulled toward `prior`, the average within-player variance:
    a player's own variance weighs (maps - 1), the prior PRIOR_MAPS — one map = the prior alone."""
    weight = ((maps - 1) / (maps - 1 + PRIOR_MAPS))[:, None]
    return np.nan_to_num(variance) * weight + prior * (1 - weight)


def profiles(z: pd.DataFrame, prior: np.ndarray) -> tuple[pd.DataFrame, np.ndarray]:
    """Every player's profile from all his maps: mean map and shrunk variance per feature."""
    groups = z.groupby(level=0)
    return groups.mean(), shrink(groups.var().to_numpy(), groups.size().to_numpy(), prior)


def score(means: np.ndarray, variances: np.ndarray, query: np.ndarray, scoring: str) -> np.ndarray:
    """Distance from a query map to every profile: plain euclidean, or in each player's own spread
    (every feature's squared gap capped at GAP_CAP)."""
    gaps = (means - query) ** 2
    if scoring == "own":
        gaps = np.minimum(gaps / variances, GAP_CAP)
    return np.sqrt(gaps.sum(axis=1))


def map_names(index: pd.MultiIndex) -> np.ndarray:
    """Map of each (player, map_game) row: '<match>/vitality-vs-mouz-m2-dust2' → 'dust2'."""
    return index.get_level_values(1).str.rsplit("-", n=1).str[-1].to_numpy()


def map_centred(features: pd.DataFrame, profile: np.ndarray) -> pd.DataFrame:
    """Every row minus the average of its map over the `profile` rows only. A map (or feature) those rows
    never saw falls back on their overall average."""
    maps = map_names(features.index)
    rows = features[profile]
    means = rows.groupby(maps[profile]).mean().reindex(maps).fillna(rows.mean())
    return features - means.to_numpy()


def map_cells(z: pd.DataFrame, players: pd.Index, prior: np.ndarray) -> Cells:
    """Every player's (player, map) cell: mean of his maps there, and their variance through shrink()."""
    groups = z.groupby([z.index.get_level_values(0), map_names(z.index)])
    mean, var, size = groups.mean(), groups.var(), groups.size()
    cells = {}
    for name in size.index.get_level_values(1).unique():
        n = size.xs(name, level=1).reindex(players, fill_value=0).to_numpy()
        spread = var.xs(name, level=1).reindex(players).to_numpy()
        cells[name] = (mean.xs(name, level=1).reindex(players).fillna(0).to_numpy(),
                       shrink(spread, np.maximum(n, 1), prior), n)
    return cells


def own_cell(cells: Cells, name: str, i: int, mine: np.ndarray, prior: np.ndarray) -> tuple:
    """The cell of map `name`, with player row i rebuilt from only `mine` (his allowed maps on it)."""
    shape = (len(next(iter(cells.values()))[2]), mine.shape[1])
    empty = (np.zeros(shape), np.ones(shape), np.zeros(shape[0], dtype=int))
    mean, var, n = (c.copy() for c in cells.get(name, empty))
    n[i] = len(mine)
    if len(mine):
        spread = mine.var(axis=0, ddof=1) if len(mine) > 1 else np.full(mine.shape[1], np.nan)
        mean[i], var[i] = mine.mean(axis=0), shrink(spread[None, :], np.array([len(mine)]), prior)[0]
    return mean, var, n


def with_context(means: np.ndarray, variances: np.ndarray, cell: tuple | None,
                 k: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Profiles for one map: global mean and variance blended with the cell, w = n / (n + k).
    No cell (w = 0), or k = inf: the global profile, untouched."""
    if cell is None:
        return means, variances
    cell_mean, cell_var, n = cell
    n = n[:, None].astype(float)
    w = np.divide(n, n + k, out=np.zeros(means.shape), where=(n > 0) & np.isfinite(k))
    return w * cell_mean + (1 - w) * means, w * cell_var + (1 - w) * variances


def buhlmann_k(rows: pd.DataFrame) -> pd.Series:
    """Bühlmann credibility per feature on raw per-map rows: k = within-cell / between-cell variance over
    (player, map) cells; inf when the map adds nothing. Scale-free, so raw values do (missing ones
    skipped)."""
    players, maps, ks = rows.index.get_level_values(0), map_names(rows.index), {}
    for feature in rows.columns:
        d = pd.DataFrame({"p": players, "m": maps, "x": rows[feature].to_numpy()}).dropna()
        d = d[d.groupby("p")["x"].transform("size") >= 2]
        cells = d.groupby(["p", "m"])["x"].agg(["mean", "var", "size"]).reset_index()
        repeated = cells[cells["size"] >= 2]
        if repeated.empty:
            ks[feature] = np.inf
            continue
        within = np.average(repeated["var"], weights=repeated["size"] - 1)
        gaps = cells["mean"] - cells["p"].map(d.groupby("p")["x"].mean())
        between = np.average(gaps ** 2 - within / cells["size"], weights=cells["size"])
        ks[feature] = within / between if between > 0 else np.inf
    return pd.Series(ks)


def buhlmann_straub_k(rows: pd.DataFrame) -> pd.Series:
    """Exact Bühlmann-Straub moments. buhlmann_k subtracts s²/n from the cell gaps, but a cell belongs to
    the player mean it is compared with: E[Σ n·gap²] = (C-1)·s² + b·(N - Σn²/N) per player."""
    players, maps, ks = rows.index.get_level_values(0), map_names(rows.index), {}
    for feature in rows.columns:
        d = pd.DataFrame({"p": players, "m": maps, "x": rows[feature].to_numpy()}).dropna()
        cells = d.groupby(["p", "m"])["x"].agg(["mean", "var", "size"]).reset_index()
        repeated = cells[cells["size"] >= 2]
        if repeated.empty:
            ks[feature] = np.inf
            continue
        within = np.average(repeated["var"], weights=repeated["size"] - 1)
        gaps = cells["mean"] - cells["p"].map(d.groupby("p")["x"].mean())
        per_player = cells.assign(ssb=cells["size"] * gaps ** 2, n2=cells["size"] ** 2).groupby("p").agg(
            ssb=("ssb", "sum"), c=("size", "size"), n=("size", "sum"), n2=("n2", "sum"))
        between = ((per_player["ssb"].sum() - within * (per_player["c"] - 1).sum())
                   / (per_player["n"] - per_player["n2"] / per_player["n"]).sum())
        ks[feature] = within / between if between > 0 else np.inf
    return pd.Series(ks)


def trials(z: pd.DataFrame, own_rows: OwnRows, scoring: str = DEFAULT_SCORING,
           context: Context | None = None, raw: pd.DataFrame | None = None) -> list[Trial]:
    """For each query map: (true player, distance from the map to every candidate profile).
    Other candidates' profiles use all their maps; the true player's uses only `own_rows`.
    Each distance Series is named after its query map_game.
    With a `context`, every candidate is judged on his profile for the query's map (`raw` = unscaled
    features, for a buhlmann k)."""
    prior = z.groupby(level=0).var().mean().to_numpy()
    means, variances = profiles(z, prior)
    row_of = {player: i for i, player in enumerate(means.index)}
    maps = z.to_numpy()
    if context:
        cells, map_at = map_cells(z, means.index, prior), map_names(z.index)
        k = context.per_feature(z if raw is None else raw, z.columns)
    results = []
    for q, (player, map_game) in enumerate(z.index):
        own = own_rows(player, map_game)
        if own is None or not own.any():
            continue
        m, v = own_profile(means.to_numpy(), variances, row_of[player], maps[own], prior)
        if context:
            mine = maps[own & (map_at == map_at[q])]
            m, v = with_context(m, v, own_cell(cells, map_at[q], row_of[player], mine, prior), k)
        distances = score(m, v, maps[q], scoring)
        results.append((player, pd.Series(distances, index=means.index, name=map_game)))
    return results


def held_out_trials(features: pd.DataFrame, match_of: pd.Series, own_rows: OwnRows,
                    scoring: str = DEFAULT_SCORING, context: Context | None = None, *,
                    centred: bool = False) -> list[Trial]:
    """trials() without leaks, on raw features (--strict): for each query match, every candidate's profile,
    the z-scoring and the prior come from maps outside that match. `own_rows` masks refer to `features`.
    A candidate with no map left has no profile for that query. `centred`: map_centred() in each fold."""
    matches = features.index.get_level_values(1).map(match_of).to_numpy()
    map_at = map_names(features.index)
    results = []
    for match in pd.unique(matches):
        outside = matches != match
        rows = map_centred(features, outside) if centred else features
        standard = past_standard(rows[outside])
        if standard is None:
            continue
        mean, std, prior = standard
        z = ((rows[mean.index] - mean) / std).fillna(0)
        means, variances = profiles(z[outside], prior)
        row_of = {player: i for i, player in enumerate(means.index)}
        maps = z.to_numpy()
        if context:
            cells = map_cells(z[outside], means.index, prior)
            k = context.per_feature(rows[outside], mean.index)
        for q in np.flatnonzero(~outside):
            player, map_game = z.index[q]
            own = own_rows(player, map_game)
            if own is None or not (own := own & outside).any():
                continue
            m, v = own_profile(means.to_numpy(), variances, row_of[player], maps[own], prior)
            if context:
                mine = maps[own & (map_at == map_at[q])]
                m, v = with_context(m, v, own_cell(cells, map_at[q], row_of[player], mine, prior), k)
            distances = score(m, v, maps[q], scoring)
            results.append((player, pd.Series(distances, index=means.index, name=map_game)))
    return results


def own_profile(means: np.ndarray, variances: np.ndarray, i: int, mine: np.ndarray,
                prior: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Copies of every profile where player row i is rebuilt from only `mine` (his allowed maps)."""
    means, variances = means.copy(), variances.copy()
    means[i] = mine.mean(axis=0)
    spread = mine.var(axis=0, ddof=1) if len(mine) > 1 else np.full(mine.shape[1], np.nan)
    variances[i] = shrink(spread[None, :], np.array([len(mine)]), prior)[0]
    return means, variances


def other_matches(z: pd.DataFrame, match_of: pd.Series) -> OwnRows:
    """Profile from every map of the player outside the query's match (players with ≥ 2 matches)."""
    players, matches = z.index.get_level_values(0), z.index.get_level_values(1).map(match_of)
    return lambda player, map_game: (players == player) & (matches != match_of[map_game])


def k_random_maps(z: pd.DataFrame, allowed: OwnRows, k: int, rng: np.random.Generator) -> OwnRows:
    """Profile from K random maps among the `allowed` ones (e.g. other_matches); skip if fewer than K."""
    def own(player: str, map_game: str) -> np.ndarray | None:
        pool = allowed(player, map_game)
        candidates = np.flatnonzero(pool) if pool is not None else []
        if len(candidates) < k:
            return None
        chosen = np.zeros(len(z), dtype=bool)
        chosen[rng.choice(candidates, size=k, replace=False)] = True
        return chosen
    return own


def k_map_trials(z: pd.DataFrame, allowed: OwnRows, k: int, rng: np.random.Generator,
                 scoring: str = DEFAULT_SCORING) -> list:
    """ENROLMENT_DRAWS random K-map profiles per query (among the `allowed` maps), all trials pooled."""
    return [t for _ in range(ENROLMENT_DRAWS) for t in trials(z, k_random_maps(z, allowed, k, rng), scoring)]


def other_event(z: pd.DataFrame, match_of: pd.Series) -> OwnRows:
    """Profile from the player's maps of the OTHER tournaments only (patch / weeks apart)."""
    players = z.index.get_level_values(0)
    events = z.index.get_level_values(1).map(match_of).map(event_of)
    return lambda player, map_game: (players == player) & (events != event_of(match_of[map_game]))


def other_team(z: pd.DataFrame, who: pd.DataFrame) -> OwnRows:
    """Profile from the player's maps with ANOTHER team only (transfers): person vs team effect."""
    players, teams = z.index.get_level_values(0), who["team"].to_numpy()
    team_at = who["team"].to_dict()
    return lambda player, map_game: (players == player) & (teams != team_at[(player, map_game)])


Standard = tuple[pd.Series, pd.Series, np.ndarray]  # feature means, stds, average within-player variance


def past_standard(past: pd.DataFrame) -> Standard | None:
    """z-scoring and shrinkage prior measured on past maps only; features without spread so far are
    dropped. None while no player has two past maps (nothing to measure a spread from)."""
    mean, std = past.mean(), past.std()
    usable = std > 0
    z = ((past.loc[:, usable] - mean[usable]) / std[usable]).fillna(0)
    prior = z.groupby(level=0).var().mean()
    kept = prior[prior > 0].index
    if kept.empty:
        return None
    return mean[kept], std[kept], prior[kept].to_numpy()


def past_trials(features: pd.DataFrame, days: np.ndarray, pick: Pick, scoring: str,
                context: Context | None = None, *, centred: bool = False) -> list[Trial]:
    """Chronological trials on raw features: for each query map, every profile — the true player's
    included — is built only from the maps `pick` keeps among those played before the query's day, and
    standardisation and shrinkage prior come from past maps too: nothing from the future leaks in."""
    standards: dict[np.datetime64, Standard | None] = {}
    map_at = map_names(features.index)
    day_cells: dict[np.datetime64, tuple[Cells, np.ndarray]] = {}
    day_rows: dict[np.datetime64, pd.DataFrame] = {}
    results = []
    for q, (player, map_game) in enumerate(features.index):
        day, history = days[q], pick(days[q])
        if day not in day_rows:
            day_rows[day] = map_centred(features, days < day) if centred else features
        rows = day_rows[day]
        if centred:
            history = rows.loc[history.index]
        if day not in standards:
            standards[day] = past_standard(rows[days < day])
        if standards[day] is None or player not in history.index.get_level_values(0):
            continue
        mean, std, prior = standards[day]
        z = ((history[mean.index] - mean) / std).fillna(0)
        means, variances = profiles(z, prior)
        query = ((rows.iloc[q][mean.index] - mean) / std).fillna(0).to_numpy()
        m, v = means.to_numpy(), variances
        if context:
            if day not in day_cells:
                day_cells[day] = (map_cells(z, means.index, prior),
                                  context.per_feature(rows[days < day], mean.index))
            cells, k = day_cells[day]
            m, v = with_context(m, v, cells.get(map_at[q]), k)
        distances = score(m, v, query, scoring)
        results.append((player, pd.Series(distances, index=means.index, name=map_game)))
    return results


def latest_maps(z: pd.DataFrame, days: np.ndarray, k: int) -> Pick:
    """Each player's k most recent maps before the query day; players with fewer are left out."""
    order = np.argsort(days, kind="stable")
    ordered, ordered_days = z.iloc[order], days[order]

    def pick(day: np.datetime64) -> pd.DataFrame:
        recent = ordered[ordered_days < day].groupby(level=0).tail(k)
        counts = recent.groupby(level=0).size()
        return recent[recent.index.get_level_values(0).isin(counts[counts == k].index)]
    return pick


def maps_between(z: pd.DataFrame, days: np.ndarray, lo: int, hi: int) -> Pick:
    """Every player's maps played lo to hi days before the query day."""
    def pick(day: np.datetime64) -> pd.DataFrame:
        gap = (day - days).astype(int)
        return z[(gap >= lo) & (gap <= hi)]
    return pick


def covered_mean(ds: list[pd.Series]) -> pd.Series:
    """Mean distance over several queries, only for the candidates with a distance in every one of them:
    a candidate missing from one query (no profile yet) must not be judged on the others alone."""
    return pd.concat(ds, axis=1).dropna().mean(axis=1).rename(ds[0].name)


def coverage(ds: list[pd.Series]) -> tuple[int, int]:
    """Candidates with a distance in every query, and candidates with a distance in at least one."""
    present = pd.concat(ds, axis=1).notna()
    return int(present.all(axis=1).sum()), int(present.any(axis=1).sum())


def per_match(results: list[Trial], match_of: pd.Series) -> list[Trial]:
    """One trial per (player, query match): distances averaged over the match's maps — the product
    judges a match, not a map."""
    groups: dict[tuple[str, str], list[pd.Series]] = {}
    for player, d in results:
        groups.setdefault((player, match_of[d.name]), []).append(d)
    return [(player, covered_mean(ds)) for (player, _), ds in groups.items()]


def runs(match_trials: list[Trial], days_of: dict[str, np.datetime64], n: int) -> list[tuple[str, list]]:
    """Every run of n consecutive matches of a player: (player, the n match trials' distances)."""
    by_player: dict[str, list[pd.Series]] = {}
    for player, d in sorted(match_trials, key=lambda t: days_of[t[1].name]):
        by_player.setdefault(player, []).append(d)
    return [(player, ds[i:i + n]) for player, ds in by_player.items() for i in range(len(ds) - n + 1)]


def in_a_row(match_trials: list[Trial], days_of: dict[str, np.datetime64], n: int) -> list[Trial]:
    """One trial per run of n consecutive matches of a player: distances averaged over the run.
    Impostor side: another player plays those n matches on the candidate's account."""
    return [(player, covered_mean(ds)) for player, ds in runs(match_trials, days_of, n)]


def full_coverage(match_trials: list[Trial], days_of: dict[str, np.datetime64], n: int) -> float:
    """Share of the candidates of the n-match runs (any distance in the run) that in_a_row keeps (a
    distance in every match of the run), pooled over runs."""
    counts = np.array([coverage(ds) for _, ds in runs(match_trials, days_of, n)]).reshape(-1, 2)
    return float(counts[:, 0].sum() / counts[:, 1].sum()) if counts[:, 1].sum() else np.nan


def chronological_rows(features: pd.DataFrame, days: np.ndarray, match_of: pd.Series, scoring: str,
                       context: Context | None = None, *, centred: bool = False) -> dict:
    """The prior art's protocol on our data: every row uses only maps played before the query."""
    f = features
    every_past_map = past_trials(f, days, maps_between(f, days, 1, TIME_GAPS["> 90"][1]), scoring, context,
                                 centred=centred)
    matches = per_match(every_past_map, match_of)
    rows = {"past: all maps": every_past_map, "past: whole match": matches}
    days_of = dict(zip(f.index.get_level_values(1), days, strict=True))
    covered = {}
    for n in STREAKS:
        rows[f"past: {n} matches in a row"] = in_a_row(matches, days_of, n)
        covered[f"past: {n} matches in a row"] = full_coverage(matches, days_of, n)
    for k in HISTORY_SIZES:
        rows[f"past: last {k} maps"] = past_trials(f, days, latest_maps(f, days, k), scoring, context,
                                                   centred=centred)
    for name, (lo, hi) in TIME_GAPS.items():
        rows[f"past: {name} days before"] = past_trials(f, days, maps_between(f, days, lo, hi), scoring,
                                                        context, centred=centred)
    return {name: summary(results) | ({COVERAGE: covered[name]} if name in covered else {})
            for name, results in rows.items() if results}


def transfers(who: pd.DataFrame) -> list[str]:
    """Players seen in several teams, e.g. 'Brollan: HEROIC, MOUZ'."""
    teams = who.groupby("name")["team"].unique()
    return [f"{name}: {', '.join(sorted(t))}" for name, t in teams.items() if len(t) > 1]


def main(vectors: list[str], scoring: str, context: Context | None = None, strict: bool = False,
         centred: bool = False) -> None:
    features, match_of, who = load_fingerprints(vectors)
    z = standardise(features)
    days = who["played_on"].to_numpy(dtype="datetime64[D]")
    print("Most discriminative features (between / within player variance):")
    print(discriminability(z).head(10).round(2).to_string(), "\n")
    print(f"Score: {scoring}\n")

    def run(own: OwnRows) -> list[Trial]:
        if strict:
            return held_out_trials(features.loc[:, z.columns], match_of, own, scoring, context,
                                   centred=centred)
        return trials(z, own, scoring, context, features)

    rows = {"all maps (leave-one-match-out)": summary(run(other_matches(z, match_of)))}
    rows |= chronological_rows(features.loc[:, z.columns], days, match_of, scoring, context,
                               centred=centred)
    for name, own in {"cross-event": other_event(z, match_of), "cross-team": other_team(z, who)}.items():
        results = run(own)
        if results:
            rows[name] = summary(results)
    report(rows, candidates=z.index.get_level_values(0).nunique())
    print("Transfers (cross-team row):", "; ".join(transfers(who)) or "none")


def vectors_cli(description: str) -> argparse.ArgumentParser:
    """Command line shared by the evaluation scripts: one optional comma-separated list of vectors."""
    cli = argparse.ArgumentParser(description=description)
    cli.add_argument("vectors", nargs="?", default=",".join(DEFAULT_VECTORS), type=lambda s: s.split(","),
                     help="comma-separated vectors, e.g. habits,buy,strafe (default: %(default)s)")
    return cli


if __name__ == "__main__":
    cli = vectors_cli("Level-1 proof test on data/fingerprints/: verification, identification, robustness.")
    cli.add_argument("--score", choices=SCORINGS, default=DEFAULT_SCORING, help="default: %(default)s")
    cli.add_argument("--context-k", help="per-map profiles: a number, inf or buhlmann (default: global only)")
    cli.add_argument("--strict", action="store_true", help="keep the query's match out of everything")
    cli.add_argument("--map-centred", action="store_true", help="remove each map's average (needs --strict)")
    args = cli.parse_args()
    if args.map_centred and not args.strict:
        cli.error("--map-centred needs --strict")
    k = args.context_k
    context = None if k is None else Context(buhlmann_k if k == "buhlmann" else float(k))
    main(args.vectors, args.score, context, args.strict, args.map_centred)
