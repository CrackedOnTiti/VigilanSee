# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "scikit-learn==1.10.0"]
# ///
"""Recompute the tick vectors of the corpus maps with the current experiments/tick_features/run.py.

The corpus keeps each map's tick vectors (tick_vectors/<id>.pkl, written by
experiments/full_dataset_all/stream.py) but not its ticks table. When run.tick_vectors changes, the
vectors must be computed again from the demo. For each map that build.py would read, this script:

  1. downloads the demo at the dataset revision recorded in done/<id>.json, and checks its size and
     sha256 against that record (or, for the early records without them, against the Hub listing
     in <corpus>/tree.json: size and LFS sha256);
  2. extracts the tables with vigilansee-extract, which writes the same tables as
     ml/ticks/extract_ticks.py (vigilansee-extract/README.md, "Same output as extract_ticks.py");
  3. computes run.tick_vectors on them and writes <out>/<id>.pkl;
  4. deletes the demo and the tables.

Maps already in <out> are skipped, so an interrupted run can be started again. Held-out maps are
refused. <out>/report.csv has one row per map: timings, and whether each group's vectors equal the
old ones in <corpus>/tick_vectors (same players, same values).

Usage (repo root, after cargo build --release -p vigilansee-extract):
  uv run vigilansee-core/reference/tick_vectors.py --corpus data/full_dataset \
      --out data/full_dataset/tick_vectors_v3 [--work tmp/tick_vectors] [--workers 3] [--limit N]
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import os
import pickle
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
HELD_OUT = re.compile(r"singapore|held_?out", re.IGNORECASE)
GROUPS = ["jump", "movement", "inspect"]
EXTRACT = ROOT / "target/release/vigilansee-extract"
CHUNK = 1 << 20
RETRIES, BACKOFF_S = 5, 30
REPORT = ["map", "status", "players", "download_s", "extract_s", "vectors_s",
          *(f"{g}_same" for g in GROUPS), "movement_transitions_old", "movement_transitions_new"]

_spec = importlib.util.spec_from_file_location("tick_features_run", ROOT / "experiments/tick_features/run.py")
tf = importlib.util.module_from_spec(_spec)
sys.path.insert(0, str(ROOT / "ml"))
_spec.loader.exec_module(tf)


def maps(corpus: Path) -> list[str]:
    """The map ids build.py reads: a fingerprint CSV, its old vectors and its demo table."""
    out = []
    for path in sorted((corpus / "fingerprints").glob("*.csv")):
        if HELD_OUT.search(path.stem):
            raise SystemExit(f"refusing a held-out map: {path.name}")
        demo = corpus.joinpath("ticks", *path.stem.split("__", 1), "demo.parquet")
        if (corpus / "tick_vectors" / f"{path.stem}.pkl").is_file() and demo.is_file():
            out.append(path.stem)
    return out


def download(record: dict, dest: Path) -> None:
    url = (f"https://huggingface.co/datasets/{record['dataset']}/resolve/{record['revision']}/"
           f"{quote(record['file_path'], safe='/')}")
    for attempt in range(1, RETRIES + 1):
        try:
            digest, size = hashlib.sha256(), 0
            with urllib.request.urlopen(url, timeout=120) as response, dest.open("wb") as out:
                while chunk := response.read(CHUNK):
                    digest.update(chunk)
                    out.write(chunk)
                    size += len(chunk)
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == RETRIES:
                raise
            time.sleep(BACKOFF_S * attempt)
    if size != record["size"] or digest.hexdigest() != record["sha256"]:
        raise ValueError(f"size or sha256 differs from done/: {size} {digest.hexdigest()}")


def same(old: dict, new: dict, group: str) -> bool:
    return old.keys() == new.keys() and all(np.array_equal(old[p][group], new[p][group]) for p in old)


def checked(record: dict, corpus: Path) -> dict:
    """The record with its size and sha256, from the Hub listing when the record has none."""
    if "size" in record and "sha256" in record:
        return record
    listed = {e["path"]: e for e in json.loads((corpus / "tree.json").read_text())}
    entry = listed[record["file_path"]]
    return {**record, "size": entry["size"], "sha256": entry["lfs"]["oid"]}


def one(key: str, corpus: Path, out: Path, work: Path) -> dict:
    match, stem = key.split("__", 1)
    record = checked(json.loads((corpus / "done" / f"{key}.json").read_text()), corpus)
    folder = work / key
    shutil.rmtree(folder, ignore_errors=True)
    dem = folder / "demos" / match / f"{stem}.dem"
    dem.parent.mkdir(parents=True)
    row = {"map": key}
    try:
        t0 = time.time()
        download(record, dem)
        t1 = time.time()
        subprocess.run([str(EXTRACT), str(dem), "--out", str(folder / "tables")], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        dem.unlink()
        t2 = time.time()
        new = tf.tick_vectors(folder / "tables" / match / stem)
        t3 = time.time()
        old = pickle.loads((corpus / "tick_vectors" / f"{key}.pkl").read_bytes())
        tmp = out / f".{key}.tmp"
        tmp.write_bytes(pickle.dumps(new))
        os.replace(tmp, out / f"{key}.pkl")
        row |= {"status": "ok", "players": len(new), "download_s": round(t1 - t0, 1),
                "extract_s": round(t2 - t1, 1), "vectors_s": round(t3 - t2, 1),
                **{f"{g}_same": same(old, new, g) for g in GROUPS},
                "movement_transitions_old": int(sum(v["movement"].sum() for v in old.values())),
                "movement_transitions_new": int(sum(v["movement"].sum() for v in new.values()))}
    except subprocess.CalledProcessError as error:
        row["status"] = f"failed: extract: {error.stderr.strip()[-200:]}"
    except Exception as error:
        row["status"] = f"failed: {type(error).__name__}: {error}"[:300]
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return row


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cli.add_argument("--corpus", type=Path, default=Path("data/full_dataset"))
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--work", type=Path, default=Path("tmp/tick_vectors"))
    cli.add_argument("--workers", type=int, default=3)
    cli.add_argument("--limit", type=int, default=None)
    args = cli.parse_args()
    if not EXTRACT.is_file():
        raise SystemExit(f"missing {EXTRACT}: cargo build --release -p vigilansee-extract")
    args.out.mkdir(parents=True, exist_ok=True)
    todo = [k for k in maps(args.corpus) if not (args.out / f"{k}.pkl").is_file()][:args.limit]
    report = args.out / "report.csv"
    fresh = not report.is_file()
    print(f"{len(todo)} maps to do, {args.workers} at a time", flush=True)
    with report.open("a", newline="") as f, ProcessPoolExecutor(args.workers) as pool:
        writer = csv.DictWriter(f, fieldnames=REPORT)
        if fresh:
            writer.writeheader()
        jobs = [pool.submit(one, k, args.corpus, args.out, args.work) for k in todo]
        for n, job in enumerate(as_completed(jobs), 1):
            row = job.result()
            writer.writerow(row)
            f.flush()
            print(f"{n}/{len(todo)} {row['map']}: {row['status']}", flush=True)
    missing = [k for k in maps(args.corpus) if not (args.out / f"{k}.pkl").is_file()]
    print(f"done; {len(missing)} maps without new vectors (failures in {report})")
    sys.exit(1 if missing else 0)


if __name__ == "__main__":
    main()
