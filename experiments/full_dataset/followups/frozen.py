"""The observations of the 250-map run, read from its cache: tick_features' load_observations() order.

data/full_dataset/ now also holds the all-maps stream (experiments/full_dataset_all/). Its checkpoints
renamed fingerprint rows to HLTV names over every map's metadata, so 78 of the 250 maps' fingerprint CSVs
no longer carry the names the 250-map run read, and the new maps have no full tick table. The 250-map
run's cache (data/full_dataset/tick_features/observations_v2.pkl) still holds, per map, the observations,
features and tick vectors that run used. load() returns them in load_observations()' order (the
fingerprint CSV paths sorted), keeping only the 250 ok maps of experiments/full_dataset/manifest.csv, and
checks that every one is there.
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
CACHE = ROOT / "data" / "full_dataset" / "tick_features" / "observations_v2.pkl"
MANIFEST = ROOT / "experiments" / "full_dataset" / "manifest.csv"


def keys() -> list[str]:
    manifest = pd.read_csv(MANIFEST)
    ok = manifest[manifest["status"].str.startswith("ok")]
    return sorted(ok["match"] + "__" + ok["map_game"], key=lambda k: f"{k}.csv")


def load(*_args, **_kwargs) -> tuple[pd.DataFrame, pd.DataFrame, list[dict]]:
    """Drop-in for tick_features' load_observations() on the 250 maps (its arguments are ignored)."""
    cache = pd.read_pickle(CACHE)
    wanted = keys()
    missing = [k for k in wanted if k not in cache]
    if missing:
        raise RuntimeError(f"{len(missing)} of the 250 maps are not in {CACHE}")
    rows, base, tick = [], [], []
    for k in wanted:
        _, vectors, obs, features = cache[k]
        if obs.empty:
            continue
        rows.append(obs)
        base.append(features)
        tick.extend(vectors[player] for player in obs["player"])
    return pd.concat(rows, ignore_index=True), pd.concat(base, ignore_index=True), tick
