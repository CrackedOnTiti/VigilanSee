# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "scikit-learn==1.10.0"]
# ///
"""Ties in the sensitivity-only transfer ranks, on rounded and unrounded yaw steps.

Keyne's check on #215: sensitivity alone, the rank of the true player among the candidates as in
tick_features' transfer_ranks() (a candidate's distance is the mean, over its maps, of |ln(step_q /
step_c)|; rank 1 = closest). Rank 1 is split into unique first places (no other candidate at the same mean)
and shared first places (at least one other candidate at exactly the same mean).

  queries   transfer_pairs() of the 250-map run's observations (frozen.py): each transfer player's
            after-side maps, against his before-side maps and every other player's maps outside the query's
            match. 'all': every such query. 'earlier': every reference map (genuine and impostor) with a
            match_date (manifest.csv, per map) strictly earlier than the query's; queries with no earlier
            genuine map are dropped.
  steps     'published': step_yaw of mouse_sensitivity/estimates.csv, rounded to 6 decimals when written.
            'unrounded': the same estimate recomputed here with mouse_sensitivity run.py map_estimates() on
            the same inputs, not rounded (estimates.csv is the only place the pipeline stores it). Check:
            every unrounded step rounds to the published one (written as a count).
Writes experiments/full_dataset/followups/ties/ties.csv. No SteamID is written.

Usage (repo root): uv run experiments/full_dataset/followups/ties.py
"""
import importlib.util
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
OUT = HERE / "ties"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ps = _load("followups_profile_size", HERE / "profile_size.py")
frozen = _load("followups_frozen", HERE / "frozen.py")
ms = _load("mouse_sensitivity_run", ROOT / "experiments" / "mouse_sensitivity" / "run.py")
tf = ps.tf
MOUSE_CACHE = ROOT / "data" / "full_dataset" / "mouse_sensitivity"


def _estimate(job: tuple[str, pd.Series]) -> list[dict]:
    demo, rows = job
    found, _, _ = ms.map_estimates(demo, rows, tf.FULL_TICKS, MOUSE_CACHE)
    return [{"obs": e["obs"], "step_yaw": e["step_yaw"]} for e in found]


def unrounded_steps(obs: pd.DataFrame) -> np.ndarray:
    jobs = [(demo, g["player"].astype(str)) for demo, g in obs.groupby("demo", sort=True)]
    with ProcessPoolExecutor(3) as pool:
        parts = list(pool.map(_estimate, jobs))
    table = pd.DataFrame([e for part in parts for e in part]).set_index("obs")["step_yaw"]
    return table.reindex(range(len(obs))).to_numpy(float)


def ranks(pairs: pd.DataFrame, obs: pd.DataFrame, steps: np.ndarray) -> pd.DataFrame:
    log = np.log(steps)
    d = np.abs(log[pairs["a"].to_numpy()] - log[pairs["b"].to_numpy()])
    frame = pairs.assign(d=d, candidate=obs["player"].to_numpy()[pairs["b"]]).dropna(subset=["d"])
    rows = []
    for q, g in frame.groupby("a"):
        per = g.groupby("candidate")["d"].mean()
        truth = obs["player"].iloc[q]
        if truth not in per.index:
            continue
        rows.append({"query": q, "rank": int((per < per[truth]).sum() + 1),
                     "tied": int((per == per[truth]).sum() - 1), "candidates": len(per)})
    return pd.DataFrame(rows)


def main() -> None:
    tf.use_full_dataset(ROOT / "experiments" / "full_dataset")  # transfers of the 250-map run
    obs, _, _ = frozen.load()
    pairs = tf.transfer_pairs(obs)
    manifest = pd.read_csv(frozen.MANIFEST)
    when = dict(zip(manifest["match"] + "__" + manifest["map_game"],
                    pd.to_datetime(manifest["match_date"], utc=True), strict=True))
    date = obs["demo"].map(when).to_numpy()
    earlier = pairs[date[pairs["b"].to_numpy()] < date[pairs["a"].to_numpy()]]
    published = ps.sensitivity_steps(obs, ps.SENSITIVITY)
    raw = unrounded_steps(obs)
    both = np.isfinite(raw) & np.isfinite(published)
    rounds_to = int((np.round(raw[both], 6) == published[both]).sum())
    rows = []
    for scope, subset in (("all", pairs), ("earlier", earlier)):
        for label, steps in (("published", published), ("unrounded", raw)):
            r = ranks(subset, obs, steps)
            first = r["rank"] == 1
            rows.append({"queries": scope, "steps": label, "ranked_queries": len(r),
                         "players": obs["player"].iloc[r["query"]].nunique() if len(r) else 0,
                         "first_unique": int((first & (r["tied"] == 0)).sum()),
                         "first_shared": int((first & (r["tied"] > 0)).sum()),
                         "rank_above_1": int((~first).sum()),
                         "steps_finite": int(np.isfinite(steps).sum()), "observations": len(obs),
                         "unrounded_rounding_to_published": rounds_to, "both_finite": int(both.sum())})
    OUT.mkdir(exist_ok=True)
    table = pd.DataFrame(rows)
    table.to_csv(OUT / "ties.csv", index=False)
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
