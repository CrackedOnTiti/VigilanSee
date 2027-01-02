"""Every result of rerun.py next to the same row of the 250-map run (rerun.py compare).

One CSV per result table in comparison/, with the key columns, then each value column twice: "_250" from
the 250-map file and "_all" from this run, and for every AUC interval its width on both runs and the
width ratio (all over 250). A row present in only one run keeps NaN on the other side. Nothing is
recomputed: the numbers are those of the two committed files named in sources.csv.

Each merge must be one to one (pandas validate="one_to_one"): a key that appears twice on one side stops
the script. The 250-map cells results carry a layer column; this run's were written before it. Inside one class ("<class>, both pass ...") the labels
"best set" and "best set + sensitivity" appear twice, once after "layer 1 <class> alone" and once after
"layer 2 <class> alone". For a file without the column, with_layer() adds the layer of that block, so
the key holds it. Rows outside a class block get the layer "none", as in cells.py.
"""
import re
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
OUT = HERE / "comparison"
TABLES = {  # name: (250-map file, this run's file, key columns)
    "tick_features": (EXP / "full_dataset" / "tick_features" / "results.csv", HERE / "tick_features" / "results.csv",
                      ["test", "features"]),
    "mouse_sensitivity": (EXP / "full_dataset" / "followups" / "mouse_sensitivity" / "results.csv",
                          HERE / "followups" / "mouse_sensitivity" / "results.csv", ["test", "features"]),
    "profile_curve": (EXP / "full_dataset" / "followups" / "profile_size" / "profile_curve.csv",
                      HERE / "followups" / "profile_size" / "profile_curve.csv", ["variant", "kmax", "k", "score"]),
    "profile_answers": (EXP / "full_dataset" / "followups" / "profile_size" / "answers.csv",
                        HERE / "followups" / "profile_size" / "answers.csv", ["kmax"]),
    "profile_thresholds": (EXP / "full_dataset" / "followups" / "profile_size" / "thresholds.csv",
                           HERE / "followups" / "profile_size" / "thresholds.csv",
                           ["variant", "kmax", "k", "class", "cut"]),
    "profile_population": (EXP / "full_dataset" / "followups" / "profile_size" / "population.csv",
                           HERE / "followups" / "profile_size" / "population.csv", ["kind", "variant", "k", "kmax"]),
    "cells": (EXP / "weapon_context" / "cells" / "results.csv", HERE / "weapon_context" / "cells" / "results.csv",
              ["test", "pairs", "layer", "features"]),
    "cells_paired": (EXP / "weapon_context" / "cells" / "paired.csv",
                     HERE / "weapon_context" / "cells" / "paired.csv", ["test", "pairs", "set", "against"]),
    "cells_team_change": (EXP / "weapon_context" / "cells" / "team_change.csv",
                          HERE / "weapon_context" / "cells" / "team_change.csv", ["features"]),
    "cells_class_counts": (EXP / "weapon_context" / "cells" / "class_counts.csv",
                           HERE / "weapon_context" / "cells" / "class_counts.csv", ["test", "class", "layer"]),
}
INTERVALS = [("auc", "auc_lo", "auc_hi"), ("d_auc", "d_auc_lo", "d_auc_hi"),
             ("vs_best_auc", "vs_best_auc_lo", "vs_best_auc_hi"), ("vs_k1_auc", "vs_k1_auc_lo", "vs_k1_auc_hi"),
             ("drop", "drop_lo", "drop_hi")]


def with_layer(cells: pd.DataFrame) -> pd.DataFrame:
    """cells.py's results with the layer of each row's block (module text), as a column after "pairs"."""
    layers, current = [], None
    for pairs, label in zip(cells["pairs"], cells["features"], strict=True):
        if ", both pass" not in pairs:
            layers.append("none")
            continue
        found = re.match(r"layer (\d) \S+ alone$", label)
        if found:
            current = found.group(1)
        if current is None:
            raise ValueError(f"row {pairs!r} / {label!r} comes before any layer block")
        layers.append(current)
    out = cells.copy()
    out.insert(out.columns.get_loc("pairs") + 1, "layer", layers)
    return out


def side_by_side(old: pd.DataFrame, new: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    if "layer" in keys:  # the 250-map file carries the layer since the rerun; this run's file may not
        old, new = (frame if "layer" in frame else with_layer(frame) for frame in (old, new))
    for frame in (old, new):
        for k in keys:
            frame[k] = frame[k].astype(str)
    both = old.merge(new, on=keys, how="outer", suffixes=("_250", "_all"), validate="one_to_one")
    values = [c for c in old.columns if c not in keys and c in new.columns]
    order = list(keys)
    for c in values:
        order += [f"{c}_250", f"{c}_all"]
    for point, lo, hi in INTERVALS:
        if f"{lo}_250" in both and f"{hi}_250" in both:
            both[f"{point}_width_250"] = both[f"{hi}_250"] - both[f"{lo}_250"]
            both[f"{point}_width_all"] = both[f"{hi}_all"] - both[f"{lo}_all"]
            both[f"{point}_width_ratio"] = both[f"{point}_width_all"] / both[f"{point}_width_250"]
            order += [f"{point}_width_250", f"{point}_width_all", f"{point}_width_ratio"]
    return both[order]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    sources = []
    for name, (old_path, new_path, keys) in TABLES.items():
        if not new_path.exists():
            print(f"{name}: {new_path} missing, skipped")
            continue
        table = side_by_side(pd.read_csv(old_path), pd.read_csv(new_path), keys)
        table.round(4).to_csv(OUT / f"{name}.csv", index=False)
        sources.append({"table": name, "run_250": str(old_path.relative_to(EXP.parent)),
                        "run_all": str(new_path.relative_to(EXP.parent))})
        print(f"{name}: {len(table)} rows")
    pd.DataFrame(sources).to_csv(OUT / "sources.csv", index=False)


if __name__ == "__main__":
    main()
