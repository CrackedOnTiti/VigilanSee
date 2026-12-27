# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Read the client frame timestamps of the 14 development maps (usercmd_input_history).

Each user command carries a short history of client frames: for each, the view angle and the client
render time (render_tick_count + render_tick_fraction, in server ticks). This script keeps, per player and
sampled tick, the number of entries and the first and last render time. ml/ticks/ is not changed.

Sampling: ticks with tick % 8 == 0 only. The history is a list of dicts per row; parsing every tick of a
map would need several GB of memory. Every eighth tick still leaves thousands of ticks per player-map.

Writes, under data/ (never committed):
  data/hardware_fingerprint/<demo_id>.parquet   tick, steamid, entries, render_first, render_last, increasing
Only the demos under data/demos/ (the 5 development matches). The held-out folders are never read.

Usage (repo root): uv run experiments/hardware_fingerprint/extract.py [--force]
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DEMOS, OUT = ROOT / "data" / "demos", ROOT / "data" / "hardware_fingerprint"
EVERY = 8


def demo_id(dem: Path) -> str:
    return f"{dem.parent.name}__{dem.stem}"


def summarise(history) -> tuple[int, float, float, bool]:
    """Entries, first and last render time (ticks), and whether the render times strictly increase."""
    if history is None or len(history) == 0:
        return 0, np.nan, np.nan, False
    times = np.array([e["render_tick_count"] + e["render_tick_fraction"] for e in history], float)
    return len(times), times[0], times[-1], bool(np.all(np.diff(times) > 0))


def extract(dem: Path, n_ticks: int) -> pd.DataFrame:
    from demoparser2 import DemoParser  # noqa: PLC0415

    parser = DemoParser(str(dem))
    raw = parser.parse_ticks(["usercmd_input_history"], ticks=list(range(0, n_ticks + 1, EVERY)))
    rows = [summarise(h) for h in raw["usercmd_input_history"]]
    out = pd.DataFrame(rows, columns=["entries", "render_first", "render_last", "increasing"])
    out.insert(0, "steamid", raw["steamid"].astype(str).to_numpy())
    out.insert(0, "tick", raw["tick"].astype("int32").to_numpy())
    return out


def main(force: bool) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    demos = sorted(DEMOS.rglob("*.dem"))
    assert demos and all("heldout" not in str(d) for d in demos)
    for dem in demos:
        target = OUT / f"{demo_id(dem)}.parquet"
        if target.exists() and not force:
            continue
        meta = ROOT / "data" / "ticks" / dem.parent.name / dem.stem / "demo.parquet"
        n_ticks = int(pd.read_parquet(meta)["n_ticks"].iloc[0])
        ticks = pd.read_parquet(meta.with_name("ticks.parquet"), columns=["tick"])["tick"]
        table = extract(dem, int(ticks.max()) if len(ticks) else n_ticks)
        table.to_parquet(target, index=False)
        print(f"{dem.name}: {len(table)} rows", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Client frame timestamps of the 14 development maps.")
    cli.add_argument("--force", action="store_true")
    main(cli.parse_args().force)
