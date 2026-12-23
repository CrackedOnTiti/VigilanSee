# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5"]
# ///
"""Do the named button props start on the same tick as their bit in the user command?

btn_inspect and btn_attack come from demoparser2's named props INSPECT and FIRE (ml/ticks/transform.py).
On the older patches the props are not derived from usercmd_buttonstate_1, and FIRE was seen starting one
tick after its command bit. For every rising edge of the named prop, this finds the nearest rising edge of
the command bit for the same player within 3 ticks and counts the offsets (named tick - command tick).

Usage (repo root): uv run experiments/behaviour_only/inspect_lag.py [DEMOS]
DEMOS defaults to data/demos (the 5 dev matches, <match>/<map_game>.dem). Writes
experiments/behaviour_only/inspect_lag.csv (one row per map and button, aggregates only).
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from demoparser2 import DemoParser

BITS = {"INSPECT": 35, "FIRE": 0}  # InputBitMask_t, as in ml/ticks/transform.py
WINDOW = 3
OUT = Path(__file__).resolve().parent / "inspect_lag.csv"


def rising(ticks: np.ndarray, held: np.ndarray) -> set[int]:
    return set(ticks[1:][held[1:] & ~held[:-1]].tolist())


def offsets(frame: pd.DataFrame, prop: str, bit: int) -> dict:
    """Offset counts of one named prop against its command bit, over all players of a map."""
    bits = frame["usercmd_buttonstate_1"].astype("uint64").to_numpy()
    named = frame[prop].astype(bool).to_numpy()
    command = ((bits >> np.uint64(bit)) & np.uint64(1)).astype(bool)
    tick = frame["tick"].to_numpy()
    counts = {k: 0 for k in range(-WINDOW, WINDOW + 1)}
    unmatched = 0
    for rows in frame.groupby("steamid").indices.values():
        command_up = rising(tick[rows], command[rows])
        for t in rising(tick[rows], named[rows]):
            near = [k for k in counts if t - k in command_up]
            if near:
                counts[min(near, key=abs)] += 1
            else:
                unmatched += 1
    edges = sum(counts.values()) + unmatched
    return {"rising_edges": edges, "offset_0": counts[0], "offset_1": counts[1],
            "other_offset": edges - unmatched - counts[0] - counts[1], "unmatched": unmatched,
            "held_equal_share": round(float((named == command).mean()), 6)}


def main(demos: Path) -> None:
    rows = []
    for dem in sorted(demos.glob("*/*.dem")):
        parser = DemoParser(str(dem))
        patch = parser.parse_header().get("patch_version")
        frame = parser.parse_ticks([*BITS, "usercmd_buttonstate_1"])
        frame = frame.dropna(subset=["usercmd_buttonstate_1"]).sort_values(["steamid", "tick"])
        for prop, bit in BITS.items():
            rows.append({"match": dem.parent.name, "map_game": dem.stem, "patch": patch, "prop": prop,
                         **offsets(frame, prop, bit)})
            print(rows[-1])
    pd.DataFrame(rows).to_csv(OUT, index=False)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/demos"))
