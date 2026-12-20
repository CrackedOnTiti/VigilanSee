# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5"]
# ///
"""Step 1 of the tick-features experiment: recompute the habits,buy baseline on the 14 demos.

Same feature code as ml/extract.py (ml/vectors/habits.py, ml/vectors/buy.py) with the pinned demoparser2,
so the baseline isn't distorted by fingerprints made with an older parser. Two differences, for this
experiment only:
- ml/vectors/ has no __init__.py on this branch, so the {habits, buy} registry is built here.
- roster: every SteamID on team 2 / 3 that is alive at least once (drops coaches on a team slot, keeps
  players who disconnect before the last tick), name and team at that player's last team 2 / 3 row.
  ml/common.py's roster reads the very last tick instead.

Usage (repo root): uv run experiments/tick_features/fingerprints.py [data/demos] [--out DIR] [--workers 3]
Writes <out>/<match>__<demo>.csv (default data/tick_features/fingerprints), same columns as
data/fingerprints/.
"""
import argparse
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ml"))
from common import PLAYING_TEAMS, Demo
from vectors import buy, habits

VECTORS = {"habits": habits.extract, "buy": buy.extract}
OUT = Path("data/tick_features/fingerprints")
SAMPLE_EVERY = 64  # ticks between two roster samples (team and name only change between rounds)


def roster(demo: Demo) -> pd.DataFrame:
    """Players alive at least once, with name and team at their last team 2 / 3 sample."""
    state = demo.state()
    alive = state.index.get_level_values(0)[state["is_alive"].to_numpy()].unique()
    ticks = state.index.get_level_values(1).unique().sort_values()
    sampled = [int(t) for t in ticks[::SAMPLE_EVERY]] + [int(ticks[-1])]
    teams = demo.parser.parse_ticks(["team_num", "team_clan_name"], ticks=sampled)
    teams = teams.assign(steamid=teams["steamid"].astype(str))
    teams = teams[teams["team_num"].isin(PLAYING_TEAMS) & teams["steamid"].isin(alive)]
    last = teams.sort_values("tick").groupby("steamid").last()
    return pd.DataFrame({"name": last["name"], "team": last["team_clan_name"]}).rename_axis("player")


def fingerprint(dem: Path) -> pd.DataFrame:
    demo = Demo(dem)
    people = roster(demo)
    parts = [people] + [extract(demo).add_prefix(f"{name}.") for name, extract in VECTORS.items()]
    table = pd.concat(parts, axis=1).reindex(people.index)
    return table.assign(match=demo.match, map_game=demo.map_game, demo=dem.name, played_on=demo.played_on)


def extract_one(dem: Path, out: Path = OUT) -> str:
    start = time.time()
    table = fingerprint(dem)
    out.mkdir(parents=True, exist_ok=True)
    table.to_csv(out / f"{dem.parent.name}__{dem.stem}.csv", index_label="player")
    teams = table["team"].value_counts().to_dict()
    return f"{dem.name}: {len(table)} players {teams}, {time.time() - start:.0f}s"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="habits,buy fingerprints with the fixed roster.")
    cli.add_argument("demos", type=Path, nargs="?", default=Path("data/demos"))
    cli.add_argument("--out", type=Path, default=OUT, help="folder for the fingerprint CSVs")
    cli.add_argument("--workers", type=int, default=3)
    args = cli.parse_args()
    dems = sorted(args.demos.rglob("*.dem"))
    with ProcessPoolExecutor(args.workers) as pool:
        for line in pool.map(extract_one, dems, [args.out] * len(dems)):
            print(line, flush=True)
