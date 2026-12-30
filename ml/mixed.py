"""Benchmark rows for feature sets with count groups (issue #96), e.g. habits,buy,jump,movement,inspect.

A set is split into its z-scored vectors (habits, buy...: one group, scored as before) and its count
groups (counts.GROUPS: each a group of its own). Each group gives a distance; the set's distance is the
mean of the groups present, each standardised first. A set without a count group never comes here:
benchmark.py runs it through the old code, so its numbers do not change.

Standardisation, always on training data only:
  each group's distance is divided, after subtracting the mean, by the standard deviation of that group's
  PAIR distance over training pairs (every same-player pair and 9 different-player pairs per positive,
  zhang.sample_pairs' rule). For the z group the pair distance is zhang.pair_distance with the z-scores
  and pooled variance fitted on the same training rows. Pair distances set each group's scale; profile
  distances (a query against a profile) are put in the same units with that scale.
  - Zhang's tests: the training pairs and identities of the fold (inside fit(), next to zhang.fit_fold).
  - lomo, xteam: the maps outside the query's match. chrono: the maps played before the query's day.
A group missing for a pair (no count vector on that map, or no z row) is left out of that pair's mean.
A group with fewer than two training distances, or no spread, is left out of the whole fit.

Profiles: z group as in evaluate.py. Count groups: the summed counts of the candidate's allowed maps
(the true player's own allowed maps only, like evaluate.own_profile). Per-map configurations blend his
counts on the query's map into that sum, counts.blend, w = n / (n + k): k = 2 maps for k2, one k per
group from counts.straub_k for straub. Zhang Test B mean-LLR: LLR bins of the set's pair distance,
fitted on the fold's training pairs like zhang.fit_fold.
"""
from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd

import counts
import evaluate as ev
import zhang

Z = "z"  # the group made of the set's z-scored vectors
REFERENCE_SEED = 7  # training pairs of the lomo, xteam and chrono standardisation


# ---------- data ----------

@dataclass
class Mixed:
    """One mixed feature set on the habits,buy observations (the rows Zhang's protocol uses)."""
    features: str
    zvectors: list[str]
    groups: list[str]  # count groups
    raw: pd.DataFrame  # z-scored vectors' raw columns (no column when the set has none)
    counts: pd.DataFrame  # count columns, NaN where the map has no count vector
    match_of: pd.Series
    who: pd.DataFrame
    days: np.ndarray
    maps: np.ndarray
    has: dict[str, np.ndarray] = field(default_factory=dict)  # group -> row has that group

    @classmethod
    def load(cls, features: str, counts_dir=counts.COUNTS) -> "Mixed":
        zvectors, groups = counts.split(features.split(","))
        base, match_of, who = ev.load_fingerprints(zhang.MAIN_SET.split(","))
        index = base.index
        raw = ev.load_fingerprints(zvectors)[0].reindex(index) if zvectors else pd.DataFrame(index=index)
        table = counts.load_counts(groups, counts_dir).reindex(index)
        data = cls(features, zvectors, groups, raw, table, match_of, who,
                   who["played_on"].to_numpy(dtype="datetime64[D]"), ev.map_names(index))
        if zvectors:
            data.has[Z] = raw.notna().any(axis=1).to_numpy()
        for g in groups:
            block = counts.block(table, g)
            data.has[g] = np.isfinite(block).all(axis=1) & (np.nansum(block, axis=1) > 0)
        return data

    @property
    def names(self) -> list[str]:
        return ([Z] if self.zvectors else []) + self.groups

    @property
    def index(self) -> pd.MultiIndex:
        return self.raw.index

    def observed(self) -> np.ndarray:
        """Rows with at least one group."""
        return np.logical_or.reduce([self.has[g] for g in self.names])

    def block(self, group: str) -> np.ndarray:
        return np.nan_to_num(counts.block(self.counts, group))


# ---------- training pairs and scales ----------

def training_pairs(player: np.ndarray, demo: np.ndarray, rows: np.ndarray,
                   rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Every same-player pair of `rows` and 9 different-player pairs per positive, 25% of them from the
    same demo when there are enough (zhang.sample_pairs' rule, on row numbers)."""
    i, j = np.triu_indices(len(rows), 1)
    a, b = rows[i], rows[j]
    same = player[a] == player[b]
    same_demo = ~same & (demo[a] == demo[b])
    other = ~same & ~same_demo
    wanted = zhang.NEGATIVES_PER_POSITIVE * same.sum()
    demo_taken = rng.permutation(np.flatnonzero(same_demo))[:round(zhang.SAME_DEMO_SHARE * wanted)]
    other_taken = rng.permutation(np.flatnonzero(other))[:wanted - len(demo_taken)]
    picked = np.r_[np.flatnonzero(same), demo_taken, other_taken].astype(int)
    return a[picked], b[picked]


def pair_distances(data: Mixed, a: np.ndarray, b: np.ndarray, z: np.ndarray | None,
                   pooled: np.ndarray | None, groups: list[str] | None = None) -> dict[str, np.ndarray]:
    """Every group's distance for row pairs (a, b); NaN where a side lacks the group."""
    out = {}
    for g in data.names if groups is None else groups:
        if g == Z and z is None:
            continue
        d = np.full(len(a), np.nan)
        ok = data.has[g][a] & data.has[g][b]
        if ok.any():
            if g == Z:
                d[ok] = zhang.pair_distance(z[a[ok]], z[b[ok]], pooled)
            else:
                block = data.block(g)
                d[ok] = counts.distance(g, block[a[ok]], block[b[ok]])
        out[g] = d
    return out


Scale = dict[str, tuple[float, float]]  # group -> (mean, std) of its training pair distance


def group_scales(data: Mixed, train: np.ndarray, z: np.ndarray | None, pooled: np.ndarray | None,
                 seed: list[int], z_pairs: tuple[np.ndarray, np.ndarray] | None = None) -> Scale:
    """Every group's scale from training pairs drawn among the `train` rows that have that group, one
    random stream per group. A group present on few maps (the count groups on a set wider than the tick
    tables) still gets every same-player pair it has. `z_pairs`: the z group's pairs given (Zhang's
    training pairs) instead of drawn."""
    player = data.index.get_level_values(0).to_numpy()
    demo = data.index.get_level_values(1).to_numpy()
    distances = {}
    for i, g in enumerate(data.names):
        if g == Z and z is None:
            continue
        if g == Z and z_pairs is not None:
            a, b = z_pairs
        else:
            rows = np.flatnonzero(train & data.has[g])
            a, b = training_pairs(player, demo, rows, np.random.default_rng([*seed, i]))
        distances |= pair_distances(data, a, b, z, pooled, [g])
    return scale_of(distances)


def scale_of(distances: dict[str, np.ndarray]) -> Scale:
    scale = {}
    for g, values in distances.items():
        d = values[np.isfinite(values)]
        if len(d) >= 2 and d.std(ddof=1) > 0:
            scale[g] = (float(d.mean()), float(d.std(ddof=1)))
    return scale


def combine(distances: dict[str, np.ndarray], scale: Scale) -> np.ndarray:
    """Mean of the standardised groups present (NaN where none is)."""
    parts = [(distances[g] - m) / s for g, (m, s) in scale.items() if g in distances]
    if not parts:
        return np.full(len(next(iter(distances.values()))), np.nan)
    stacked = np.vstack(parts)
    present = np.isfinite(stacked)
    total = np.where(present, stacked, 0.0).sum(axis=0)
    n = present.sum(axis=0)
    return np.divide(total, n, out=np.full(stacked.shape[1], np.nan), where=n > 0)


def count_k(config: str, data: Mixed, rows: np.ndarray) -> dict[str, float]:
    """k of every count group for a configuration: none (global), 2 (k2), counts.straub_k (straub)."""
    if config == "global":
        return {g: np.inf for g in data.groups}
    if config == "k2":
        return {g: 2.0 for g in data.groups}
    return {g: counts.straub_k(data.counts[rows & data.has[g]], g) for g in data.groups}


Z_CONTEXT = {"global": None, "k2": ev.Context(2.0), "straub": ev.Context(ev.buhlmann_straub_k)}


# ---------- profile trials (lomo, chrono, xteam) ----------

@dataclass
class Fitted:
    """What one training set gives: z-scores, profiles and the groups' scales."""
    z: np.ndarray | None
    pooled: np.ndarray | None
    scale: Scale
    columns: pd.Index | None = None  # the raw columns behind z, in z's order


def fit_rows(data: Mixed, train: np.ndarray, seed: int) -> Fitted | None:
    """z-scoring, pooled variance and the scales, from the `train` rows only."""
    z = pooled = columns = None
    if data.zvectors:
        standard = ev.past_standard(data.raw[train & data.has[Z]])
        if standard is not None:
            mean, std, pooled = standard
            columns = mean.index
            z = ((data.raw[columns] - mean) / std).fillna(0).to_numpy()
    scale = group_scales(data, train, z, pooled, [seed, REFERENCE_SEED])
    return Fitted(z, pooled, scale, columns) if scale else None


def profile_distances(data: Mixed, fitted: Fitted, q: int, profile_rows: np.ndarray, own: np.ndarray,
                      config: str, k: dict[str, float], z_k: np.ndarray | None) -> pd.Series:
    """Distance from query row q to every candidate with a profile in `profile_rows`, the true player's
    built from `own` only. NaN-free: candidates with no group in common are left out."""
    player = data.index.get_level_values(0).to_numpy()
    true = player[q]
    rows = profile_rows & ~(player == true) | own
    candidates = pd.Index(sorted(set(player[rows & data.observed()])))
    if true not in candidates:
        return pd.Series(dtype=float)
    groups: dict[str, np.ndarray] = {}
    if Z in fitted.scale and data.has[Z][q]:
        zr = rows & data.has[Z]
        zframe = pd.DataFrame(fitted.z[zr], index=data.index[zr])
        prior = zframe.groupby(level=0).var().mean().to_numpy()
        prior = np.where(np.isfinite(prior), prior, fitted.pooled)
        means, variances = ev.profiles(zframe, prior)
        m, v = means.to_numpy(), variances
        if Z_CONTEXT[config] is not None:
            cells = ev.map_cells(zframe, means.index, prior)
            m, v = ev.with_context(m, v, cells.get(data.maps[q]), z_k)
        d = pd.Series(ev.score(m, v, fitted.z[q], ev.DEFAULT_SCORING), index=means.index)
        groups[Z] = d.reindex(candidates).to_numpy()
    for g in data.groups:
        if g not in fitted.scale or not data.has[g][q]:
            continue
        block, gr = data.block(g), rows & data.has[g]
        frame = pd.DataFrame(block[gr], index=player[gr])
        totals = frame.groupby(level=0).sum()
        on_map = gr & (data.maps == data.maps[q])
        cell = pd.DataFrame(block[on_map], index=player[on_map]).groupby(level=0)
        cell_sum, cell_n = cell.sum(), cell.size()
        empty = np.zeros(block.shape[1])
        profiles = np.vstack([counts.blend(cell_sum.loc[p].to_numpy() if p in cell_n.index else empty,
                                           int(cell_n.get(p, 0)), totals.loc[p].to_numpy(), k[g])
                              for p in totals.index])
        d = pd.Series(counts.distance(g, np.repeat(block[q][None, :], len(profiles), axis=0), profiles),
                      index=totals.index)
        groups[g] = d.reindex(candidates).to_numpy()
    if not groups:
        return pd.Series(dtype=float)
    combined = pd.Series(combine(groups, fitted.scale), index=candidates).dropna()
    return combined if true in combined.index else pd.Series(dtype=float)


def held_out_trials(data: Mixed, own_rows, config: str, seed: int) -> list:
    """evaluate.held_out_trials for a mixed set: per query match, everything from the other matches."""
    matches = data.index.get_level_values(1).map(data.match_of).to_numpy()
    observed = data.observed()
    results = []
    for match in pd.unique(matches[observed]):
        outside = matches != match
        fitted = fit_rows(data, outside, seed)
        if fitted is None:
            continue
        k = count_k(config, data, outside)
        z_k = None
        if Z_CONTEXT[config] is not None and fitted.z is not None:
            spread = data.raw.columns[data.raw[outside].std() > 0]
            # k of each fitted column by name: past_standard also drops columns with no spread within
            # a player, so a position in `spread` is not a position in z (Keyne, #212)
            z_k = Z_CONTEXT[config].per_feature(data.raw[outside][spread], fitted.columns)
        for q in np.flatnonzero(~outside & observed):
            player, map_game = data.index[q]
            own = own_rows(player, map_game)
            if own is None or not (own := own & outside & observed).any():
                continue
            d = profile_distances(data, fitted, q, outside, own, config, k, z_k)
            if len(d):
                results.append((player, d.rename(map_game)))
    return results


def past_trials(data: Mixed, config: str, seed: int) -> list:
    """evaluate.past_trials for a mixed set with every past map (benchmark chrono row)."""
    observed = data.observed()
    player = data.index.get_level_values(0).to_numpy()
    fits: dict = {}
    results = []
    for q in np.flatnonzero(observed):
        day = data.days[q]
        past = data.days < day
        if day not in fits:
            fitted = fit_rows(data, past, seed)
            k = count_k(config, data, past) if fitted else None
            fits[day] = (fitted, k)
        fitted, k = fits[day]
        own = past & observed & (player == player[q])
        if fitted is None or not own.any():
            continue
        z_k = None
        if Z_CONTEXT[config] is not None and fitted.z is not None:
            standard = ev.past_standard(data.raw[past & data.has[Z]])
            z_k = Z_CONTEXT[config].per_feature(data.raw[past], standard[0].index)
        d = profile_distances(data, fitted, q, past, own, config, k, z_k)
        if len(d):
            results.append((player[q], d.rename(data.index[q][1])))
    return results


def z_index(data: Mixed) -> pd.DataFrame:
    """An empty frame on the observations, for evaluate's own_rows builders (they only read the index)."""
    return pd.DataFrame(index=data.index)


def lomo(data: Mixed, config: str, seed: int) -> list:
    return held_out_trials(data, ev.other_matches(z_index(data), data.match_of), config, seed)


def xteam(data: Mixed, config: str, seed: int) -> list:
    return held_out_trials(data, ev.other_team(z_index(data), data.who), config, seed)


def chrono(data: Mixed, config: str, seed: int) -> list:
    return past_trials(data, config, seed)


# ---------- Zhang's tests ----------

@dataclass
class MixedFit:
    """What one fold learns for a mixed set (fit, next to zhang.fit_fold)."""
    zfit: zhang.Fit | None
    scale: Scale
    count_k: dict[str, float]
    edges: np.ndarray
    llr: np.ndarray

    def evidence(self, distance: np.ndarray) -> np.ndarray:
        bins = np.clip(np.searchsorted(self.edges, distance, side="right") - 1, 0, zhang.BINS - 1)
        return self.llr[bins]


def fit(data: Mixed, run: zhang.Protocol, fold: int, straub, seed: int) -> MixedFit | None:
    """zhang.fit_fold for a mixed set: the z group's fit, every group's scale and the LLR bins of the
    set's pair distance, from the fold's training identities only. The z group's scale comes from the
    fold's own training pairs (those zhang.fit_fold reads); each count group draws its own among the
    training rows that have it (group_scales)."""
    train = run.data.fold != fold
    pairs = run.train_pairs[fold]
    zfit = None
    if data.zvectors and ev.past_standard(data.raw[train].dropna(how="all")) is not None:
        usable = data.has[Z]  # no usable z column: the set goes on with its count groups only
        zfit = zhang.fit_fold(data.raw, train, zhang.pair_kept(pairs, usable), straub)
    a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
    z, pooled = (zfit.z, zfit.pooled) if zfit else (None, None)
    z_pairs = None
    if zfit:
        kept = zhang.pair_kept(pairs, data.has[Z])
        z_pairs = kept["a"].to_numpy(), kept["b"].to_numpy()
    scale = group_scales(data, train, z, pooled, [seed, 4, fold], z_pairs)
    distances = pair_distances(data, a, b, z, pooled)
    if not scale:
        return None
    combined = combine(distances, scale)
    keep = np.isfinite(combined)
    d, same = combined[keep], pairs["same"].to_numpy()[keep]
    edges = np.linspace(d.min(), d.max(), zhang.BINS + 1)
    bins = np.clip(np.searchsorted(edges, d, side="right") - 1, 0, zhang.BINS - 1)
    with_same = np.bincount(bins[same], minlength=zhang.BINS) + zhang.ALPHA
    with_other = np.bincount(bins[~same], minlength=zhang.BINS) + zhang.ALPHA
    llr = np.log(with_same / with_same.sum()) - np.log(with_other / with_other.sum())
    k = {g: counts.straub_k(data.counts[train & data.has[g]], g) for g in data.groups}
    return MixedFit(zfit, scale, k, edges, llr)


def pair_test(data: Mixed, run: zhang.Protocol, fits: dict, straub, seed: int) -> dict[int, zhang.Part]:
    """Test A: per fold, the similarity of every test pair with at least one group (fills `fits`)."""
    parts = {}
    for fold, pairs in run.test_pairs.items():
        fits[fold] = fitted = fit(data, run, fold, straub, seed)
        if fitted is None:
            continue
        a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
        z = fitted.zfit.z if fitted.zfit else None
        pooled = fitted.zfit.pooled if fitted.zfit else None
        d = combine(pair_distances(data, a, b, z, pooled), fitted.scale)
        keep = np.isfinite(d)
        parts[fold] = (-d[keep], pairs["same"].to_numpy()[keep], run.data.player[a[keep]],
                       run.data.player[b[keep]])
    return parts


def history_scores(data: Mixed, fitted: MixedFit, groups: pd.DataFrame, k: int, per_map_k: dict | None,
                   zk: np.ndarray | None) -> dict[str, np.ndarray]:
    """zhang.history_scores for a mixed set: mean-LLR, profile global and profile per-map."""
    obs = data.observed()
    scores = {m: np.full(len(groups), np.nan) for m in zhang.METHODS}
    zfit = fitted.zfit
    for g_i, (query, history) in enumerate(zip(groups["query"], groups["history"], strict=True)):
        recent = np.asarray(history[-k:])
        recent = recent[obs[recent]]
        if not obs[query] or not len(recent):
            continue
        pair = pair_distances(data, np.full(len(recent), query), recent,
                              zfit.z if zfit else None, zfit.pooled if zfit else None)
        d = combine(pair, fitted.scale)
        if np.isfinite(d).any():
            scores["mean-LLR"][g_i] = fitted.evidence(d[np.isfinite(d)]).mean()
        on_map = recent[data.maps[recent] == data.maps[query]]
        for method, cell_rows in (("profile global", None), ("profile per-map", on_map)):
            parts = {}
            if Z in fitted.scale and data.has[Z][query] and data.has[Z][recent].any():
                past = zfit.z[recent[data.has[Z][recent]]]
                blank = np.zeros((1, zfit.z.shape[1])), np.ones((1, zfit.z.shape[1]))
                means, variances = ev.own_profile(*blank, 0, past, zfit.pooled)
                if cell_rows is not None:
                    mine = zfit.z[cell_rows[data.has[Z][cell_rows]]]
                    cell = (*ev.own_profile(*blank, 0, mine, zfit.pooled), np.array([len(mine)])) \
                        if len(mine) else None
                    means, variances = ev.with_context(means, variances, cell, zk)
                parts[Z] = ev.score(means, variances, zfit.z[query], "own")
            for g in data.groups:
                mine = recent[data.has[g][recent]]
                if g not in fitted.scale or not data.has[g][query] or not len(mine):
                    continue
                block = data.block(g)
                total = block[mine].sum(axis=0)
                profile = total
                if cell_rows is not None:
                    cell = cell_rows[data.has[g][cell_rows]]
                    profile = counts.blend(block[cell].sum(axis=0), len(cell), total, per_map_k[g])
                parts[g] = counts.distance(g, block[query][None, :], profile[None, :])
            if parts:
                scores[method][g_i] = -combine(parts, fitted.scale)[0]
    return scores


def history_test(data: Mixed, run: zhang.Protocol, fits: dict, k: int,
                 k2: bool = False) -> dict[str, dict[int, zhang.Part]]:
    """Test B parts per method and fold. k2: the per-map profiles use k = 2 maps for every group."""
    parts: dict[str, dict[int, zhang.Part]] = {m: {} for m in zhang.METHODS}
    for fold, groups in run.cohorts.items():
        fitted = fits.get(fold)
        if not len(groups) or fitted is None:
            continue
        per_map_k = {g: 2.0 for g in data.groups} if k2 else fitted.count_k
        zk = None
        if fitted.zfit is not None:
            zk = np.full(len(fitted.zfit.k), 2.0) if k2 else fitted.zfit.k
        same = groups["same"].to_numpy()
        a, b = run.data.player[groups["query"]], groups["identity"].to_numpy()
        for method, similarity in history_scores(data, fitted, groups, k, per_map_k, zk).items():
            keep = np.isfinite(similarity)
            if keep.any():
                parts[method][fold] = similarity[keep], same[keep], a[keep], b[keep]
    return parts


__all__ = ["Mixed", "chrono", "history_test", "lomo", "pair_test", "replace", "xteam"]
