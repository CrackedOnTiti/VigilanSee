# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Read the raw mouse input and the scope state of the 14 development maps (not in ml/ticks yet).

The shared extractor (ml/ticks/) is left alone here: this script reads only the extra fields, per player
and tick, and writes them next to the tick tables, under data/ (never committed):
  data/mouse_sensitivity/<demo_id>.parquet   tick, steamid, mouse_dx, mouse_dy, is_scoped, zoom_lvl
  data/mouse_sensitivity/headers.csv         demo_id, network_protocol, patch_version (the game build)

Only the demos under data/demos/ (the 5 development matches). The held-out folders (data/heldout*/) are
never read.

Usage (repo root): uv run experiments/mouse_sensitivity/extract.py [--force]
"""
import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DEMOS, OUT = ROOT / "data" / "demos", ROOT / "data" / "mouse_sensitivity"
PROPS = ["usercmd_mouse_dx", "usercmd_mouse_dy", "is_scoped", "zoom_lvl"]


def demo_id(dem: Path) -> str:
    """Same key as ml/ticks: <match folder>__<file stem>."""
    return f"{dem.parent.name}__{dem.stem}"


def extract(dem: Path) -> tuple[pd.DataFrame, dict]:
    from demoparser2 import DemoParser  # noqa: PLC0415

    parser = DemoParser(str(dem))
    raw = parser.parse_ticks(PROPS)
    absent = [p for p in PROPS if p not in raw]
    if absent:
        print(f"{dem.name}: no column for {absent}")
    out = pd.DataFrame({"tick": raw["tick"].astype("int32"), "steamid": raw["steamid"].astype(str)})
    for prop, name in zip(PROPS, ["mouse_dx", "mouse_dy", "is_scoped", "zoom_lvl"], strict=True):
        out[name] = raw.get(prop, pd.NA)
    header = parser.parse_header()
    return out, {"demo_id": demo_id(dem), "network_protocol": header.get("network_protocol"),
                 "patch_version": header.get("patch_version")}


def main(force: bool) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    demos = sorted(DEMOS.rglob("*.dem"))
    assert all("heldout" not in str(d) for d in demos)
    headers = []
    for dem in demos:
        target = OUT / f"{demo_id(dem)}.parquet"
        if force or not target.exists():
            table, header = extract(dem)
            table.to_parquet(target, index=False)
            headers.append(header)
            print(f"{dem.name}: {len(table)} rows, build {header['network_protocol']}", flush=True)
        else:
            from demoparser2 import DemoParser  # noqa: PLC0415

            h = DemoParser(str(dem)).parse_header()
            headers.append({"demo_id": demo_id(dem), "network_protocol": h.get("network_protocol"),
                            "patch_version": h.get("patch_version")})
    pd.DataFrame(headers).to_csv(OUT / "headers.csv", index=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Raw mouse input of the 14 development maps.")
    cli.add_argument("--force", action="store_true")
    main(cli.parse_args().force)
