"""Compare placement, fire mode and moving pitch on the development maps (#162)."""

import argparse
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import run
from crosshair_inputs import CLASSES, EVENT_COLUMNS, extract, tick_columns
from crosshair_score import score

KEY = ["mapid", "id"]
HELD_OUT = r"(?i)singapore|major|heldout"  # experiments/full_dataset/fetch.py
# Hash of the sorted development fingerprint stems, one per line. Fail before reading a demo.
DEVELOPMENT = "92da8726952bbcd7565d467da9209113ea2d639cc73c5d5d5ee5a4be9c546f56"


def inventory(fingerprints, full_dataset=False):
    names = sorted(p.stem for p in fingerprints.glob("*.csv"))
    if full_dataset:  # the usable maps of experiments/full_dataset/manifest.csv, exactly
        table = pd.read_csv(run.FULL_OUT / "manifest.csv")
        ok = table[table.status.str.startswith("ok")]
        if names != sorted(ok.match + "__" + ok.map_game):
            raise ValueError("Expected the usable maps of experiments/full_dataset/manifest.csv")
        held = ok[["event", "match", "file_path"]].apply(lambda c: c.str.contains(HELD_OUT)).any(axis=1)
        if held.any():  # same rule as experiments/full_dataset/fetch.py
            raise ValueError("A held-out map is in the full-dataset manifest")
        return names
    if hashlib.sha256(("\n".join(names) + "\n").encode()).hexdigest() != DEVELOPMENT:
        raise ValueError("Expected the 14 development fingerprints")
    return names


def episodes(shots, press, deaths, *, cone=5, gap=24, strict=False, previous=False):
    """Acquire the nearest angular target. Never join separate presses by time alone."""
    pool = shots[(shots.angle <= cone) & (shots.fallback.eq(False) | previous)]
    target = pool.sort_values([*KEY, "angle", "steamid_v"]).drop_duplicates(KEY)
    s = shots.drop_duplicates(KEY).drop(columns=["angle", "dist", "steamid_v", "fallback"])
    s = s.merge(press, on=KEY, how="outer", validate="1:1", indicator=True)
    if not s.pop("_merge").eq("both").all():
        raise ValueError("Shot and press keys differ")
    s = s.merge(target[[*KEY, "steamid_v", "angle", "dist"]], on=KEY, how="left", validate="1:1")
    s = s.sort_values(["mapid", "round", "steamid", "tick", "id"]).reset_index(drop=True)
    keys = s[["mapid", "round", "steamid", "press", "weapon"]]
    new = (
        ~keys.eq(keys.shift()).all(axis=1) | s.tick.diff().gt(gap) | ~s.held | ~s.held.shift(fill_value=False)
    )
    if not strict:
        s["steamid_v"] = s.groupby(new.cumsum()).steamid_v.ffill()
    s = s.merge(deaths, on=["mapid", "round", "steamid_v"], how="left", validate="m:1")
    s.loc[s.tick.gt(s.death), "steamid_v"] = None
    start = new | s.steamid_v.ne(s.steamid_v.shift()).fillna(True)
    s["length"] = s.groupby(start.cumsum()).tick.transform("size")
    h = s[start & s.steamid_v.notna()].copy()
    h["mode"] = np.select([h.length == 1, h.length >= 5], ["tap", "spray"], default="burst")
    return h


def profile(keys, h, moving, classes, *, low=600, high=1200):
    """Return distances' inputs in baseline order and counts for each player on each map."""
    h = h.copy()
    h["class"] = h.weapon.map(classes)
    h["band"] = np.select([h.dist < low, h.dist < high], ["near", "mid"], default="far")
    ids = ["mapid", "steamid"]
    moving = moving.set_index(ids)
    index = {key: i for i, key in enumerate(keys)}
    v = {k: [{} for _ in keys] for k in ("moving", "placement", "mode")}
    support = pd.DataFrame(keys, columns=ids).set_index(ids)
    support["moving_ticks"] = moving["n"]
    for key, i in index.items():
        if key in moving.index:
            v["moving"][i]["pitch"] = moving.loc[key, ["median", "iqr"]].to_numpy(float)
    for field in ("class", "band"):
        groups = h.groupby([*ids, field], observed=True)
        support = support.join(groups.size().unstack().add_prefix(field + "_"))
        for (m, player, category), rows in groups:
            if (m, player) not in index:
                continue
            i = index[m, player]
            if field == "class":
                a, b, c = np.quantile(rows.angle, [0.25, 0.5, 0.75])
                v["placement"][i][category] = np.array([b, c - a])
            else:
                counts = rows["mode"].value_counts().reindex(["tap", "burst", "spray"], fill_value=0)
                v["mode"][i][category] = counts.to_numpy() / len(rows)
    return v, support.fillna(0).astype(int).reset_index()


def main(ticks, fingerprints, demos, out, full_dataset=False, cache=None):

    names = inventory(fingerprints, full_dataset)
    columns = tick_columns(ticks.joinpath(*name.split("__", 1), "ticks.parquet") for name in names)
    frames = []
    for i, name in enumerate(names):
        match, game = name.split("__", 1)
        folder = ticks / match / game
        frames.append(
            extract(
                pd.read_parquet(folder / "ticks.parquet", columns=columns),
                pd.read_parquet(folder / "events.parquet", columns=EVENT_COLUMNS),
                demos / match / (game + ".dem"),
                i,
            )
        )
        print(f"Read map {i + 1}/{len(names)}", flush=True)
    shots, command, stored, deaths, moving, original = [
        pd.concat(parts, ignore_index=True) for parts in zip(*frames, strict=True)
    ]
    obs, features, tick = run.load_observations(ticks, fingerprints, cache or out / "cache")
    keys = [(names.index(r.demo), str(r.player)) for r in obs.itertuples()]
    variants, counts = {}, []
    for label, options in [
        ("command", {}),
        ("stored", {}),
        ("strict", {"strict": True}),
        ("previous", {"previous": True}),
        ("cone3", {"cone": 3}),
        ("cone8", {"cone": 8}),
        ("gap16", {"gap": 16}),
        ("gap32", {"gap": 32}),
        ("bands500", {}),
        ("bands700", {}),
    ]:
        old = label == "stored"
        h = episodes(shots, stored if old else command, deaths, **options)
        low = {"bands500": 500, "bands700": 700}.get(label, 600)
        variants[label], support = profile(
            keys, h, original if old else moving, CLASSES, low=low, high=low * 2
        )
        counts.append(support.assign(source=label))
        print(label, len(h), flush=True)

    result = score(obs, features, tick, variants)
    out.mkdir(parents=True, exist_ok=True)
    pd.concat(counts).to_csv(out / "support.csv", index=False)
    result.to_csv(out / "scores.csv", index=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ticks", type=Path, default=run.TICKS)
    cli.add_argument("--fingerprints", type=Path, default=run.FINGERPRINTS)
    cli.add_argument("--demos", type=Path, default=Path("data/demos"))
    cli.add_argument("--out", type=Path, default=Path("data/crosshair"))
    cli.add_argument("--full-dataset", action="store_true",
                     help="the 250 usable maps of experiments/full_dataset/ (needs no demo: the tick "
                     "tables have legacy_btn_attack); writes data/full_dataset/crosshair/")
    args = cli.parse_args()
    if args.full_dataset:
        run.use_full_dataset(Path("experiments/tick_features"))  # inputs and transfers
        main(run.TICKS, run.FINGERPRINTS, args.demos, Path("data/full_dataset/crosshair"), True, run.CACHE)
    else:
        main(args.ticks, args.fingerprints, args.demos, args.out)
