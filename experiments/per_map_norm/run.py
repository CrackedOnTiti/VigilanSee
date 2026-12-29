# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Per-map normalisation of movement and pitch: does movement look weaker than it is across maps?

Movement transition counts and the pitch histogram depend on the map. The tick-features run compares two
maps' raw vectors directly. Here each observation's vector (as frequencies: counts / total) is z-scored
cell by cell against a population reference for its own map: the mean and std of that cell over the map's
observations from training players only. Cells with no spread on the map are left out, and a map with
fewer than MIN_REFERENCE training observations gives no distance. The pair distance then has the same form
as the baseline's: sqrt(mean over the cells usable on both maps of min((za - zb)^2 / 2, GAP_CAP)).

Fold-disjoint like habits,buy in experiments/tick_features/run.py: a pair's map references come only from
players outside the folds of its two players, and each standardisation reference pair also gets a distance
fitted without the evaluated pair's folds (the held_out columns), so no test player reaches the reference.

Same protocol, data, pairs, folds, seeds and bootstrap draws as experiments/tick_features/run.py: this
script imports it and repeats its main() setup in the same order. Its unnormalised rows must come out
identical to experiments/tick_features/results.csv.

Usage (repo root, after experiments/tick_features/run.py has built its cache):
  uv run experiments/per_map_norm/run.py [--resamples 1000]
Writes experiments/per_map_norm/{results,transfer_ranks}.csv.
"""
import argparse
import importlib.util
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("tick_features_run", HERE.parent / "tick_features" / "run.py")
tf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tf)

BASELINE = tf.BASELINE
MIN_REFERENCE = 2  # a std needs two observations
REFERENCES = ("per map", "pooled")
NORMALISED = {(g, r): f"{g} [{r}]" for r in REFERENCES for g in ("movement", "pitch")}
# Every tick-features set that holds movement or pitch, with and without the per-map reference (fixed
# before any result was seen). "pooled" is a control added after the first run: the same z-score distance
# with one reference over all maps (training players only), to tell the effect of the per-map reference
# from the effect of the z-score distance itself.
CURRENT = {label: members for label, members in tf.FEATURE_SETS.items()
           if label == BASELINE or {"movement", "pitch"} & set(members)}
SETS = {**CURRENT,
        **{f"{label} [{r}]": [NORMALISED.get((g, r), g) for g in members]
           for r in REFERENCES for label, members in CURRENT.items() if label != BASELINE}}


def frequencies(tick: list[dict], group: str) -> np.ndarray:
    """One row per observation: the group's counts as frequencies (NaN row if the vector is empty)."""
    rows = np.stack([np.asarray(t[group], float).ravel() for t in tick])
    total = rows.sum(axis=1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(total > 0, rows / total, np.nan)


class MapReference:
    """Each observation z-scored against its map's training observations, cell by cell."""

    def __init__(self, vectors: np.ndarray, maps: np.ndarray):
        self.vectors, self.maps, self.cache = vectors, maps, {}

    def fit(self, train: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """z-scores (NaN where the map has no reference) and the usable cells per observation."""
        key = train.tobytes()
        if key not in self.cache:
            z = np.full(self.vectors.shape, np.nan)
            usable = np.zeros(self.vectors.shape, bool)
            ok = ~np.isnan(self.vectors).any(axis=1)
            for m in np.unique(self.maps):
                on_map = self.maps == m
                ref = self.vectors[on_map & train & ok]
                if len(ref) < MIN_REFERENCE:
                    continue
                mean, std = ref.mean(axis=0), ref.std(axis=0, ddof=1)
                spread = std > 0
                rows = on_map & ok
                z[rows] = np.where(spread, (self.vectors[rows] - mean) / np.where(spread, std, 1), 0.0)
                usable[rows] = spread
            self.cache[key] = (z, usable)
        return self.cache[key]

    def distances(self, a: np.ndarray, b: np.ndarray, train: np.ndarray) -> np.ndarray:
        z, usable = self.fit(train)
        both = usable[a] & usable[b]
        gap = np.where(both, np.minimum((z[a] - z[b]) ** 2 / 2, tf.GAP_CAP), 0.0)
        cells = both.sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            out = np.sqrt(gap.sum(axis=1) / cells)
        return np.where((cells > 0) & np.isfinite(out), out, np.nan)


def held_out(group: str, folds) -> str:
    return f"{group} without folds {','.join(str(int(x)) for x in sorted(set(folds)))}"


def fitted_distances(pairs: pd.DataFrame, fitted: dict, fold: np.ndarray) -> pd.DataFrame:
    """Distance of every fitted group (habits,buy and the per-map groups) for every pair, fitted without
    the folds of the pair's players, plus held_out() columns fitted without wider fold sets (as in
    tf.group_distances, for when the pair is a standardisation reference)."""
    a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
    own = [frozenset(x) for x in np.c_[fold[a], fold[b]].tolist()]
    out = {g: np.full(len(pairs), np.nan) for g in fitted}
    extra = {}
    folds = np.unique(fold).tolist()
    for size in range(1, len(folds)):
        for excluded in map(frozenset, itertools.combinations(folds, size)):
            train = ~np.isin(fold, list(excluded))
            exact = np.array([o == excluded for o in own], bool)
            wider = np.array([o < excluded for o in own], bool)
            for g, model in fitted.items():
                if exact.any():
                    out[g][exact] = model.distances(a[exact], b[exact], train)
                if wider.any():
                    column = extra.setdefault(held_out(g, excluded), np.full(len(pairs), np.nan))
                    column[wider] = model.distances(a[wider], b[wider], train)
    return pd.DataFrame({**out, **extra}, index=pairs.index)


def standardised(dist: pd.DataFrame, pairs: pd.DataFrame, reference: pd.DataFrame, ref_dist: pd.DataFrame,
                 fold: np.ndarray, *, groups: list[str], fitted: list[str]) -> pd.DataFrame:
    """tf.standardised with held_out() substitution for every fitted group, not only habits,buy."""
    ref_folds = np.c_[fold[reference["a"]], fold[reference["b"]]]
    out = pd.DataFrame(np.nan, index=dist.index, columns=groups)
    pair_folds = np.c_[fold[pairs["a"]], fold[pairs["b"]]]
    for fa, fb in {tuple(sorted(x)) for x in pair_folds.tolist()}:
        rows = (np.sort(pair_folds, axis=1) == [fa, fb]).all(axis=1)
        train = ~np.isin(ref_folds, [fa, fb]).any(axis=1)
        ref = ref_dist.loc[train, groups].copy()
        wider = pd.Series([(fa, fb, c, d) for c, d in ref_folds[train].tolist()], index=ref.index)
        for g in fitted:
            columns = wider.map(lambda x, g=g: held_out(g, x))
            for column, index in columns.groupby(columns).groups.items():
                ref.loc[index, g] = ref_dist.loc[index, column]
        mean, std = ref.mean(), ref.std()
        out.loc[rows] = ((dist.loc[rows, groups] - mean) / std).to_numpy()
    return out


def main(resamples: int, out: Path = HERE) -> None:
    obs, features, tick = tf.load_observations()
    ids, player = np.unique(obs["player"], return_inverse=True)
    fold_of = np.random.default_rng([tf.SEED, 1]).permutation(len(ids)) % tf.FOLDS
    fold = fold_of[player]
    base = tf.Baseline(features, player)
    rng = np.random.default_rng(tf.SEED)
    draws = rng.multinomial(len(ids), np.full(len(ids), 1 / len(ids)), resamples).astype(float)
    print(f"{len(obs)} observations, {len(ids)} players, {obs['demo'].nunique()} maps")

    tests = {"all": tf.sample_pairs(obs, rng, cross_match=False),
             "cross-match": tf.sample_pairs(obs, rng, cross_match=True),
             "transfer": tf.transfer_pairs(obs)}
    reference_of = {"per map": obs["map"].to_numpy(), "pooled": np.zeros(len(obs), int)}
    fitted = {BASELINE: base, **{label: MapReference(frequencies(tick, g), reference_of[r])
                                 for (g, r), label in NORMALISED.items()}}
    groups = [BASELINE, *tf.TICK_GROUPS, *NORMALISED.values()]
    raw = {}
    for name, pairs in tests.items():
        tick_only = tf.group_distances(pairs, obs, tick, base, fold)[list(tf.TICK_GROUPS)]
        raw[name] = pd.concat([fitted_distances(pairs, fitted, fold), tick_only], axis=1)
    results, ranks = [], []
    for name, pairs in tests.items():
        ref = "all" if name == "transfer" else name
        z = standardised(raw[name], pairs, tests[ref], raw[ref], fold, groups=groups, fitted=list(fitted))
        a, b, same = (pairs[c].to_numpy() for c in ("a", "b", "same"))
        on = {"same": same, "pa": player[a], "pb": player[b], "draws": draws}
        distances = {label: tf.set_distance(z, m) if len(m) > 1 else raw[name][m[0]].to_numpy()
                     for label, m in SETS.items()}
        for label in SETS:
            row = {"test": name, "features": label, **tf.measure(distances[label], **on)}
            if label != BASELINE:
                row |= tf.paired(distances[label], distances[BASELINE], **on)
            if label.endswith(("[per map]", "[pooled]")):
                current = tf.paired(distances[label], distances[label.rsplit(" [", 1)[0]], **on)
                row |= {k.replace("d_", "vs_current_", 1): v for k, v in current.items()}
            if label.endswith("[per map]"):  # same distance, only the reference differs
                pooled = tf.paired(distances[label], distances[label.replace("[per map]", "[pooled]")], **on)
                row |= {k.replace("d_", "vs_pooled_", 1): v for k, v in pooled.items()}
            results.append(row)
            if name == "transfer":
                ranks.append(tf.transfer_ranks(pairs, distances[label], obs).assign(features=label))
    table = pd.DataFrame(results)
    rank_table = pd.concat(ranks, ignore_index=True)
    out.mkdir(parents=True, exist_ok=True)
    table.round(4).to_csv(out / "results.csv", index=False)
    rank_table.to_csv(out / "transfer_ranks.csv", index=False)

    show = table.assign(
        AUC=lambda t: t.apply(lambda r: f"{r.auc:.3f} ({r.auc_lo:.3f}-{r.auc_hi:.3f})", axis=1),
        detect=lambda t: t.apply(lambda r: f"{r.detect:.0%} ({r.detect_lo:.0%}-{r.detect_hi:.0%})", axis=1))
    for value in ("AUC", "detect"):
        print(show.pivot(index="features", columns="test", values=value).reindex(list(SETS)).to_string())
    print(table.groupby("test")[["pos", "neg", "pos_players", "players"]].agg(["min", "max"]).to_string())
    for prefix in ("vs_current_", "vs_pooled_"):
        sub = table.dropna(subset=[f"{prefix}auc"])
        print(prefix.removesuffix("_"))
        print(sub.assign(delta=lambda t, p=prefix: t.apply(
            lambda r: f"AUC {r[p + 'auc']:+.3f} ({r[p + 'auc_lo']:+.3f} to {r[p + 'auc_hi']:+.3f})",
            axis=1)).pivot(index="features", columns="test", values="delta").to_string())
    summary = rank_table.groupby(["features", "player"])["rank"].mean().unstack()
    summary["mean rank"] = rank_table.groupby("features")["rank"].mean()
    print(summary.reindex(list(SETS)).round(1).to_string())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Per-map reference for movement and pitch on the 14 dev maps.")
    cli.add_argument("--resamples", type=int, default=tf.RESAMPLES)
    cli.add_argument("--v1", action="store_true", help="V1 rerun, see experiments/V1_RERUN.md")
    cli.add_argument("--full-dataset", action="store_true",
                     help="the full dataset, see experiments/full_dataset/SUMMARY.md")
    args = cli.parse_args()
    if args.v1 and args.full_dataset:
        cli.error("--v1 and --full-dataset are two data sets: choose one")
    out = tf.use_v1(HERE) if args.v1 else tf.use_full_dataset(HERE) if args.full_dataset else HERE
    main(args.resamples, out)
