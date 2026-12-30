# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""The committed records of the stream (stream.py), written at every checkpoint and at the end.

0. The new maps set aside by an earlier checkpoint (no team name yet) are moved back from
   data/full_dataset/excluded/, so that step 1 tries to name them again from every map streamed so far:
   the outcome then does not depend on when checkpoints ran. The 33 maps set aside by the 250-map run stay
   set aside, as before.
1. experiments/full_dataset/manifest.py main(), unchanged, with its four outputs written here instead of
   experiments/full_dataset/: manifest.csv, transfers.json, transfer_counts.csv, dataset_counts.csv. It
   reads every finished map in data/full_dataset/done/: the 283 earlier ones and the new ones. Its steps
   are those of the 250-map run: team names filled from rosters (now from every named map), failed maps
   set aside, every fingerprint row renamed to the player's HLTV name (over every map's metadata, so a
   name can change on an earlier map's rows: counted in renamed.csv).
2. stream_raw.csv: the raw records (data/full_dataset/raw_done/, the stream_raw.py format) of every map.
3. products.csv: one row per map of data/full_dataset/products_done/ (map id, earlier or new, status,
   bytes downloaded by this stream, seconds).
4. data/full_dataset/mouse_estimates/headers.csv (not committed): patch per map with raw fields, as
   stream_raw.py write_headers() does, for the mouse coverage table (rerun.py mouse).
No SteamID may reach a committed file: each is checked, and removed if one is found.

Usage (repo root, never while stream.py runs): uv run experiments/full_dataset_all/checkpoint.py
"""
import contextlib
import importlib.util
import io
import json
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
BASE = ROOT / "data" / "full_dataset"
STEAMID = re.compile(r"7656119\d{10}")


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def records(folder: Path) -> pd.DataFrame:
    return pd.DataFrame([json.loads(p.read_text()) for p in sorted(folder.glob("*.json"))])


def restore_new(manifest) -> int:
    """Step 0. Returns the maps moved back."""
    old = pd.read_csv(ROOT / "experiments" / "full_dataset" / "manifest.csv")
    old = set(old["match"] + "__" + old["map_game"])
    moved = 0
    for p in sorted((ROOT / manifest.DONE).glob("*.json")):
        if p.stem in old or json.loads(p.read_text())["status"].startswith("ok"):
            continue
        match, stem = p.stem.split("__", 1)
        excluded, base = ROOT / manifest.EXCLUDED, ROOT / manifest.BASE
        for source, target in ((excluded / "fingerprints" / f"{p.stem}.csv", base / "fingerprints" / f"{p.stem}.csv"),
                               (excluded / "ticks" / match / stem, base / "ticks" / match / stem)):
            if source.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                source.replace(target)
                moved += target.suffix == ".csv"
    return moved


def main() -> None:
    manifest = _load("full_dataset_manifest", ROOT / "experiments" / "full_dataset" / "manifest.py")
    rel = HERE.relative_to(ROOT)
    manifest.HERE = rel
    manifest.MANIFEST, manifest.TRANSFERS = rel / "manifest.csv", rel / "transfers.json"
    manifest.COUNTS, manifest.DATASET_COUNTS = rel / "transfer_counts.csv", rel / "dataset_counts.csv"
    print(f"new maps moved back to be named again: {restore_new(manifest)}")
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        manifest.main()
    print(log.getvalue(), end="")
    renamed = re.search(r"renamed to the HLTV name: (\d+)", log.getvalue())
    raw = records(BASE / "raw_done")
    raw.to_csv(HERE / "stream_raw.csv", index=False)
    done = records(BASE / "products_done")
    done.to_csv(HERE / "products.csv", index=False)
    pd.DataFrame([{"run": pd.Timestamp.now("UTC").isoformat(timespec="seconds"),
                   "fingerprint rows renamed": int(renamed.group(1)) if renamed else None}]).to_csv(
        HERE / "renamed.csv", mode="a", header=not (HERE / "renamed.csv").exists(), index=False)
    ok = raw[raw["status"] == "ok"]
    (BASE / "mouse_estimates").mkdir(parents=True, exist_ok=True)
    ok[["demo_id", "patch_version"]].to_csv(BASE / "mouse_estimates" / "headers.csv", index=False)
    for path in (HERE / "stream_raw.csv", HERE / "products.csv", HERE / "renamed.csv"):
        if STEAMID.search(path.read_text()):
            path.unlink()
            raise SystemExit(f"{path} holds a SteamID: removed")
    complete = int((done["status"] == "ok").sum()) if len(done) else 0
    print(f"products: {complete} maps complete of {len(done)} recorded; raw records {len(raw)}")


if __name__ == "__main__":
    main()
