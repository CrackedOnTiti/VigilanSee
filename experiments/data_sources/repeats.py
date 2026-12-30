"""Count how often the same player appears, from a dataset's own metadata. Prints counts only.

This is the small check behind the repeat counts in candidates.csv. It reads local copies of
small metadata files, never demos, and never prints an ID.

    uv run experiments/data_sources/repeats.py blanchon data/full_dataset/meta
    uv run experiments/data_sources/repeats.py stier path/to/maps.parquet
    uv run experiments/data_sources/repeats.py yurak path/to/data/registry/sessions.csv

blanchon: the metadata parquet files of blanchon/opencs2_dataset_demo (the ones select.py reads).
stier: maps.parquet from the clean-v1 release of weyoung-open-lab/cs2-s-tier-demos.
yurak: sessions.csv from yurak/cs2-movement-identification.
"""

# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas==3.1.1", "pyarrow==26.0.1"]
# ///

import collections
import re
import sys
from pathlib import Path

import pandas as pd

STEPS = (2, 5, 10, 20)
STEAM64 = re.compile(r"7656119\d{10}")


def blanchon(meta: Path) -> list[tuple[str, str]]:
    """(player, map name) per demo, with the roster rule of select.py: two groups of 5 or 6."""
    d = pd.concat([pd.read_parquet(f, columns=["map_name", "teams"]) for f in sorted(meta.glob("*.parquet"))])
    d = d[d["teams"].map(lambda t: len(t) == 2 and all(5 <= len(g["players"]) <= 6 for g in t))]
    return [(str(p["steamid"]), m) for t, m in zip(d["teams"], d["map_name"]) for g in t for p in g["players"]]


def stier(maps: Path) -> list[tuple[str, str]]:
    """(player, map name) per map, from the two line-ups of maps.parquet."""
    d = pd.read_parquet(maps, columns=["map_name", "roster1", "roster2"])
    return [(s, r.map_name) for r in d.itertuples() for roster in (r.roster1, r.roster2)
            for s in STEAM64.findall(str(roster))]


def yurak(sessions: Path) -> list[tuple[str, str]]:
    """(player, "") once per map: sessions.csv gives maps per player and series, not map names."""
    d = pd.read_csv(sessions, dtype={"steamid": str})
    return [(r.steamid, "") for r in d.itertuples() for _ in range(int(r.n_maps or 0))]


def main() -> None:
    kind, path = sys.argv[1], Path(sys.argv[2])
    rows = {"blanchon": blanchon, "stier": stier, "yurak": yurak}[kind](path)
    maps = collections.Counter(p for p, _ in rows)
    same = collections.Counter(rows)
    best = collections.defaultdict(int)
    for (p, _), n in same.items():
        best[p] = max(best[p], n)
    print("count,value")
    print(f"players,{len(maps)}")
    for k in STEPS:
        print(f"players with >= {k} maps,{sum(n >= k for n in maps.values())}")
    if kind != "yurak":  # no map names there
        for k in STEPS:
            print(f"players with >= {k} maps on one map,{sum(n >= k for n in best.values())}")


if __name__ == "__main__":
    main()
