# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""The weapon-cell records of every usable map again, with the rules of the current cells.py.

stream.py wrote cells_v2/<id>.pkl with cells.py map_records() as it was then: bursts joined shots
exactly 32 ticks apart, and shots after the round end counted. cells.py now cuts bursts strictly under
32 ticks and keeps only shots on live, alive ticks. The records hold the result of those rules, so they
must be built again from the tick tables, and stream.py deleted the tick tables of the new maps.

For each map with an "ok" products record (products_done/<id>.json):
- earlier map (tick table still in data/full_dataset/ticks/): map_records() on it;
- new map: download at the pinned revision, check size and sha256 against the Hub's LFS entry, set the
  file date to the match date (stream.py fetch_new, same code), extract with ml/ticks/extract_ticks.py
  extract_one into a scratch folder, map_records() on it, then delete the demo and the scratch tables.
The record goes to cells_v3/<id>.pkl (written last, so a rerun skips complete maps). Nothing else of
data/full_dataset/ is written. Held-out names are refused before any download, as in stream.py.

Usage (repo root): uv run experiments/full_dataset_all/cells_stream.py [--workers 3] [--limit N]
"""
import argparse
import datetime as dt
import importlib.util
import json
import os
import pickle
import shutil
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("full_dataset_all_stream", HERE / "stream.py")
st = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(st)

CELLS = st.BASE / "cells_v3"
SCRATCH = st.BASE / "cells_scratch"  # tick tables of one new map while its record is built


def process(task: tuple[dict, dict, bool]) -> str:
    row, lfs, old = task
    m = st.modules()
    match, stem = m.fetch.local_names(pd.Series(row))
    key = f"{match}__{stem}"
    for text in (row["event"], match, row["file_name"]):
        if m.fetch.HELD_OUT.search(str(text)):
            raise SystemExit(f"held-out map refused: {text}")
    out = CELLS / f"{key}.pkl"
    if out.exists():
        return f"{key}: already done"
    start = time.time()
    if old:
        st._write(out, pickle.dumps(m.cells.map_records(st.TICKS / match / stem)))
        return f"{key}: ok (earlier), {time.time() - start:.0f}s"
    scratch = SCRATCH / key
    dem = scratch / "demos" / match / f"{stem}.dem"
    dem.parent.mkdir(parents=True, exist_ok=True)
    try:
        size, sha = m.fetch.download(row["file_name"], dem)
        if sha != lfs["sha256"] or size != lfs["size"]:
            raise ValueError(f"hash or size differs from the Hub: {size} {sha}")
        stamp = pd.Timestamp(row["match_date"]).timestamp()
        os.utime(dem, (stamp, stamp))
        m.fetch.extract_ticks.extract_one(dem, scratch / "ticks")
        record = m.cells.map_records(scratch / "ticks" / match / stem)
        st._write(out, pickle.dumps(record))
        return f"{key}: ok, {time.time() - start:.0f}s"
    except Exception as error:  # recorded in the log; the map is started again on a rerun
        return f"{key}: failed: {type(error).__name__}: {error}"[:300]
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def tasks(limit: int | None) -> list[tuple[dict, dict, bool]]:
    fetch = st.modules().fetch
    selection = pd.read_csv(st.SELECTION, dtype={"match_id": str, "patch_version": str})
    tree = {x["path"]: x["lfs"] for x in json.loads(fetch.TREE.read_text()) if x.get("lfs")}
    out = []
    for _, row in selection.iterrows():
        match, stem = fetch.local_names(row)
        key = f"{match}__{stem}"
        done = st.PRODUCTS_DONE / f"{key}.json"
        if not done.exists() or (CELLS / f"{key}.pkl").exists():
            continue
        status = json.loads(done.read_text())
        if status["status"] != "ok":
            continue
        lfs = tree[row["file_name"]]
        r = row.drop("players").to_dict()
        out.append((r, {"sha256": lfs["oid"], "size": lfs["size"]}, bool(status["old"])))
    return out[:limit]


def main() -> None:
    cli = argparse.ArgumentParser(description="Build the weapon-cell records again with the current rules.")
    cli.add_argument("--workers", type=int, default=st.WORKERS)
    cli.add_argument("--limit", type=int, help="the next N maps not yet done")
    args = cli.parse_args()
    os.chdir(st.ROOT)  # fetch.py's paths are relative to the repo root
    todo = tasks(args.limit)
    print(f"{len(todo)} maps ({sum(o for *_, o in todo)} earlier), {args.workers} at a time, "
          f"{dt.datetime.now(dt.UTC):%Y-%m-%d %H:%M} UTC", flush=True)
    with ProcessPoolExecutor(args.workers) as pool:
        for i, line in enumerate(pool.map(process, todo), 1):
            print(f"{i}/{len(todo)} {line}", flush=True)


if __name__ == "__main__":
    main()
