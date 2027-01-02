# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "scikit-learn==1.10.0"]
# ///
"""The profile step before and after the sensitivity join fix: comparison/profile_rerun.csv.

Old: the files of followups/profile_size/ at commit cb209ad2 (the step read the 250-map estimates, joined
after the subsample). New: the same files in the working tree, from rerun.py profile with the join on the
whole roster. For each K_max: profile size and cut on t (answers.csv), the share of genuine scored games
flagged at that size and cut on cross-match and transfer (thresholds.csv, with its interval), and the
distance check AUC (distance_check.csv). Sensitivity join coverage: finite steps over the subsample's
observations. After: from followups/profile_size/sensitivity_join.csv. Before: recomputed here the old way
(the same 150 players, joined after the subsample on the 250-map estimates of
experiments/full_dataset/followups/mouse_sensitivity/estimates.csv), since the old run did not record it.

Usage (repo root): uv run experiments/full_dataset_all/profile_rerun.py
"""
import importlib.util
import io
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path("experiments/full_dataset_all")
FOLDER = HERE / "followups" / "profile_size"
OLD = "cb209ad2d2b26b565bc320fbad634e0afbb7e4cc"


def read(name: str, old: bool) -> pd.DataFrame:
    if not old:
        return pd.read_csv(FOLDER / name)
    text = subprocess.run(["git", "show", f"{OLD}:{FOLDER / name}"], check=True, capture_output=True,
                          text=True).stdout
    return pd.read_csv(io.StringIO(text))


def rows(old: bool) -> list[dict]:
    answers, cuts, check = (read(n, old) for n in ("answers.csv", "thresholds.csv", "distance_check.csv"))
    out = []
    for a in answers.to_dict("records"):
        row = {"run": "before" if old else "after", "kmax": a["kmax"], "profile_size": a["profile_size"],
               "cut_on_t": a["cut_on_t"]}
        for variant in ("cross-match", "transfer"):
            g = cuts[(cuts["variant"] == variant) & (cuts["kmax"] == a["kmax"]) & (cuts["class"] == "genuine")
                     & (cuts["k"] == int(a["threshold_at_k"])) & (cuts["cut"] == float(a["cut_on_t"]))]
            share = g.iloc[0] if len(g) else None
            for column in ("share", "share_lo", "share_hi", "pairs"):
                row[f"false_alarm_{variant}_{column}"] = share[column] if share is not None else None
        for c in check.to_dict("records"):
            row[f"distance_check_auc_{c['test']}"] = c["auc_here"]
        out.append(row)
    return out


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def old_coverage() -> tuple[int, int]:
    """Finite steps and observations of the subsample, with the join of commit cb209ad2."""
    rr = _load("full_dataset_all_rerun", HERE / "rerun.py")  # sets FULL_DATASET=all first
    ps = _load("followups_profile_size", Path("experiments/full_dataset/followups/profile_size.py"))
    ps.tf.use_full_dataset(Path("experiments/full_dataset"))  # as profile_size main(); all-maps inputs
    obs, _, _ = ps.tf.load_observations()
    keep = rr.profile_players(obs, ps.tf.TRANSFERS)
    subsample = obs.loc[keep].reset_index(drop=True)
    steps = ps.sensitivity_steps(subsample, Path("experiments/full_dataset/followups/mouse_sensitivity/estimates.csv"))
    return int(np.isfinite(steps).sum()), len(subsample)


def main() -> None:
    table = pd.DataFrame(rows(True) + rows(False)).sort_values(["kmax", "run"], ascending=[True, False])
    after = pd.read_csv(FOLDER / "sensitivity_join.csv").iloc[0]
    before = old_coverage()
    table["sensitivity_finite_steps"] = np.where(table["run"] == "before", before[0],
                                                 after["joined_finite_steps"])
    table["sensitivity_observations"] = before[1]  # the same subsample in both runs
    table.to_csv(HERE / "comparison" / "profile_rerun.csv", index=False)
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
