# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Mouse sensitivity on the 14 development maps: coverage, estimates, stability, pro check, identity test.

The method and the tick rules are in sensitivity.py. Fixed before any full run, in addition:
  coverage     per map: live ticks of alive players in the tick tables; share with a mouse_dx and mouse_dy
               value, share with mouse movement (dx or dy not 0). Build = patch_version of the header.
  stability    on the unscoped yaw step of each player-map with an estimate, and separately on the scoped
               step: change between two maps = |ln(step_a / step_b)| (a relative change; 0.01 is 1%).
               Same player: every pair of that player's maps. Different players: every pair of player-maps
               of two different players. Reported: pairs, median, 5th and 95th percentile, max, share under
               0.005 (the same setting, given the 0.1% grid), and for different players the share above the
               largest same-player change.
  change rule  a change larger than the largest same-player change seen on these maps is called unusual
               for the same person. The rule is fixed here; its value comes from the data.
  pro check    pro_settings.csv (written by hand from public pages, with source and read date) lists
               in-game sensitivity. Players tried: the 40 in order of number of maps, then name, until 8
               have a page with a sensitivity. Expected step = listed sensitivity x 0.022 (default m_yaw);
               compared with the median of our steps over the player's maps.
  identity     the protocol of experiments/tick_features/run.py: same 140 observations, pairs (all,
               cross-match, transfer), seed-0 folds, 1,000 player bootstrap draws. Sensitivity distance:
               |ln(step_a / step_b)| of the unscoped yaw steps, NaN if either is missing; nothing is fitted
               in it. A single group is scored on its raw distance; a set on the mean of its standardised
               groups (mean / std over the fold-disjoint reference pairs, as for the tick groups). Sets:
               sensitivity alone, the best set (habits,buy + jump + movement + inspect), the best set plus
               sensitivity. Paired difference: best set plus sensitivity minus best set, on the same pairs
               and draws.
Numbers use the current extraction and will be rerun after the button timing fix.

Usage (repo root, after experiments/tick_features/run.py and extract.py):
  uv run experiments/mouse_sensitivity/run.py
Writes coverage.csv, estimates.csv, players.csv, stability.csv, results.csv and, if pro_settings.csv
exists, pro_check.csv here.
"""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sensitivity as sv  # noqa: E402

_spec = importlib.util.spec_from_file_location("tick_features_scalar",
                                               HERE.parent / "tick_features" / "scalar.py")
sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sc)
rb, tf = sc.rb, sc.tf

CACHE = tf.ROOT / "data" / "mouse_sensitivity"
NAMES_FROM_OBS = False  # set by --full-dataset
SENS = "sensitivity"
BEST = rb.BEST
BEST_SENS = f"{BEST} + {SENS}"
SETS = {SENS: [SENS], BEST: tf.FEATURE_SETS[BEST], BEST_SENS: [*tf.FEATURE_SETS[BEST], SENS]}
TESTS = ("all", "cross-match", "transfer")
SAME_SETTING = 0.005
TICK_COLUMNS = ["tick", "round", "phase", "steamid", "alive", "btn_attack", "weapon", "pitch", "yaw"]


def map_frames(demo: str) -> tuple[pd.DataFrame, dict]:
    """The tick table of one map joined with its mouse fields, and its coverage row."""
    folder = tf.TICKS.joinpath(*demo.split("__", 1))
    t = pd.read_parquet(folder / "ticks.parquet", columns=TICK_COLUMNS)
    t["steamid"] = t["steamid"].astype(str)
    m = pd.read_parquet(CACHE / f"{demo}.parquet")
    m = m.drop_duplicates(["tick", "steamid"])
    t = t.merge(m, on=["tick", "steamid"], how="left")
    live = t[(t["phase"] == "live") & t["alive"].astype(bool)]
    cover = {"demo_id": demo, "live_alive_ticks": len(live),
             "share_mouse_dx": float(live["mouse_dx"].notna().mean()),
             "share_mouse_dy": float(live["mouse_dy"].notna().mean()),
             "share_mouse_moved": float(((live["mouse_dx"].fillna(0) != 0)
                                         | (live["mouse_dy"].fillna(0) != 0)).mean())}
    return t.sort_values(["steamid", "tick"], kind="stable"), cover


def log_changes(steps: pd.DataFrame, column: str) -> dict[str, np.ndarray]:
    """|ln(step_a / step_b)| for every pair of player-maps with a value, split by same / different player."""
    v = steps.dropna(subset=[column])
    logs, who = np.log(v[column].to_numpy()), v["player"].to_numpy()
    i, j = np.triu_indices(len(v), k=1)
    change = np.abs(logs[i] - logs[j])
    same = who[i] == who[j]
    return {"same player": change[same], "different players": change[~same]}


def stability(steps: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for kind, column in (("unscoped", "step_yaw"), ("scoped", "step_scoped")):
        found = log_changes(steps, column)
        top = found["same player"].max() if len(found["same player"]) else np.nan
        for comparison, change in found.items():
            if not len(change):
                continue
            row = {"step": kind, "comparison": comparison, "pairs": len(change),
                   "median": np.median(change), "p05": np.quantile(change, 0.05),
                   "p95": np.quantile(change, 0.95), "max": change.max(),
                   "share_same_setting": float(np.mean(change < SAME_SETTING))}
            if comparison == "different players":
                row["share_above_same_player_max"] = float(np.mean(change > top))
            rows.append(row)
    return pd.DataFrame(rows)


def players(steps: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (pid, name), g in steps.groupby(["player", "name"]):
        row = {"player": pid, "name": name, "maps": len(g)}
        for kind, column in (("yaw", "step_yaw"), ("scoped", "step_scoped")):
            v = g[column].dropna()
            row |= {f"maps_{kind}": len(v), f"step_{kind}_median": v.median() if len(v) else np.nan,
                    f"step_{kind}_min": v.min() if len(v) else np.nan,
                    f"step_{kind}_max": v.max() if len(v) else np.nan,
                    f"max_change_{kind}": float(np.log(v.max() / v.min())) if len(v) > 1 else np.nan}
        row["sensitivity_median"] = row["step_yaw_median"] / sv.M_YAW
        rows.append(row)
    return pd.DataFrame(rows)


def pro_check(table: pd.DataFrame, path: Path = HERE / "pro_settings.csv") -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    listed = pd.read_csv(path)
    out = listed.merge(table[["name", "maps_yaw", "step_yaw_median", "step_yaw_min", "step_yaw_max"]],
                       on="name", how="left")
    out["expected_step"] = out["listed_sensitivity"] * sv.M_YAW
    out["ours_over_listed"] = out["step_yaw_median"] / out["expected_step"]
    return out


def identity(run: dict, steps: np.ndarray) -> pd.DataFrame:
    obs, player, tests = run["obs"], run["player"], run["tests"]
    fold = rb.folds(run["n_players"], player, tf.SEED)
    base = tf.Baseline(run["features"], player)
    log_step = np.log(steps)
    raw = {}
    for name, pairs in tests.items():
        dist = tf.group_distances(pairs, obs, run["tick"], base, fold)
        dist[SENS] = np.abs(log_step[pairs["a"].to_numpy()] - log_step[pairs["b"].to_numpy()])
        raw[name] = dist
    groups = [tf.BASELINE, *tf.TICK_GROUPS, SENS]
    rows = []
    for name in TESTS:
        pairs = tests[name]
        ref = "all" if name == "transfer" else name
        z = sc.standardised(raw[name], pairs, tests[ref], raw[ref], fold, groups=groups,
                            fitted={tf.BASELINE: tf.held_out})
        a, b, same = (pairs[c].to_numpy() for c in ("a", "b", "same"))
        on = {"same": same, "pa": player[a], "pb": player[b], "draws": run["draws"]}
        distance = {label: tf.set_distance(z, members) if len(members) > 1
                    else raw[name][members[0]].to_numpy() for label, members in SETS.items()}
        for label in SETS:
            row = {"test": name, "features": label, **tf.measure(distance[label], **on)}
            if label == BEST_SENS:
                row |= {k.replace("d_", "vs_best_", 1): v
                        for k, v in tf.paired(distance[label], distance[BEST], **on).items()}
            rows.append(row)
    return pd.DataFrame(rows)


def full_dataset_out() -> Path:
    """--full-dataset: the inputs of experiments/full_dataset/ (data/full_dataset/), outputs in
    experiments/full_dataset/followups/<this folder>/. Names come from the observations, which carry the
    public HLTV name there (manifest.py); demo.parquet holds the in-game name."""
    global CACHE, NAMES_FROM_OBS
    tf.use_full_dataset(HERE)
    CACHE, NAMES_FROM_OBS = tf.ROOT / "data" / "full_dataset" / HERE.name, True
    return tf.FULL_OUT / "followups" / HERE.name


def map_estimates(demo: str, rows: pd.Series, ticks: Path, cache: Path) -> tuple[list[dict], dict, dict]:
    """Estimates of every observation of one map, its coverage row and its in-game names."""
    global CACHE  # a worker process gets the paths of the parent
    CACHE, tf.TICKS = cache, ticks
    t, cover = map_frames(demo)
    meta = pd.read_parquet(tf.TICKS.joinpath(*demo.split("__", 1)) / "demo.parquet")
    by_player = dict(tuple(t.groupby("steamid", sort=False)))
    estimates = [{"obs": i, "demo_id": demo, "player": sid, **sv.estimates(sv.samples(by_player[sid]))}
                 for i, sid in rows.items()]
    return estimates, cover, dict(zip(meta["steamid"].astype(str), meta["name"], strict=True))


def main(out: Path = HERE, workers: int = 1) -> None:
    run = rb.setup()
    obs = run["obs"]
    names = {}
    estimates, coverage = [], []
    groups = [(demo, rows["player"]) for demo, rows in obs.groupby("demo", sort=False)]
    if workers > 1:  # the same function per map in a process pool: same numbers, map order kept
        from concurrent.futures import ProcessPoolExecutor  # noqa: PLC0415
        with ProcessPoolExecutor(workers) as pool:
            parts = list(pool.map(map_estimates, *zip(*groups, strict=True), [tf.TICKS] * len(groups),
                                  [CACHE] * len(groups)))
    else:
        parts = [map_estimates(demo, rows, tf.TICKS, CACHE) for demo, rows in groups]
    for found, cover, name_of in parts:
        estimates += found
        coverage.append(cover)
        names |= name_of
    if NAMES_FROM_OBS:
        names = dict(zip(obs["player"].astype(str), obs["name"], strict=True))
    steps = pd.DataFrame(estimates).set_index("obs").loc[obs.index]
    steps.insert(2, "name", steps["player"].map(names))
    headers = pd.read_csv(CACHE / "headers.csv")
    cover = pd.DataFrame(coverage).merge(headers, on="demo_id", how="left")
    table = players(steps)
    results = identity(run, steps["step_yaw"].to_numpy(float))
    out.mkdir(parents=True, exist_ok=True)
    public = rb.public_names(names)  # the committed files carry the public name, never the SteamID
    cover.round(4).to_csv(out / "coverage.csv", index=False)
    steps.assign(player=steps["player"].map(public)).round(6).to_csv(out / "estimates.csv", index=False)
    table.assign(player=table["player"].map(public)).round(6).to_csv(out / "players.csv", index=False)
    stability(steps).round(5).to_csv(out / "stability.csv", index=False)
    checked = pd.DataFrame() if NAMES_FROM_OBS else pro_check(table)  # its 8 players are the dev set's
    if len(checked):  # no pro_settings.csv: the check was skipped (SUMMARY says why)
        checked.round(4).to_csv(out / "pro_check.csv", index=False)
    results.round(4).to_csv(out / "results.csv", index=False)
    print(cover.round(3).to_string(index=False))
    print(stability(steps).round(4).to_string(index=False))
    shown = ["test", "features", "auc", "auc_lo", "auc_hi", "detect", "pos", "neg", "pos_players",
             "vs_best_auc", "vs_best_auc_lo", "vs_best_auc_hi"]
    print(results[[c for c in shown if c in results]].round(3).to_string(index=False))


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(description="Mouse sensitivity from raw mouse input, 14 dev maps.")
    cli.add_argument("--v1", action="store_true", help="V1 rerun, see experiments/V1_RERUN.md")
    cli.add_argument("--full-dataset", action="store_true",
                     help="the full dataset, see experiments/full_dataset/followups/SUMMARY.md")
    cli.add_argument("--workers", type=int, default=1, help="processes for the per-map estimates")
    args = cli.parse_args()
    if args.v1 and args.full_dataset:
        cli.error("--v1 and --full-dataset are two data sets: choose one")
    main(tf.use_v1(HERE) if args.v1 else full_dataset_out() if args.full_dataset else HERE, args.workers)
