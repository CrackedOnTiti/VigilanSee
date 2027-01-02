# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "scikit-learn==1.10.0"]
# ///
"""Compare the feature vectors and group distances of vigilansee-features with the Python reference.

Python side: tick_vectors() of experiments/tick_features/run.py on the ticks tables, the habits,buy
values of the fingerprints.py CSVs (--command-buttons), the observations as _map_rows() keeps them,
a habits,buy baseline fitted with Baseline.fit on every observation of the set (or read from
--baseline: a set where every player has one map has no within-player variance to fit), then every
pair's raw distance for habits,buy (Baseline.distances' formula), jump, movement and inspect
(tick_distance).
Rust side: target/release/vigilansee-features-check on the Rust extraction of the same demos, with
the same baseline, which this script writes as JSON first.

Usage (repo root, after cargo build --release -p vigilansee-features):
  uv run vigilansee-features/check/compare.py --ticks <tables> --fingerprints <python csvs> \
      --rust <rust extraction> --label dev [--baseline <json>] [--work <scratch folder>] \
      [--out vigilansee-features/check]

Writes <out>/vectors_<label>.csv (per map and group: players, values, values that differ bit for
bit, largest absolute difference) and <out>/distances_<label>.csv (per group: pairs, pairs defined
on each side, pairs defined on one side only, bit-equal pairs, largest absolute and relative
difference). No SteamID is written to <out>; <work> holds the Rust dump, which has them.
Exit code 1 when a vector differs or a distance differs by more than the tolerance (1e-12 relative).
"""
import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
TOLERANCE = 1e-12
GROUPS = ["habits_buy", "jump", "movement", "inspect"]
# The Rust fingerprint values, in FINGERPRINT_COLUMNS order (vigilansee-features/src/lib.rs).
RUST_COLUMNS = [f"habits.{c}" for c in (
    "reload_per_min", "inspect_per_min", "use_per_min", "jumps_per_min", "crouch_per_min", "switch_per_min",
    "walk_frac", "back_frac", "strafe_only_frac", "w_plus_strafe_frac", "knife_out_frac", "clip_at_reload")] + [
    f"buy.{c}" for c in ("rank_armor", "rank_defuser", "rank_fire", "rank_flash", "rank_he", "rank_smoke",
                         "first_delay_s", "gap_s")]


def research():
    spec = importlib.util.spec_from_file_location("tick_features_run",
                                                  ROOT / "experiments" / "tick_features" / "run.py")
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(ROOT / "ml"))
    spec.loader.exec_module(module)
    return module


def observations(tf, ticks: Path, fingerprints: Path):
    """Observations, habits,buy features and tick vectors, as load_observations() builds them."""
    rows, base, tick = [], [], []
    for csv in sorted(fingerprints.glob("*.csv")):
        folder = ticks.joinpath(*csv.stem.split("__", 1))
        vectors = tf.tick_vectors(folder)
        obs, features = tf._map_rows(csv, folder / "demo.parquet", vectors)
        rows.append(obs)
        base.append(features)
        tick.extend(vectors[p] for p in obs["player"])
    return pd.concat(rows, ignore_index=True), pd.concat(base, ignore_index=True), tick


def baseline_json(tf, features: pd.DataFrame, player: np.ndarray) -> dict:
    """Baseline.fit on every observation, as the column names, means, spreads and pooled variances
    the Rust side reads. Repeats fit()'s column selection, which it does not return."""
    base = tf.Baseline(features, player)
    train = np.ones(len(features), bool)
    _, pooled = base.fit(train)
    rows = features[train]
    mean, std = rows.mean(), rows.std()
    usable = std > 0
    z_train = ((rows.loc[:, usable] - mean[usable]) / std[usable]).fillna(0)
    all_pooled = z_train.groupby(player[train]).var().mean().to_numpy()
    cols = usable[usable].index[all_pooled > 0]
    assert np.array_equal(all_pooled[all_pooled > 0], pooled)
    return {"columns": list(cols), "mean": mean[cols].tolist(), "std": std[cols].tolist(),
            "pooled": pooled.tolist()}, base, train


def habits_buy(tf, features: pd.DataFrame, baseline: dict, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Baseline.distances with the baseline's columns, means, spreads and pooled variances."""
    cols = baseline["columns"]
    mean, std = pd.Series(baseline["mean"], index=cols), pd.Series(baseline["std"], index=cols)
    z = ((features.reindex(columns=cols) - mean) / std).fillna(0).to_numpy()
    pooled = np.asarray(baseline["pooled"], float)
    return np.sqrt(np.minimum((z[a] - z[b]) ** 2 / (2 * pooled), tf.GAP_CAP).sum(axis=1))


def vector_rows(label, obs, features, tick, rust: dict) -> list[dict]:
    rows = []
    cols = list(features.columns)
    for map_name, index in obs.groupby("demo", sort=True).groups.items():
        for group in GROUPS:
            values = differ = 0
            biggest = 0.0
            for i in index:
                key = (map_name, obs.at[i, "player"])
                r = rust.get(key)
                if group == "habits_buy":
                    py = features.loc[i, cols].to_numpy(float)
                    rs = np.array([np.nan if v is None else v for v in r["habits_buy"]], float) if r else None
                    if rs is not None:
                        rs = rs[[RUST_COLUMNS.index(c) for c in cols]]
                else:
                    py = np.asarray(tick[i][group], float).ravel()
                    rs = np.asarray(r[group], float) if r else None
                values += len(py)
                if rs is None or rs.shape != py.shape:
                    differ += len(py)
                    continue
                both = np.isfinite(py) & np.isfinite(rs)
                bad = (np.isnan(py) != np.isnan(rs)) | (both & (py.view(np.int64) != rs.view(np.int64)))
                differ += int(bad.sum())
                if both.any():
                    biggest = max(biggest, float(np.abs(py[both] - rs[both]).max()))
            rows.append({"set": label, "map": map_name, "group": group, "players": len(index),
                         "values": values, "differ": differ, "max_abs_diff": biggest})
    return rows


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cli.add_argument("--ticks", type=Path, required=True, help="tables the Python side reads")
    cli.add_argument("--fingerprints", type=Path, required=True, help="fingerprints.py CSVs")
    cli.add_argument("--rust", type=Path, required=True, help="Rust extraction of the same demos")
    cli.add_argument("--label", required=True)
    cli.add_argument("--baseline", type=Path, help="baseline JSON to use instead of fitting one")
    cli.add_argument("--work", type=Path, default=Path("tmp/features_check"))
    cli.add_argument("--out", type=Path, default=ROOT / "vigilansee-features" / "check")
    cli.add_argument("--bin", type=Path, default=ROOT / "target" / "release" / "vigilansee-features-check")
    args = cli.parse_args()
    tf = research()
    obs, features, tick = observations(tf, args.ticks, args.fingerprints)
    ids, player = np.unique(obs["player"], return_inverse=True)
    work = args.work / args.label
    if args.baseline is None:
        baseline, base, train = baseline_json(tf, features, player)
    else:
        baseline, base = json.loads(args.baseline.read_text()), None
    work.mkdir(parents=True, exist_ok=True)
    (work / "baseline.json").write_text(json.dumps(baseline))
    subprocess.run([str(args.bin), str(args.rust), "--baseline", str(work / "baseline.json"),
                    "--out", str(work)], check=True)
    from_rust = {}
    for line in (work / "vectors.jsonl").read_text().splitlines():
        r = json.loads(line)
        from_rust[(r["map"], r["player"])] = r
    vectors = pd.DataFrame(vector_rows(args.label, obs, features, tick, from_rust))
    missing = set(zip(obs["demo"], obs["player"])) ^ set(from_rust)

    # Every pair of observations, in the Rust file's pairs.
    rust = pd.read_csv(work / "distances.csv", dtype={"player_a": str, "player_b": str})
    position = {key: i for i, key in enumerate(zip(obs["demo"], obs["player"]))}
    a = np.array([position[k] for k in zip(rust["map_a"], rust["player_a"])])
    b = np.array([position[k] for k in zip(rust["map_b"], rust["player_b"])])
    same_map = obs["map"].to_numpy()
    python = {"habits_buy": habits_buy(tf, features, baseline, a, b)}
    if base is not None:  # the formula is Baseline.distances: check it on the fitted baseline
        assert np.array_equal(python["habits_buy"], base.distances(a, b, train))
    for group in ["jump", "movement", "inspect"]:
        python[group] = np.array([tf.tick_distance(group, tick[i], tick[j], same_map[i] == same_map[j])
                                  for i, j in zip(a, b)])
    rows = []
    for group in GROUPS:
        py, rs = python[group], rust[group].to_numpy(float)
        dp, dr = np.isfinite(py), np.isfinite(rs)
        both = dp & dr
        diff = np.abs(py[both] - rs[both])
        rel = diff / np.maximum(np.abs(py[both]), np.finfo(float).tiny)
        rows.append({"set": args.label, "group": group, "pairs": len(py), "defined_python": int(dp.sum()),
                     "defined_rust": int(dr.sum()), "defined_one_side": int((dp != dr).sum()),
                     "bit_equal": int((py[both].view(np.int64) == rs[both].view(np.int64)).sum()),
                     "max_abs_diff": float(diff.max()) if len(diff) else 0.0,
                     "max_rel_diff": float(rel.max()) if len(rel) else 0.0,
                     "within_tolerance": bool((rel <= TOLERANCE).all() and (dp == dr).all())})
    distances = pd.DataFrame(rows)
    args.out.mkdir(parents=True, exist_ok=True)
    vectors.to_csv(args.out / f"vectors_{args.label}.csv", index=False)
    distances.to_csv(args.out / f"distances_{args.label}.csv", index=False)
    print(f"{len(obs)} observations, {len(rust)} pairs; observations on one side only: {len(missing)}")
    print(vectors.groupby("group")[["values", "differ"]].sum().to_string())
    print(distances.to_string(index=False))
    ok = not missing and vectors["differ"].sum() == 0 and distances["within_tolerance"].all()
    return 0 if ok else 1



if __name__ == "__main__":
    sys.exit(main())
