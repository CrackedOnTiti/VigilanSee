# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Part 0 of the follow-ups: stream the 250 usable maps once more, for the experiments that read raw demos.

The tick tables, count vectors and fingerprints of data/full_dataset/ were still on disk, so they are not
rebuilt. Two experiments read fields that the tick tables do not hold:
  mouse_sensitivity     experiments/mouse_sensitivity/extract.py extract(): raw mouse input and scope state
  hardware_fingerprint  experiments/hardware_fingerprint/extract.py extract(): client frame timestamps
Both functions are imported and called unchanged, on each demo, while it is on disk. crosshair.py reads
no demo on these tables (they hold btn_attack, legacy_btn_attack and has_command), so it needs no stream.

Per map of experiments/full_dataset/manifest.csv with an "ok" status, at most WORKERS at a time: download
from the dataset at the pinned revision (fetch.py's download, the same retries), check size and sha256
against the manifest, set the file date to the HLTV match date, run both extractions, delete the demo.
Writes, under data/ (never committed):
  data/full_dataset/mouse_sensitivity/<demo_id>.parquet and headers.csv
  data/full_dataset/hardware_fingerprint/<demo_id>.parquet
  data/full_dataset/raw_done/<demo_id>.json   one record per map (sizes, rows, seconds, status)
and, committed, experiments/full_dataset/followups/stream_raw.csv: the same records in one table.
demo_id = <match folder>__<map_game>, the key of ml/ticks. Refuses any held-out name. Rerun to retry.

Usage (repo root): uv run experiments/full_dataset/followups/stream_raw.py [--workers 2] [--limit N]
"""
import argparse
import datetime as dt
import importlib.util
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
MANIFEST = HERE.parent / "manifest.csv"
BASE = ROOT / "data" / "full_dataset"
DEMOS, TICKS = BASE / "demos", BASE / "ticks"
MOUSE, FRAMES, DONE = BASE / "mouse_sensitivity", BASE / "hardware_fingerprint", BASE / "raw_done"
RECORDS = Path(__file__).resolve().parent / "stream_raw.csv"
WORKERS = 2


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def modules():
    sys.path.insert(0, str(ROOT / "ml" / "ticks"))
    sys.path.insert(0, str(ROOT / "experiments" / "tick_features"))
    fetch = _load("full_dataset_fetch", HERE.parent / "fetch.py")
    mouse = _load("mouse_extract", ROOT / "experiments" / "mouse_sensitivity" / "extract.py")
    frames = _load("frames_extract", ROOT / "experiments" / "hardware_fingerprint" / "extract.py")
    return fetch, mouse, frames


def rows() -> list[dict]:
    table = pd.read_csv(MANIFEST)
    table = table[table["status"].str.startswith("ok")]
    out = []
    for r in table.to_dict("records"):
        out.append(r | {"demo_id": f"{r['match']}__{r['map_game']}"})
    return out


def process(row: dict) -> dict:
    fetch, mouse, frames = modules()
    for text in (row["file_path"], row["match"], row["event"]):
        if fetch.HELD_OUT.search(str(text)):
            raise ValueError(f"held-out name refused: {text}")
    record = {"demo_id": row["demo_id"], "status": "ok"}
    dem = DEMOS / row["match"] / f"{row['map_game']}.dem"
    dem.parent.mkdir(parents=True, exist_ok=True)
    start = time.time()
    try:
        size, sha = fetch.download(row["file_path"], dem)
        if size != int(row["size"]) or sha != row["sha256"]:
            raise ValueError(f"size {size} or sha256 {sha} differs from the manifest")
        stamp = dt.datetime.fromisoformat(row["match_date"]).timestamp()
        os.utime(dem, (stamp, stamp))
        record["download_s"] = round(time.time() - start, 1)
        t0 = time.time()
        table, header = mouse.extract(dem)
        table.to_parquet(MOUSE / f"{row['demo_id']}.parquet", index=False)
        record |= {"mouse_rows": len(table), "patch_version": header["patch_version"],
                   "mouse_s": round(time.time() - t0, 1)}
        del table
        t0 = time.time()
        folder = TICKS / row["match"] / row["map_game"]
        ticks = pd.read_parquet(folder / "ticks.parquet", columns=["tick"])["tick"]
        n_ticks = int(pd.read_parquet(folder / "demo.parquet")["n_ticks"].iloc[0])
        table = frames.extract(dem, int(ticks.max()) if len(ticks) else n_ticks)
        table.to_parquet(FRAMES / f"{row['demo_id']}.parquet", index=False)
        record |= {"frame_rows": len(table), "frames_s": round(time.time() - t0, 1)}
    except Exception as error:  # one bad map must not stop the run: it is recorded and retried
        record["status"] = f"failed: {type(error).__name__}: {error}"[:300]
    finally:
        dem.unlink(missing_ok=True)
        dem.with_suffix(".part").unlink(missing_ok=True)
    (DONE / f"{row['demo_id']}.json").write_text(json.dumps(record, indent=1) + "\n")
    return record


def write_headers() -> int:
    records = [json.loads(p.read_text()) for p in sorted(DONE.glob("*.json"))]
    ok = [r for r in records if r["status"] == "ok"]
    pd.DataFrame([{"demo_id": r["demo_id"], "patch_version": r["patch_version"]} for r in ok]).to_csv(
        MOUSE / "headers.csv", index=False)
    return len(ok)


def write_records() -> None:
    """The per-map records, committed: map id, status, seconds and row counts (no player in them)."""
    records = [json.loads(p.read_text()) for p in sorted(DONE.glob("*.json"))]
    pd.DataFrame(records).to_csv(RECORDS, index=False)


def main(workers: int, limit: int | None) -> None:
    for folder in (MOUSE, FRAMES, DONE, DEMOS):
        folder.mkdir(parents=True, exist_ok=True)
    todo = []
    for row in rows():
        done = DONE / f"{row['demo_id']}.json"
        if done.exists() and json.loads(done.read_text())["status"] == "ok":
            continue
        todo.append(row)
    todo = todo[:limit] if limit else todo
    print(f"{len(todo)} map(s) to stream, {workers} at a time", flush=True)
    with ProcessPoolExecutor(workers) as pool:
        for i, record in enumerate(pool.map(process, todo), 1):
            print(f"{i}/{len(todo)} {record['demo_id']}: {record['status']} "
                  f"{record.get('mouse_rows', '')} {record.get('frame_rows', '')}", flush=True)
    print(f"{write_headers()} maps with both raw extractions")
    write_records()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Stream the 250 maps for the raw-demo experiments.")
    cli.add_argument("--workers", type=int, default=WORKERS)
    cli.add_argument("--limit", type=int, default=None)
    args = cli.parse_args()
    main(args.workers, args.limit)
