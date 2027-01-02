# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "scikit-learn==1.10.0"]
# ///
"""Build the scoring reference file from the local research corpus.

The product scores a map against a profile of the player's earlier maps. It needs, fitted once on other
players: the habits,buy baseline, the mean and standard deviation of each group's raw distance, and the
genuine profile distances the typicality counts against. This script fits them with the research code, on
every observation of the corpus, with no folds (the product scores players outside the corpus):

  baseline   Baseline.fit of experiments/tick_features/run.py on every observation.
  scales     mean and standard deviation (ddof 1, missing skipped) of each group's raw distance over the
             'all' sampled pairs of run.py (sample_pairs, cross_match False, same seed and draw order
             as run.py main()), as the profile test standardises map distances.
  profile    the genuine profile distances at k = PROFILE_SIZE: for every map of every player with at
             least k other maps, the mean of the standardised set distances (set_distance, best set) to
             k of that player's other maps, drawn as experiments/typicality/profile.py draws them
             ('all' variant). Sorted.
  flag_cut   the cut-off on the typicality.

The file holds distances and per-column statistics only: no SteamID, no name, no map or match name.

The tick vectors are read from <corpus>/tick_vectors/, as stream.py wrote them, or from --tick-vectors:
tick_vectors.py writes them again when experiments/tick_features/run.py changes. reference-v2.json was
built from data/full_dataset/tick_vectors_v3, after the movement fix of run.py.

Usage (repo root; the corpus is data/full_dataset/ as experiments/full_dataset_all/stream.py wrote it):
  uv run vigilansee-core/reference/build.py [--corpus data/full_dataset] \
      [--tick-vectors data/full_dataset/tick_vectors_v3] \
      [--out vigilansee-core/reference/reference-v2.json] [--workers 4]
"""
import argparse
import datetime as dt
import importlib.util
import json
import pickle
import re
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
FORMAT = 1
# experiments/full_dataset_all/SUMMARY.md, "Profile size and flag threshold": profile size 2 for K_max 4
# to 8 (3 at K_max 10) and a cut of 0.95 on the typicality at every K_max.
PROFILE_SIZE = 2
FLAG_CUT = 0.95
GROUPS = ["jump", "movement", "inspect"]
HELD_OUT = re.compile(r"singapore|held_?out", re.IGNORECASE)

_spec = importlib.util.spec_from_file_location("tick_features_run", ROOT / "experiments/tick_features/run.py")
tf = importlib.util.module_from_spec(_spec)
sys.path.insert(0, str(ROOT / "ml"))
_spec.loader.exec_module(tf)
BEST = [tf.BASELINE, *GROUPS]

_TICK: list = []


def observations(corpus: Path, vector_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, list]:
    """Observations in fingerprint-CSV order, as run.load_observations keeps them; the per-map tick
    vectors are run.tick_vectors pickles in `vector_dir` (stream.py or tick_vectors.py wrote them)."""
    rows, base, tick = [], [], []
    for csv in sorted((corpus / "fingerprints").glob("*.csv")):
        if HELD_OUT.search(csv.stem):
            raise SystemExit(f"refusing a held-out map: {csv.name}")
        vectors_path = vector_dir / f"{csv.stem}.pkl"
        demo = corpus.joinpath("ticks", *csv.stem.split("__", 1), "demo.parquet")
        if not vectors_path.is_file() or not demo.is_file():
            continue
        vectors = pickle.loads(vectors_path.read_bytes())
        obs, features = tf._map_rows(csv, demo, vectors)
        if obs.empty:
            continue
        rows.append(obs)
        base.append(features)
        tick.extend({g: vectors[p][g] for g in GROUPS} for p in obs["player"])
    if not rows:
        raise SystemExit(f"no observation under {corpus}")
    return pd.concat(rows, ignore_index=True), pd.concat(base, ignore_index=True), tick


def _chunk(bounds: tuple[np.ndarray, np.ndarray]) -> dict[str, np.ndarray]:
    a, b = bounds
    out = {g: np.full(len(a), np.nan) for g in GROUPS}
    for k, (i, j) in enumerate(zip(a, b, strict=True)):
        for g in GROUPS:
            out[g][k] = tf.tick_distance(g, _TICK[i], _TICK[j], False)
    return out


def _init(tick: list) -> None:
    global _TICK
    _TICK = tick


def raw_distances(a: np.ndarray, b: np.ndarray, tick: list, base, train: np.ndarray,
                  workers: int) -> pd.DataFrame:
    """Raw distance of every group for the pairs (a, b), the tick groups in worker processes."""
    out = {tf.BASELINE: base.distances(a, b, train)}
    pieces = np.array_split(np.arange(len(a)), max(1, workers * 8))
    with ProcessPoolExecutor(workers, initializer=_init, initargs=(tick,)) as pool:
        parts = list(pool.map(_chunk, [(a[p], b[p]) for p in pieces]))
    for g in GROUPS:
        out[g] = np.concatenate([p[g] for p in parts])
    return pd.DataFrame(out)


def profile_distances(player: np.ndarray, tick: list, base, train: np.ndarray, mean: pd.Series,
                      std: pd.Series, k: int, workers: int) -> np.ndarray:
    """profile.Profiles.reference without folds, 'all' variant: one genuine profile per query map."""
    queries, chosen = [], []
    for query in range(len(player)):
        candidate = player[query]
        maps = np.flatnonzero((player == candidate) & (np.arange(len(player)) != query))
        if len(maps) < k:
            continue
        rng = np.random.default_rng([tf.SEED, 3, 0, k, query, int(candidate)])
        queries.append(query)
        chosen.append(rng.choice(maps, k, replace=False))
    a = np.repeat(np.array(queries), k)
    b = np.concatenate(chosen)
    z = (raw_distances(a, b, tick, base, train, workers)[BEST] - mean[BEST]) / std[BEST]
    maps = tf.set_distance(z, BEST).reshape(-1, k)
    return np.sort(maps.mean(axis=1))


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cli.add_argument("--corpus", type=Path, default=Path("data/full_dataset"))
    cli.add_argument("--tick-vectors", type=Path, default=None,
                     help="folder of run.tick_vectors pickles (default: <corpus>/tick_vectors)")
    cli.add_argument("--out", type=Path, default=ROOT / "vigilansee-core/reference/reference-v2.json")
    cli.add_argument("--workers", type=int, default=4)
    args = cli.parse_args()
    vectors = args.tick_vectors or args.corpus / "tick_vectors"
    obs, features, tick = observations(args.corpus, vectors)
    ids, player = np.unique(obs["player"], return_inverse=True)
    train = np.ones(len(obs), bool)
    base = tf.Baseline(features, player)
    _, pooled = base.fit(train)
    # fit() does not return its columns: repeat its selection, and check it gives the same variances.
    mean, std = features.mean(), features.std()
    usable = std > 0
    z_fit = ((features.loc[:, usable] - mean[usable]) / std[usable]).fillna(0)
    all_pooled = z_fit.groupby(player).var().mean().to_numpy()
    cols = usable[usable].index[all_pooled > 0]
    if not np.array_equal(all_pooled[all_pooled > 0], pooled):
        raise SystemExit("column selection differs from Baseline.fit")
    # run.main(): the bootstrap draws come first from the same generator, then the 'all' pairs.
    rng = np.random.default_rng(tf.SEED)
    rng.multinomial(len(ids), np.full(len(ids), 1 / len(ids)), tf.RESAMPLES)
    pairs = tf.sample_pairs(obs, rng, cross_match=False)
    print(f"{len(obs)} observations, {len(ids)} players, {obs['demo'].nunique()} maps; "
          f"{len(pairs)} 'all' pairs, {int(pairs['same'].sum())} genuine", flush=True)
    raw = raw_distances(pairs["a"].to_numpy(), pairs["b"].to_numpy(), tick, base, train, args.workers)
    scale_mean, scale_std = raw[BEST].mean(), raw[BEST].std()
    genuine = profile_distances(player, tick, base, train, scale_mean, scale_std, PROFILE_SIZE, args.workers)
    if not np.isfinite(genuine).all():
        raise SystemExit("a genuine profile distance is not finite")
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True,
                            text=True, check=False).stdout.strip()
    reference = {
        "format": FORMAT,
        "version": f"{dt.date.today().isoformat()}-{commit[:7]}",
        "provenance": {
            "corpus": "/".join(args.corpus.parts[-2:]),
            "tick_vectors": "/".join(vectors.parts[-3:]),
            "observations": len(obs), "players": len(ids), "maps": int(obs["demo"].nunique()),
            "scale_pairs": len(pairs), "scale_pairs_genuine": int(pairs["same"].sum()),
            "built_with": "vigilansee-core/reference/build.py", "commit": commit,
            "built_on": dt.date.today().isoformat(),
        },
        "baseline": {"columns": list(cols), "mean": mean[cols].tolist(), "std": std[cols].tolist(),
                     "pooled": pooled.tolist()},
        "scales": {g.replace(",", "_"): {"mean": float(scale_mean[g]), "std": float(scale_std[g])}
                   for g in BEST},
        "profile": {"k": PROFILE_SIZE, "variant": "all", "genuine": genuine.tolist()},
        "flag_cut": FLAG_CUT,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(reference, indent=1) + "\n")
    print(f"{len(genuine)} genuine profiles at k = {PROFILE_SIZE}; written to {args.out}")


if __name__ == "__main__":
    main()
