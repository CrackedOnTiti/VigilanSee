# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "scikit-learn==1.10.0"]
# ///
"""Part 2 of experiments/full_dataset_all/: the main results again, on every usable map.

Each step runs the committed script of the 250-map run, unchanged, in the all-maps mode of
experiments/tick_features/run.py (environment variable FULL_DATASET=all, set here; see that module's text):
the same observations rule, pair rules, 5 player folds, seed 0 and 1,000 player draws, on every map that
stream.py and checkpoint.py made usable. Its outputs go under experiments/full_dataset_all/, in the folder
of the same name as in the 250-map run. Fixed before any of these steps ran (committed before the run):

  best      experiments/tick_features/run.py main(): every feature set and group on the three tests (all,
            cross-match, transfer), as in experiments/full_dataset/tick_features/. Writes tick_features/.
            transfer_ranks.csv is written but not read: with the pair cap the candidates of a query are a
            sample, so its ranks are not those of the 250-map run.
  mouse     experiments/mouse_sensitivity/run.py main(): the best set with and without sensitivity, and
            sensitivity alone, on the three tests. The per-map estimates come from the stream
            (data/full_dataset/mouse_estimates/, map_estimates() of that script on every player of the map);
            each observation takes its own player's entry. Writes followups/mouse_sensitivity/.
  profile   experiments/full_dataset/followups/profile_size.py main(), its rules unchanged, except:
              players  map_distances() keeps n x n matrices over the observations (3.1 GB each for 19,650,
                       one per pair of folds) and the trials grow with games times candidates, so the step
                       runs on a fixed subsample of players: every transfer player of transfers.json, plus
                       players drawn from those with at least PROFILE_MIN_MAPS = 5 maps, in the order of
                       numpy default_rng([0, 5]).permutation over their SteamIDs sorted as text, until
                       PROFILE_PLAYERS = 150 players are chosen. Every observation of a chosen player is
                       kept; nothing else. Folds, draws, pairs and references are then built on them by the
                       unchanged setup, as for a smaller data set.
              K_max    POPULATIONS = 4, 6, 8 and 10 (10 added), each reported if it holds at least
                       MIN_GENUINE = 20 genuine scored games, as before. population.csv gives how many
                       games and players each k holds.
              check    distance_check.csv compares this distance with the mouse step's results, which are
                       on every player: on the subsample they are not expected to agree.
              sens     the sensitivity step of each observation is joined on the whole roster, before the
                       subsample (select_profile()): public names of players sharing a name carry a suffix
                       from the whole roster. sensitivity_join.csv counts the rows of the mouse step's
                       estimates.csv that belong to the chosen players and how many the subsample carries.
            Writes followups/profile_size/.
  cells     experiments/weapon_context/cells.py score(), unchanged, on the cells_v3 records of
            cells_stream.py (map_records() of that script, strict burst cut-off, live shots only). Sensitivity from the mouse step. Its check.csv compares its best
            set with the best step here (the 250-map script reads the 250-map results; that column is
            replaced by this run's). Writes weapon_context/cells/.
  compare   counts.csv and comparison.csv: every headline row against the 250-map run, with intervals, and
            the pairs and players each rests on.

Order: best, mouse, profile, cells, compare (each later step reads the mouse step's estimates).
Usage (repo root, after stream.py and checkpoint.py): uv run experiments/full_dataset_all/rerun.py STEP
"""
import argparse
import importlib.util
import os
import pickle
import sys
from pathlib import Path

os.environ["FULL_DATASET"] = "all"  # before any tick_features module is loaded

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
EXP = ROOT / "experiments"
BASE = ROOT / "data" / "full_dataset"
MOUSE_EST, CELLS = BASE / "mouse_estimates", BASE / "cells_v3"
OUT = Path("experiments/full_dataset_all")  # outputs, relative to the repo root (main() runs from there)
MOUSE_OUT = OUT / "followups" / "mouse_sensitivity"
PROFILE_PLAYERS, PROFILE_MIN_MAPS = 150, 5
POPULATIONS = (4, 6, 8, 10)
HELD_OUT = "singapore|major|heldout"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def refuse_held_out(obs: pd.DataFrame) -> None:
    if obs["match"].str.contains(HELD_OUT, case=False).any() or obs["demo"].str.contains(
            HELD_OUT, case=False).any():
        raise SystemExit("held-out map in the observations")


def best(resamples: int) -> None:
    tf = _load("tick_features_run", EXP / "tick_features" / "run.py")
    out = tf.use_full_dataset(Path("tick_features"))
    assert out == Path("experiments/full_dataset_all/tick_features"), out
    obs, _, _ = tf.load_observations()
    refuse_held_out(obs)
    tf.main(resamples, ticks=tf.TICKS, fingerprints=tf.FINGERPRINTS, cache=tf.CACHE, out=out,
            transfers=dict(tf.TRANSFERS))


def cached_map_estimates(demo: str, rows: pd.Series, ticks: Path, cache: Path) -> tuple[list[dict], dict, dict]:
    """map_estimates() of mouse_sensitivity/run.py, read from the stream's per-map record of that function."""
    record = pickle.loads((MOUSE_EST / f"{demo}.pkl").read_bytes())
    estimates = [{**record["estimates"][sid], "obs": i} for i, sid in rows.items()]
    return estimates, record["cover"], record["names"]


def mouse(resamples: int) -> None:
    ms = _load("mouse_run", EXP / "mouse_sensitivity" / "run.py")
    out = ms.full_dataset_out()
    assert out == Path("experiments/full_dataset_all/followups/mouse_sensitivity"), out
    ms.CACHE = MOUSE_EST  # headers.csv: the patch of each map's header (checkpoint.py)
    ms.map_estimates = cached_map_estimates
    ms.tf.RESAMPLES = resamples
    ms.rb.tf.RESAMPLES = resamples
    original = ms.rb.setup
    ms.rb.setup = lambda resamples=resamples: original(resamples)
    ms.main(out, workers=1)  # relative: main() runs from the repo root


def profile_players(obs: pd.DataFrame, transfers: dict) -> np.ndarray:
    """The profile step's player subsample (module text), as a mask over the observations."""
    lower = {k.lower() for k in transfers}
    player = obs["player"].astype(str)
    moved = set(player[obs["name"].str.lower().isin(lower)])
    maps = player.value_counts()
    pool = sorted(set(maps.index[maps >= PROFILE_MIN_MAPS]) - moved)
    order = np.random.default_rng([0, 5]).permutation(len(pool))
    chosen = moved | {pool[i] for i in order[:max(PROFILE_PLAYERS - len(moved), 0)]}
    return player.isin(chosen).to_numpy()


def select_profile(obs: pd.DataFrame, features: pd.DataFrame, tick: list, keep: np.ndarray, steps) -> tuple:
    """The profile subsample's rows. steps(obs) gives the sensitivity step of every observation of the whole
    roster: it is joined there, before the selection, and kept as obs' step_yaw column with the same rows,
    so the public name suffixes of the whole roster hold (profile_size.observation_steps reads it)."""
    joined = np.asarray(steps(obs), float)
    if len(joined) != len(obs):
        raise ValueError("sensitivity steps do not cover the observations")
    index = np.flatnonzero(keep)
    chosen = obs.iloc[index].assign(step_yaw=joined[index]).reset_index(drop=True)
    return chosen, features.iloc[index].reset_index(drop=True), [tick[i] for i in index]


def sensitivity_coverage(obs: pd.DataFrame, keep: np.ndarray, path: Path) -> dict:
    """Rows of the sensitivity CSV that belong to the selected players (public names of the whole roster),
    and how many of them the selected observations carry."""
    public = _load("robustness", EXP / "tick_features" / "robustness.py").public_names(
        dict(zip(obs["player"].astype(str), obs["name"], strict=True)))
    selected = obs.loc[keep]
    names = set(selected["player"].astype(str).map(public))
    sens = pd.read_csv(path)[["demo_id", "player", "step_yaw"]]
    rows = sens[sens["player"].isin(names)]
    carried = set(zip(selected["demo"], selected["player"].astype(str).map(public), strict=True))
    found = rows[[k in carried for k in zip(rows["demo_id"], rows["player"], strict=True)]]
    return {"csv_rows_selected_players": len(rows), "csv_rows_joined": len(found),
            "csv_finite_steps": int(np.isfinite(rows["step_yaw"]).sum()),
            "joined_finite_steps": int(np.isfinite(found["step_yaw"]).sum())}


def profile(resamples: int) -> None:
    ps = _load("followups_profile_size", EXP / "full_dataset" / "followups" / "profile_size.py")
    ps.OUT = OUT / "followups" / "profile_size"
    ps.SENSITIVITY, ps.MOUSE_RESULTS = MOUSE_OUT / "estimates.csv", MOUSE_OUT / "results.csv"
    ps.POPULATIONS = POPULATIONS
    tf = ps.tf
    load = tf.load_observations

    def subsample(*args, **kwargs):
        obs, features, tick = load(*args, **kwargs)
        refuse_held_out(obs)
        keep = profile_players(obs, tf.TRANSFERS)
        path = MOUSE_OUT / "estimates.csv"
        coverage = sensitivity_coverage(obs, keep, path)
        print(f"profile subsample: {obs.loc[keep, 'player'].nunique()} players, {int(keep.sum())} observations,"
              f" sensitivity {coverage}", flush=True)
        pd.DataFrame([coverage]).to_csv(OUT / "followups" / "profile_size" / "sensitivity_join.csv", index=False)
        return select_profile(obs, features, tick, keep, lambda o: ps.sensitivity_steps(o, path))
    tf.load_observations = subsample
    ps.main(resamples)


def cells(resamples: int) -> None:
    ce = _load("weapon_cells", EXP / "weapon_context" / "cells.py")
    ce.OUT, ce.CACHE = OUT / "weapon_context" / "cells", CELLS
    load = ce.wc._load

    def patched(name, path):
        module = load(name, path)
        if name == "followups_groups":
            module.SENSITIVITY = MOUSE_OUT / "estimates.csv"
        return module
    ce.wc._load = patched
    ce.score(resamples)
    check = pd.read_csv(ce.OUT / "check.csv")
    published = pd.read_csv(OUT / "tick_features" / "results.csv").set_index(["test", "features"])["auc"]
    check["auc_tick_features"] = [published.get((t, "habits,buy + jump + movement + inspect"), np.nan)
                                  for t in check["test"]]
    check.to_csv(ce.OUT / "check.csv", index=False)


def main() -> None:
    cli = argparse.ArgumentParser(description="The main results on every usable map.")
    cli.add_argument("step", choices=["best", "mouse", "profile", "cells", "compare"])
    cli.add_argument("--resamples", type=int, default=1000)
    args = cli.parse_args()
    os.chdir(ROOT)  # the scripts' paths are relative to the repo root
    if args.step == "compare":
        sys.path.insert(0, str(HERE))
        import compare  # noqa: PLC0415
        compare.main()
    else:
        {"best": best, "mouse": mouse, "profile": profile, "cells": cells}[args.step](args.resamples)


if __name__ == "__main__":
    main()
