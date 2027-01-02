# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Step 2 of the full-dataset rebuild: stream the chosen demos, one at a time per worker.

For each map of data/full_dataset/selection.csv (select.py), in its order:
1. download the .dem from Hugging Face at the pinned revision, hashing it on the way; the sha256 must
   equal the LFS hash the Hub lists for that file;
2. name it like the existing data: data/full_dataset/demos/<event>-<team1>-vs-<team2>-<hltv id>/
   <its own file name>.dem, the event slug ending in its year (evaluate.event_of reads it),
   and set its file date to the HLTV match date (played_on is read from it, as in ml/common.py);
3. extract its tick tables (ml/ticks/extract_ticks.py) into data/full_dataset/ticks/ and its habits,buy
   fingerprints with command buttons (experiments/tick_features/fingerprints.py) into
   data/full_dataset/fingerprints/;
4. check both (rows, players, two teams), write data/full_dataset/done/<file>.json, delete the demo.
At most WORKERS demos are on disk at once. A map already done is skipped and a failed download is tried
again (RETRIED), so the run can be resumed.
Held-out maps are refused twice: by event name (select.py) and by path, before any download.

Usage (repo root): uv run experiments/full_dataset/fetch.py [--workers 3] [--limit N]
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from urllib.parse import quote

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml" / "ticks"))
sys.path.insert(0, str(ROOT / "experiments" / "tick_features"))
import extract_ticks  # noqa: E402
import fingerprints  # noqa: E402
import schema  # noqa: E402

DATASET = "blanchon/opencs2_dataset_demo"
REVISION = "912a363098feec3f220e41d68634d2f71676c28b"
LICENSE = "CC-BY-4.0"
BASE = Path("data/full_dataset")
SELECTION, TREE = BASE / "selection.csv", BASE / "tree.json"
DEMOS, TICKS, FINGERPRINTS, DONE = BASE / "demos", BASE / "ticks", BASE / "fingerprints", BASE / "done"
WORKERS = 3
CHUNK = 1 << 20
RETRIES, BACKOFF_S = 5, 60
# Failures tried again on a rerun: the download ones. A map whose outputs failed the check keeps them and
# its record (manifest.py may name its teams).
RETRIED = ("failed: HTTPError", "failed: URLError", "failed: TimeoutError", "failed: ConnectionError")
HELD_OUT = re.compile(r"singapore|major|heldout", re.IGNORECASE)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def local_names(row: pd.Series) -> tuple[str, str]:
    """(match folder, demo stem). The event slug ends in its year so evaluate.event_of() finds it."""
    event = slug(row["event"])
    year = str(pd.Timestamp(row["match_date"]).year)
    if not re.search(rf"-{year}(-|$)", event):
        event = f"{event}-{year}"
    teams = f"{slug(row['team1'])}-vs-{slug(row['team2'])}"
    # The demo keeps its file name in the dataset: its game number can differ from the metadata's map_index.
    return f"{event}-{teams}-{row['match_id']}", Path(row["file_name"]).stem


def url_of(file_name: str) -> str:
    """The file's URL. The path is percent-encoded: a few file names hold a space."""
    return f"https://huggingface.co/datasets/{DATASET}/resolve/{REVISION}/{quote(file_name, safe='/')}"


def download(file_name: str, dest: Path) -> tuple[int, str]:
    """Streams one file to dest, returns (bytes, sha256). The Hub's rate limit (HTTP 429) is waited out:
    up to RETRIES tries, BACKOFF_S seconds more each time."""
    for attempt in range(1, RETRIES + 1):
        try:
            return _download(file_name, dest)
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == RETRIES:
                raise
            time.sleep(BACKOFF_S * attempt)
    raise AssertionError("unreachable")


def _download(file_name: str, dest: Path) -> tuple[int, str]:
    digest, size = hashlib.sha256(), 0
    partial = dest.with_suffix(".part")
    with urllib.request.urlopen(url_of(file_name), timeout=120) as response, partial.open("wb") as out:
        while chunk := response.read(CHUNK):
            digest.update(chunk)
            out.write(chunk)
            size += len(chunk)
    partial.replace(dest)
    return size, digest.hexdigest()


def tick_rows(match: str, stem: str) -> int:
    return len(schema.read(TICKS / match / stem / "ticks.parquet"))


def check(match: str, stem: str) -> dict:
    """Rows and players of the two outputs; raises on a table that looks wrong."""
    ticks = TICKS / match / stem
    demo = schema.read(ticks / "demo.parquet")
    rows = tick_rows(match, stem)
    fp = pd.read_csv(FINGERPRINTS / f"{match}__{stem}.csv", dtype={"player": str})
    teams = fp["team"].nunique()
    if rows == 0 or len(demo) < 10 or len(fp) < 10 or teams != 2:
        raise ValueError(f"tick rows {rows}, demo players {len(demo)}, fingerprint rows {len(fp)}, "
                         f"teams {teams}")
    return {"tick_rows": rows, "player_rows": len(fp),
            "fingerprint_teams": sorted(fp["team"].astype(str).unique())}


def process(task: tuple[dict, dict]) -> str:
    row, lfs = task
    match, stem = local_names(pd.Series(row))
    record = DONE / f"{match}__{stem}.json"
    if record.exists() and not json.loads(record.read_text())["status"].startswith(RETRIED):
        return f"{stem}: already done"
    if HELD_OUT.search(row["event"]) or HELD_OUT.search(match):
        raise SystemExit(f"held-out map refused: {row['event']} {match}")
    folder = DEMOS / match
    folder.mkdir(parents=True, exist_ok=True)
    dem = folder / f"{stem}.dem"
    start = time.time()
    info = {"dataset": DATASET, "revision": REVISION, "license": LICENSE, "file_path": row["file_name"],
            "match": match, "map_game": stem, "hltv_match_id": row["match_id"], "event": row["event"],
            "team1": row["team1"], "team2": row["team2"], "match_date": str(row["match_date"]),
            "map": row["map_name"], "patch": row["patch_version"], "players": row["names"]}
    try:
        size, sha = download(row["file_name"], dem)
        if sha != lfs["sha256"] or size != lfs["size"]:
            raise ValueError(f"hash or size differs from the Hub: {size} {sha}")
        info |= {"size": size, "sha256": sha}  # verified: kept even if a later step fails
        stamp = pd.Timestamp(row["match_date"]).timestamp()
        os.utime(dem, (stamp, stamp))
        fetched = time.time()
        extract_ticks.extract_one(dem, TICKS)
        fingerprints.extract_one(dem, FINGERPRINTS, command_buttons=True)
        info["tick_rows"] = tick_rows(match, stem)  # kept before the team check
        info |= {**check(match, stem), "status": "ok",
                 "download_s": round(fetched - start, 1), "extract_s": round(time.time() - fetched, 1)}
    except Exception as error:  # one bad demo must not stop the run: it is recorded
        info |= {"status": f"failed: {type(error).__name__}: {error}"}
    finally:
        dem.unlink(missing_ok=True)
        dem.with_suffix(".part").unlink(missing_ok=True)
        if folder.exists() and not any(folder.iterdir()):
            folder.rmdir()
    DONE.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps(info, indent=1) + "\n")
    return f"{stem}: {info['status']}, {time.time() - start:.0f}s"


def tasks(limit: int | None) -> list[tuple[dict, dict]]:
    selection = pd.read_csv(SELECTION, dtype={"match_id": str, "patch_version": str})
    tree = {x["path"]: x["lfs"] for x in json.loads(TREE.read_text()) if x.get("lfs")}
    rows = []
    for _, row in selection.iterrows():
        lfs = tree[row["file_name"]]
        names = ";".join(p.split("=")[0] for p in row["players"].split(";"))  # public names only
        rows.append(({**row.drop("players").to_dict(), "names": names},
                     {"sha256": lfs["oid"], "size": lfs["size"]}))
    return rows[:limit]


def fetch_tree() -> None:
    """The Hub's file list with LFS hashes and sizes, at the pinned revision (no demo downloaded)."""
    url = f"https://huggingface.co/api/datasets/{DATASET}/tree/{REVISION}/demos?recursive=true"
    found = []
    while url:
        with urllib.request.urlopen(url, timeout=120) as response:
            found += json.load(response)
            link = re.search(r'<([^>]+)>;\s*rel="next"', response.headers.get("Link") or "")
        url = link.group(1) if link else None
    TREE.write_text(json.dumps(found))


def main() -> None:
    cli = argparse.ArgumentParser(description="Stream the chosen demos: download, extract, check, delete.")
    cli.add_argument("--workers", type=int, default=WORKERS)
    cli.add_argument("--limit", type=int, help="first N maps of the selection only")
    args = cli.parse_args()
    if not TREE.exists():
        fetch_tree()
    todo = tasks(args.limit)
    print(f"{len(todo)} maps, {args.workers} at a time, {dt.datetime.now(dt.UTC):%H:%M} UTC", flush=True)
    with ProcessPoolExecutor(args.workers) as pool:
        for line in pool.map(process, todo):
            print(line, flush=True)


if __name__ == "__main__":
    main()
