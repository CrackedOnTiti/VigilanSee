# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5"]
# ///
"""Stability broken down by match, without the flagged player-maps. Added AFTER the results were seen.

Not one of the choices fixed before the run (run.py, stability.csv keeps those). Two things in the
results asked for it: the largest same-player change came from a player-map flagged as not constant
(the step estimator picked a quarter of the true step), and the other same-player changes all sat
between matches months apart, never within one match. This table reads estimates.csv only; nothing is
refitted and the identity test is not rerun.

Rows: unscoped yaw step, player-maps with flag_not_constant removed. Same player, same match; same player,
different matches; different players. Change = |ln(step_a / step_b)|, as in run.py.

Usage (repo root, after run.py): uv run experiments/mouse_sensitivity/breakdown.py
Writes stability_breakdown.csv and changes.csv (every same-player change above 0.005) here.
"""
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
SAME_SETTING = 0.005


def main(out: Path = HERE) -> None:
    e = pd.read_csv(out / "estimates.csv")
    flagged = e[e["flag_not_constant"]]
    v = e[~e["flag_not_constant"]].dropna(subset=["step_yaw"]).reset_index(drop=True)  # no estimate
    v["match"] = v["demo_id"].str.split("__").str[0]
    i, j = np.triu_indices(len(v), k=1)
    change = np.abs(np.log(v["step_yaw"].to_numpy()[i] / v["step_yaw"].to_numpy()[j]))
    same = v["player"].to_numpy()[i] == v["player"].to_numpy()[j]
    same_match = v["match"].to_numpy()[i] == v["match"].to_numpy()[j]
    who = v["player"].to_numpy()[i]
    rows = []
    for label, keep in (("same player, same match", same & same_match),
                        ("same player, different matches", same & ~same_match),
                        ("different players", ~same)):
        c = change[keep]
        rows.append({"comparison": label, "pairs": len(c), "median": np.median(c),
                     "p95": np.quantile(c, 0.95), "max": c.max(),
                     "share_same_setting": float(np.mean(c < SAME_SETTING)),
                     "players_with_a_change": len(set(who[keep & (change >= SAME_SETTING)]))})
    table = pd.DataFrame(rows)
    table.insert(0, "flagged_removed", len(flagged))
    table.round(5).to_csv(out / "stability_breakdown.csv", index=False)
    pick = same & (change >= SAME_SETTING)
    col = {c: v[c].to_numpy() for c in ("name", "demo_id", "step_yaw")}
    changes = pd.DataFrame({"name": col["name"][i][pick],
                            "map_a": col["demo_id"][i][pick], "step_a": col["step_yaw"][i][pick],
                            "map_b": col["demo_id"][j][pick], "step_b": col["step_yaw"][j][pick],
                            "same_match": same_match[pick], "change": change[pick]})
    changes.round(6).to_csv(out / "changes.csv", index=False)
    print(table.round(4).to_string(index=False))
    print(changes.assign(map_a=changes["map_a"].str[-28:], map_b=changes["map_b"].str[-28:]).round(4)
          .to_string(index=False))
    print("flagged:", flagged[["name", "demo_id", "step_yaw", "lattice_yaw"]].to_string(index=False))


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(description="Stability by match without flagged maps.")
    cli.add_argument("--v1", action="store_true", help="V1 rerun, see experiments/V1_RERUN.md")
    cli.add_argument("--full-dataset", action="store_true", help="reads and writes the full-dataset folder")
    args = cli.parse_args()
    full = HERE.parents[1] / "experiments" / "full_dataset" / "followups" / HERE.name
    main(HERE / "v1" if args.v1 else full if args.full_dataset else HERE)
