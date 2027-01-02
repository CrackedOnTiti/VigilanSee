# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Part 1 of experiments/full_dataset_all/: stream every usable demo, extract, keep per-map products.

Source: blanchon/opencs2_dataset_demo at the pinned revision of experiments/full_dataset/fetch.py
(CC BY 4.0, "HLTV CS2 Demos Dataset, by blanchon"). Maps: data/full_dataset/selection_all.csv, written by
`experiments/full_dataset/select.py --all` (every demo with two rosters of 5 or 6 players, held-out
events refused).

Disk. A map's tick table is about 21 MB, its raw mouse fields about 4 MB and its frame fields about 5 MB:
about 58 GB for 1,935 maps, on a disk with under 10 GB free. So for a NEW map (not one of the 283 maps
of experiments/full_dataset/manifest.csv) the full tick table and the raw fields are deleted once its
per-map products are written. Kept per map: events.parquet and demo.parquet of the tick tables (small,
read by the analyses), the fingerprints CSV, and the products below. The 283 earlier maps keep every file
they had; their products are computed from those files, without a download.

Set aside before any download, and counted in products.csv: a file whose name ends in -pN (N a number),
one part of a map split over several files (5 in the selection, 4 without their other part in the
dataset). The 250-map pipeline takes one whole map per file and reads ticks.parquet, never a part; joining
parts would change that unit. An earlier map without a tick table stays set aside, as in the 250-map run,
and is not listed again.

Per map, at most WORKERS at a time, in a process of its own:
1. new maps only: download at the pinned revision, check size and sha256 against the Hub's LFS entry,
   set the file date to the HLTV match date, then, unchanged:
     ml/ticks/extract_ticks.py extract_one        tick tables         data/full_dataset/ticks/
     experiments/tick_features/fingerprints.py    habits,buy with command buttons   data/full_dataset/fingerprints/
     experiments/mouse_sensitivity/extract.py     raw mouse fields
     experiments/hardware_fingerprint/extract.py  client frame fields
   and fetch.check() on the tick tables and fingerprints: its outcome is the map's status, as in fetch.py
   (a map with no team name fails it and may be named later by manifest.py);
2. every map whose tick table is on disk: the per-map step of each analysis, each its own function,
   called unchanged on the tick tables and raw fields:
     tick_vectors/<id>.pkl         experiments/tick_features/run.py tick_vectors()
     mouse_estimates/<id>.pkl      experiments/mouse_sensitivity/run.py map_estimates(), every player
     hardware_estimates/<id>.pkl   experiments/hardware_fingerprint/run.py map_ticks(), then
                                   frames.estimates() per player as its main() does
     cells_v2/<id>.pkl             experiments/weapon_context/cells.py map_records()
     counts/<id>.csv               ml/counts.py map_vectors() and map_table(), read from commit
                                   COUNTS_COMMIT of feat/benchmark-distance-features (not on this branch)
   (<id> = <match folder>__<map_game>, the key of ml/ticks, all under data/full_dataset/);
3. new maps only: delete the demo, ticks.parquet and the raw fields; then write the fetch.py record
   (done/<id>.json, last, so manifest.py never sees a map in progress) and the raw record
   (raw_done/<id>.json, the stream_raw.py format).
A map is complete when its products record (products_done/<id>.json) says "ok". A rerun skips complete
maps and starts every other new map again from the download. A failed download is recorded and retried.
Held-out names are refused before any download (event, match folder, file path), as in fetch.py.
The 33 earlier maps set aside by manifest.py (no team name) stay set aside: they are skipped.

Usage (repo root): uv run experiments/full_dataset_all/stream.py [--workers 3] [--limit N]
"""
import argparse
import datetime as dt
import importlib.util
import json
import os
import pickle
import re
import subprocess
import sys
import time
import types
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / "experiments"
BASE = ROOT / "data" / "full_dataset"
SELECTION = BASE / "selection_all.csv"
OLD_MANIFEST = EXP / "full_dataset" / "manifest.csv"
TICKS, FINGERPRINTS, DEMOS = BASE / "ticks", BASE / "fingerprints", BASE / "demos"
DONE, RAW_DONE, PRODUCTS_DONE = BASE / "done", BASE / "raw_done", BASE / "products_done"
MOUSE_RAW, FRAMES_RAW = BASE / "mouse_sensitivity", BASE / "hardware_fingerprint"
VECTORS, MOUSE_EST, HW_EST = BASE / "tick_vectors", BASE / "mouse_estimates", BASE / "hardware_estimates"
CELLS, COUNTS = BASE / "cells_v2", BASE / "counts"
COUNTS_COMMIT = "f764f7cb7eb35495aa0ae327442d6a345951bd87"
WORKERS = 3
_MODULES = None


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _counts_module():
    """ml/counts.py at COUNTS_COMMIT, run from its own path so its imports resolve as on its branch."""
    source = subprocess.run(["git", "-C", str(ROOT), "show", f"{COUNTS_COMMIT}:ml/counts.py"],
                            check=True, capture_output=True, text=True).stdout
    module = types.ModuleType("ml_counts")
    module.__file__ = str(ROOT / "ml" / "counts.py")
    exec(compile(source, module.__file__, "exec"), module.__dict__)  # noqa: S102  pinned repo code
    return module


def modules() -> types.SimpleNamespace:
    """Loaded once per worker process."""
    global _MODULES
    if _MODULES is None:
        sys.path.insert(0, str(ROOT / "ml" / "ticks"))
        sys.path.insert(0, str(EXP / "tick_features"))
        fetch = _load("full_dataset_fetch", EXP / "full_dataset" / "fetch.py")
        mouse_x = _load("mouse_extract", EXP / "mouse_sensitivity" / "extract.py")
        frames_x = _load("frames_extract", EXP / "hardware_fingerprint" / "extract.py")
        mouse = _load("mouse_run", EXP / "mouse_sensitivity" / "run.py")
        hw = _load("hardware_run", EXP / "hardware_fingerprint" / "run.py")
        cells = _load("weapon_cells", EXP / "weapon_context" / "cells.py")
        mouse.CACHE, mouse.tf.TICKS = MOUSE_RAW, TICKS
        hw.CACHE, hw.tf.TICKS = FRAMES_RAW, TICKS
        _MODULES = types.SimpleNamespace(fetch=fetch, mouse_x=mouse_x, frames_x=frames_x, mouse=mouse,
                                         hw=hw, cells=cells, counts=_counts_module())
    return _MODULES


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def _json(path: Path, record: dict) -> None:
    _write(path, (json.dumps(record, indent=1) + "\n").encode())


def fetch_new(m, row: dict, lfs: dict, match: str, stem: str, key: str) -> tuple[dict, dict]:
    """Download, check, extract (step 1). Returns the fetch.py record and the raw record."""
    folder = DEMOS / match
    folder.mkdir(parents=True, exist_ok=True)
    dem = folder / f"{stem}.dem"
    start = time.time()
    info = {"dataset": m.fetch.DATASET, "revision": m.fetch.REVISION, "license": m.fetch.LICENSE,
            "file_path": row["file_name"], "match": match, "map_game": stem, "hltv_match_id": row["match_id"],
            "event": row["event"], "team1": row["team1"], "team2": row["team2"],
            "match_date": str(row["match_date"]), "map": row["map_name"], "patch": row["patch_version"],
            "players": row["names"], "size": lfs["size"], "sha256": lfs["sha256"]}
    raw = {"demo_id": key, "status": "ok"}
    try:
        size, sha = m.fetch.download(row["file_name"], dem)
        if sha != lfs["sha256"] or size != lfs["size"]:
            raise ValueError(f"hash or size differs from the Hub: {size} {sha}")
        stamp = pd.Timestamp(row["match_date"]).timestamp()
        os.utime(dem, (stamp, stamp))
        fetched = time.time()
        raw["download_s"] = info["download_s"] = round(fetched - start, 1)
        m.fetch.extract_ticks.extract_one(dem, TICKS)
        m.fetch.fingerprints.extract_one(dem, FINGERPRINTS, command_buttons=True)
        info["extract_s"] = round(time.time() - fetched, 1)
        try:
            info |= {**m.fetch.check(match, stem), "status": "ok"}
        except Exception as error:  # as fetch.py: the outputs stay, the map is failed (may be named later)
            info["status"] = f"failed: {type(error).__name__}: {error}"
        t0 = time.time()
        table, header = m.mouse_x.extract(dem)
        MOUSE_RAW.mkdir(parents=True, exist_ok=True)
        table.to_parquet(MOUSE_RAW / f"{key}.parquet", index=False)
        raw |= {"mouse_rows": len(table), "patch_version": header["patch_version"],
                "mouse_s": round(time.time() - t0, 1)}
        del table
        t0 = time.time()
        ticks = pd.read_parquet(TICKS / match / stem / "ticks.parquet", columns=["tick"])["tick"]
        n_ticks = int(pd.read_parquet(TICKS / match / stem / "demo.parquet")["n_ticks"].iloc[0])
        table = m.frames_x.extract(dem, int(ticks.max()) if len(ticks) else n_ticks)
        FRAMES_RAW.mkdir(parents=True, exist_ok=True)
        table.to_parquet(FRAMES_RAW / f"{key}.parquet", index=False)
        raw |= {"frame_rows": len(table), "frames_s": round(time.time() - t0, 1)}
    except Exception as error:
        message = f"failed: {type(error).__name__}: {error}"[:300]
        raw["status"] = message
        if not str(info.get("status", "")).startswith(("ok", "failed")):
            info["status"] = message
    finally:  # the match folder stays: another worker may be writing a map of the same match into it
        dem.unlink(missing_ok=True)
        dem.with_suffix(".part").unlink(missing_ok=True)
    return info, raw


def products(m, match: str, stem: str, key: str) -> dict:
    """Step 2: every analysis's per-map product, from the tick tables and raw fields on disk."""
    folder = TICKS / match / stem
    start = time.time()
    _write(VECTORS / f"{key}.pkl", pickle.dumps(m.mouse.tf.tick_vectors(folder)))
    t = pd.read_parquet(folder / "ticks.parquet", columns=["steamid"])["steamid"].astype(str)
    sids = pd.Series(sorted(t.unique()))
    sids.index = sids.to_numpy()
    estimates, cover, names = m.mouse.map_estimates(key, sids, TICKS, MOUSE_RAW)
    _write(MOUSE_EST / f"{key}.pkl", pickle.dumps({"estimates": {e["obs"]: e for e in estimates},
                                                    "cover": cover, "names": names}))
    ticks, cover, team_of, name_of = m.hw.map_ticks(key)
    by_player = dict(tuple(ticks.groupby("steamid", sort=False)))
    found = {sid: m.hw.fr.estimates(g["fps"].to_numpy(), g["scene"].to_numpy()) for sid, g in by_player.items()}
    _write(HW_EST / f"{key}.pkl", pickle.dumps({"estimates": found, "cover": cover, "teams": team_of,
                                                 "names": name_of}))
    _write(CELLS / f"{key}.pkl", pickle.dumps(m.cells.map_records(folder)))
    COUNTS.mkdir(parents=True, exist_ok=True)
    m.counts.map_table(m.counts.map_vectors(folder)).to_csv(COUNTS / f"{key}.csv", index=False)
    return {"products_s": round(time.time() - start, 1)}


SPLIT_PART = re.compile(r"-p\d+$")  # ml/ticks/transform.py DemoId: the -pN part of a split map
SPLIT_STATUS = "set aside: part of a split map (-pN file), not a whole map"


def process(task: tuple[dict, dict, bool]) -> str:
    row, lfs, old = task
    m = modules()
    match, stem = m.fetch.local_names(pd.Series(row))
    key = f"{match}__{stem}"
    for text in (row["event"], match, row["file_name"]):
        if m.fetch.HELD_OUT.search(str(text)):
            raise SystemExit(f"held-out map refused: {text}")
    record = PRODUCTS_DONE / f"{key}.json"
    if record.exists() and json.loads(record.read_text())["status"] == "ok":
        return f"{key}: already done"
    start = time.time()
    status = {"demo_id": key, "old": old, "status": "ok", "downloaded_bytes": 0}
    if SPLIT_PART.search(Path(row["file_name"]).stem):
        status |= {"status": SPLIT_STATUS, "seconds": 0.0}
        _json(record, status)
        return f"{key}: {SPLIT_STATUS}"
    if old:
        if not (TICKS / match / stem / "ticks.parquet").exists():
            return f"{key}: set aside earlier, skipped"
        info = raw = None
    else:
        info, raw = fetch_new(m, row, lfs, match, stem, key)
        status["downloaded_bytes"] = lfs["size"] if "download_s" in raw else 0
        if raw["status"] != "ok":
            status["status"] = raw["status"]
    try:
        if status["status"] == "ok":
            status |= products(m, match, stem, key)
    except Exception as error:  # recorded; the map is started again on a rerun
        status["status"] = f"failed: {type(error).__name__}: {error}"[:300]
    finally:
        if not old:
            (TICKS / match / stem / "ticks.parquet").unlink(missing_ok=True)
            (MOUSE_RAW / f"{key}.parquet").unlink(missing_ok=True)
            (FRAMES_RAW / f"{key}.parquet").unlink(missing_ok=True)
    status["seconds"] = round(time.time() - start, 1)
    if not old:
        _json(RAW_DONE / f"{key}.json", raw)
        if status["status"] == "ok" or not str(info["status"]).startswith("ok"):
            _json(DONE / f"{key}.json", info)  # last: manifest.py reads only finished maps
    _json(record, status)
    return f"{key}: {status['status']} (fetch: {info['status'] if info else 'earlier'}), {status['seconds']:.0f}s"


def tasks(limit: int | None) -> list[tuple[dict, dict, bool]]:
    fetch = modules().fetch
    selection = pd.read_csv(SELECTION, dtype={"match_id": str, "patch_version": str})
    tree = {x["path"]: x["lfs"] for x in json.loads(fetch.TREE.read_text()) if x.get("lfs")}
    old = pd.read_csv(OLD_MANIFEST)
    old = set(old["match"] + "__" + old["map_game"])
    out = []
    for _, row in selection.iterrows():
        lfs = tree[row["file_name"]]
        names = ";".join(p.split("=")[0] for p in row["players"].split(";"))  # public names only
        r = {**row.drop("players").to_dict(), "names": names}
        match, stem = fetch.local_names(pd.Series(r))
        key = f"{match}__{stem}"
        done = PRODUCTS_DONE / f"{key}.json"
        if done.exists() and json.loads(done.read_text())["status"] in ("ok", SPLIT_STATUS):
            continue
        if key in old and not (TICKS / match / stem / "ticks.parquet").exists():
            continue  # set aside in the 250-map run (no tick table): stays set aside, as the module text says
        out.append((r, {"sha256": lfs["oid"], "size": lfs["size"]}, key in old))
    return out[:limit]


def main() -> None:
    cli = argparse.ArgumentParser(description="Stream every usable demo and keep per-map products.")
    cli.add_argument("--workers", type=int, default=WORKERS)
    cli.add_argument("--limit", type=int, help="the next N maps not yet complete")
    args = cli.parse_args()
    os.chdir(ROOT)  # fetch.py's paths are relative to the repo root
    todo = tasks(args.limit)
    print(f"{len(todo)} maps ({sum(o for *_, o in todo)} earlier), {args.workers} at a time, "
          f"{dt.datetime.now(dt.UTC):%Y-%m-%d %H:%M} UTC", flush=True)
    with ProcessPoolExecutor(args.workers) as pool:
        for i, line in enumerate(pool.map(process, todo), 1):
            print(f"{i}/{len(todo)} {line}", flush=True)


if __name__ == "__main__":
    main()
