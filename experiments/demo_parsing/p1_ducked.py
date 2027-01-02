# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Keyne's check on the request without `ducked`, on the 14 development demos: results/p1_ducked.csv.

For each demo, demoparser2 parse_ticks() with today's request (requests.json today_ticks) and with the same
request minus `ducked`. Rows compared: living players during live play, the (tick, steamid) keys of the
tick table extract_ticks.py wrote for that demo (data/ticks/, phase "live" and alive). A value is missing
when the full request has it and the request without `ducked` has no row or a null there. Counts only: no
SteamID is written.

Usage (repo root): uv run experiments/demo_parsing/p1_ducked.py
"""
import json
import sys
from pathlib import Path

import pandas as pd
from demoparser2 import DemoParser

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import RESULTS, all_dev_demos  # noqa: E402

TICKS = HERE.parents[1] / "data" / "ticks"
COLUMNS = ["FIRE", "usercmd_buttonstate_1", "velocity_X"]


def live_keys(demo: Path) -> pd.DataFrame:
    t = pd.read_parquet(TICKS / demo.parent.name / demo.stem / "ticks.parquet",
                        columns=["tick", "steamid", "phase", "alive"])
    t = t[(t["phase"].astype(str) == "live") & t["alive"]]
    return pd.DataFrame({"tick": t["tick"].astype("int64"), "steamid": t["steamid"].astype(str)})


def parse(demo: Path, props: list[str]) -> pd.DataFrame:
    df = DemoParser(str(demo)).parse_ticks(props)
    df = df[["tick", "steamid", *COLUMNS]].copy()
    df["tick"] = df["tick"].astype("int64")
    df["steamid"] = df["steamid"].astype(str)
    return df


def main() -> None:
    request = json.loads((HERE / "requests.json").read_text())["today_ticks"]
    without = [p for p in request if p != "ducked"]
    rows = []
    for demo in all_dev_demos():
        keys = live_keys(demo)
        full = keys.merge(parse(demo, request), on=["tick", "steamid"], how="left", validate="one_to_one")
        less = keys.merge(parse(demo, without), on=["tick", "steamid"], how="left", validate="one_to_one")
        row = {"demo": demo.stem, "live_alive_rows": len(keys)}
        for c in COLUMNS:
            row[f"{c}_missing"] = int((full[c].notna() & less[c].isna()).sum())
        rows.append(row)
        print(row, flush=True)
    table = pd.DataFrame(rows)
    total = {"demo": "all 14", **table.drop(columns="demo").sum().to_dict()}
    table = pd.concat([table, pd.DataFrame([total])], ignore_index=True)
    table.to_csv(RESULTS / "p1_ducked.csv", index=False)
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
