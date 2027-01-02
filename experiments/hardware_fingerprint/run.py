# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Client frame rate as a hardware fingerprint, on the 14 development maps.

The measure, the tick rules and the estimators are in frames.py. Fixed before any full run, in addition:
  coverage   per map: sampled live ticks of alive players (tick % 8 == 0); share with a per-tick fps
             (at least 3 increasing entries); share with exactly 4 entries. Build = patch_version
             (data/mouse_sensitivity/headers.csv).
  ratio      Spearman correlation, over player-maps, between fps_quiet and counts_per_dx of
             experiments/mouse_sensitivity/estimates.csv (true counts / mouse_dx).
  stability  change between two player-maps = |ln(fps_quiet_a / fps_quiet_b)|. Groups of pairs: same
             player, same match; same player, different matches; teammates on the same map; opponents on
             the same map; different players, different matches. Reported: pairs, median, 95th percentile,
             share under 0.02 (a 2% difference, called the same value).
  LAN check  share of the variance of ln(fps_quiet) over player-maps explained by the match, by the team
             within the match (match x team, the team name of demo.parquet) and by the player; and per
             match x team: players, median, min and max of fps_quiet. Decision rule, fixed here: the
             feature tracks the event or the team's setup, and its identity value cannot be judged on
             these LAN demos, if the team within the match explains at least half of the variance, or if
             teammates on the same map differ no more (median) than the same player across matches.
  identity   protocol of experiments/tick_features/run.py: same 140 observations, pairs (all,
             cross-match, transfer), seed-0 folds, 1,000 player bootstrap draws. Hardware distance:
             |ln(fps_quiet_a / fps_quiet_b)|, NaN if either is missing; nothing is fitted in it.
             Sensitivity distance: |ln(step_a / step_b)| with the steps of
             experiments/mouse_sensitivity/estimates.csv (as there). A single group is scored on its raw
             distance; a set on the mean of its standardised groups (fold-disjoint reference pairs, as for
             the tick groups). Sets and paired differences (on the same pairs and draws):
               hardware alone;
               best set + sensitivity, against best set + sensitivity + hardware;
               movement + inspect, against movement + inspect + hardware.
  config     groups that a key binding or a game setting sets, so that a second person with the same
             config inherits them. They are left out of the behaviour-only sets:
               buy          buy binds set what is bought and in what order (buy.rank_*, buy delays);
               jump         scroll-wheel or spacebar jump is a key binding;
               sensitivity  an in-game setting (experiments/mouse_sensitivity/);
               habits       mostly behaviour, but it holds jumps_per_min and switch_per_min, which depend
                            on scroll-wheel jump and weapon-switch bindings; habits,buy is one distance,
                            so it goes as a whole.
             Behaviour-only = movement + inspect, the two timing groups the task names. pitch and routes
             are behaviour too but are not in that set (routes only exist for two maps of the same name).
             Hardware is neither: it describes the PC.
Numbers use the current extraction and will be rerun after the button timing fix (#166).

Usage (repo root, after experiments/tick_features/run.py, experiments/mouse_sensitivity/extract.py and
extract.py here): uv run experiments/hardware_fingerprint/run.py
Writes coverage.csv, estimates.csv, stability.csv, lan.csv, setups.csv and results.csv here.
"""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import frames as fr  # noqa: E402

_spec = importlib.util.spec_from_file_location("tick_features_scalar",
                                               HERE.parent / "tick_features" / "scalar.py")
sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sc)
rb, tf = sc.rb, sc.tf

CACHE = tf.ROOT / "data" / "hardware_fingerprint"
HEADERS = tf.ROOT / "data" / "mouse_sensitivity" / "headers.csv"
NAMES_FROM_OBS = False  # set by --full-dataset
SENSITIVITY = HERE.parent / "mouse_sensitivity" / "estimates.csv"
EVERY = 8
SAME_VALUE = 0.02
HW, SENS = "hardware", "sensitivity"
BEST = rb.BEST
BEST_SENS = f"{BEST} + {SENS}"
BEHAVIOUR = "movement + inspect"
SETS = {HW: [HW],
        BEST_SENS: [*tf.FEATURE_SETS[BEST], SENS], f"{BEST_SENS} + {HW}": [*tf.FEATURE_SETS[BEST], SENS, HW],
        BEHAVIOUR: ["movement", "inspect"], f"{BEHAVIOUR} + {HW}": ["movement", "inspect", HW]}
PAIRED = {f"{BEST_SENS} + {HW}": BEST_SENS, f"{BEHAVIOUR} + {HW}": BEHAVIOUR}
TESTS = ("all", "cross-match", "transfer")


def map_ticks(demo: str) -> tuple[pd.DataFrame, dict, dict, dict]:
    """Sampled ticks of one map with per-tick fps and scene; coverage row; team and name of each player."""
    folder = tf.TICKS.joinpath(*demo.split("__", 1))
    columns = ["tick", "phase", "steamid", "alive", "x", "y", "z"]
    t = pd.read_parquet(folder / "ticks.parquet", columns=columns)
    t = t[(t["tick"] % EVERY == 0) & t["alive"].astype(bool) & (t["phase"] != "post")].copy()
    t["steamid"] = t["steamid"].astype(str)
    h = pd.read_parquet(CACHE / f"{demo}.parquet").drop_duplicates(["tick", "steamid"])
    t = t.merge(h, on=["tick", "steamid"], how="left")
    t["fps"] = fr.tick_fps(t["entries"].fillna(0), t["render_first"], t["render_last"],
                           t["increasing"].fillna(False).astype(bool))
    t["near"] = fr.nearby(t)
    ev = pd.read_parquet(folder / "events.parquet", columns=["tick", "type"])
    fight = fr.combat(t["tick"].to_numpy(), ev.loc[ev["type"].isin(["shot", "hurt"]), "tick"].to_numpy())
    t["scene"] = fr.scene((t["phase"] == "live").to_numpy(), t["near"].to_numpy(), fight)
    live = t[t["phase"] == "live"]
    cover = {"demo_id": demo, "sampled_live_ticks": len(live),
             "share_with_fps": float(live["fps"].notna().mean()),
             "share_4_entries": float((live["entries"] == 4).mean())}
    meta = pd.read_parquet(folder / "demo.parquet")
    teams = dict(zip(meta["steamid"].astype(str), meta["team"].astype(str), strict=True))
    names = dict(zip(meta["steamid"].astype(str), meta["name"], strict=True))
    return t, cover, teams, names


def pair_groups(e: pd.DataFrame) -> pd.DataFrame:
    """Every pair of player-maps with an fps_quiet, its change and its group (docstring)."""
    v = e.dropna(subset=["fps_quiet"]).reset_index(drop=True)
    i, j = np.triu_indices(len(v), k=1)
    col = {c: v[c].to_numpy() for c in ("player", "match", "demo_id", "team")}
    change = np.abs(np.log(v["fps_quiet"].to_numpy()[i] / v["fps_quiet"].to_numpy()[j]))
    same_p, same_m = col["player"][i] == col["player"][j], col["match"][i] == col["match"][j]
    same_d, same_t = col["demo_id"][i] == col["demo_id"][j], col["team"][i] == col["team"][j]
    group = np.select(
        [same_p & same_m, same_p & ~same_m, ~same_p & same_d & same_t, ~same_p & same_d & ~same_t,
         ~same_p & ~same_m],
        ["same player, same match", "same player, different matches", "teammates, same map",
         "opponents, same map", "different players, different matches"], default="")
    return pd.DataFrame({"group": group, "change": change})[group != ""]


def stability(e: pd.DataFrame) -> pd.DataFrame:
    pairs = pair_groups(e)
    rows = []
    for name in ("same player, same match", "same player, different matches", "teammates, same map",
                 "opponents, same map", "different players, different matches"):
        c = pairs.loc[pairs["group"] == name, "change"].to_numpy()
        if len(c):
            rows.append({"group": name, "pairs": len(c), "median": np.median(c), "p95": np.quantile(c, 0.95),
                         "share_same_value": float(np.mean(c < SAME_VALUE))})
    return pd.DataFrame(rows)


def lan(e: pd.DataFrame, table: pd.DataFrame) -> pd.DataFrame:
    v = e.dropna(subset=["fps_quiet"])
    logs = np.log(v["fps_quiet"].to_numpy())
    r2 = {"match": fr.r_squared(logs, v["match"]),
          "team within match": fr.r_squared(logs, v["match"] + "|" + v["team"]),
          "player": fr.r_squared(logs, v["player"])}
    med = table.set_index("group")["median"]
    teammates = med.get("teammates, same map", np.nan)
    across = med.get("same player, different matches", np.nan)
    tracks = bool(r2["team within match"] >= 0.5 or teammates <= across)
    rows = [{"measure": f"r2 {k}", "value": x} for k, x in r2.items()]
    rows += [{"measure": "median change, teammates same map", "value": teammates},
             {"measure": "median change, same player different matches", "value": across},
             {"measure": "tracks the setup (decision rule)", "value": float(tracks)}]
    return pd.DataFrame(rows)


def setups(e: pd.DataFrame) -> pd.DataFrame:
    v = e.dropna(subset=["fps_quiet"])
    per_player = v.groupby(["match", "team", "player"])["fps_quiet"].median().reset_index()
    return per_player.groupby(["match", "team"])["fps_quiet"].agg(
        players="size", median="median", min="min", max="max").reset_index()


def identity(run: dict, fps: np.ndarray, step: np.ndarray) -> pd.DataFrame:
    obs, player, tests = run["obs"], run["player"], run["tests"]
    fold = rb.folds(run["n_players"], player, tf.SEED)
    base = tf.Baseline(run["features"], player)
    log_fps, log_step = np.log(fps), np.log(step)
    raw = {}
    for name, pairs in tests.items():
        a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
        dist = tf.group_distances(pairs, obs, run["tick"], base, fold)
        dist[HW] = np.abs(log_fps[a] - log_fps[b])
        dist[SENS] = np.abs(log_step[a] - log_step[b])
        raw[name] = dist
    groups = [tf.BASELINE, *tf.TICK_GROUPS, SENS, HW]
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
            if label in PAIRED:
                row |= {k.replace("d_", "vs_without_", 1): v
                        for k, v in tf.paired(distance[label], distance[PAIRED[label]], **on).items()}
            rows.append(row)
    return pd.DataFrame(rows)


def full_dataset_out() -> Path:
    """--full-dataset: the inputs of experiments/full_dataset/ (data/full_dataset/), outputs in
    experiments/full_dataset/followups/<this folder>/. Names come from the observations, which carry the
    public HLTV name there (manifest.py); demo.parquet holds the in-game name."""
    global CACHE, HEADERS, NAMES_FROM_OBS  # noqa: PLW0603
    tf.use_full_dataset(HERE)
    CACHE, NAMES_FROM_OBS = tf.ROOT / "data" / "full_dataset" / HERE.name, True
    HEADERS = tf.ROOT / "data" / "full_dataset" / "mouse_sensitivity" / "headers.csv"
    return tf.FULL_OUT / "followups" / HERE.name


def main(out: Path = HERE, sensitivity: Path = SENSITIVITY) -> None:
    run = rb.setup()
    obs = run["obs"]
    rows, coverage, names = [], [], {}
    for demo, group in obs.groupby("demo", sort=False):
        t, cover, team_of, name_of = map_ticks(demo)
        names |= name_of
        coverage.append(cover)
        by_player = dict(tuple(t.groupby("steamid", sort=False)))
        for i, sid in group["player"].items():
            g = by_player[sid]
            rows.append({"obs": i, "demo_id": demo, "player": sid, "team": team_of[sid],
                         **fr.estimates(g["fps"].to_numpy(), g["scene"].to_numpy())})
    if NAMES_FROM_OBS:
        names = dict(zip(obs["player"].astype(str), obs["name"], strict=True))
    e = pd.DataFrame(rows).set_index("obs").loc[obs.index]
    e.insert(1, "match", e["demo_id"].str.split("__").str[0])
    public = rb.public_names(names)  # the committed files carry the public name, never the SteamID
    sens = pd.read_csv(sensitivity)[["demo_id", "player", "name", "step_yaw", "counts_per_dx"]]
    sens = sens.rename(columns={"player": "public"})  # mouse_sensitivity writes the public name
    e = (e.reset_index().assign(public=e["player"].map(public).to_numpy())
         .merge(sens, on=["demo_id", "public"], how="left").drop(columns="public")
         .set_index("obs").loc[obs.index])
    cover = pd.DataFrame(coverage).merge(pd.read_csv(HEADERS), on="demo_id", how="left")
    stab = stability(e)
    lan_table = lan(e, stab)
    spearman = e[["fps_quiet", "counts_per_dx"]].rank().corr().iloc[0, 1]
    lan_table = pd.concat([lan_table, pd.DataFrame([{"measure": "spearman fps_quiet vs counts_per_dx",
                                                     "value": spearman}])], ignore_index=True)
    results = identity(run, e["fps_quiet"].to_numpy(float), e["step_yaw"].to_numpy(float))
    out.mkdir(parents=True, exist_ok=True)
    cover.round(4).to_csv(out / "coverage.csv", index=False)
    e.assign(player=e["player"].map(public)).round(4).to_csv(out / "estimates.csv", index=False)
    stab.round(4).to_csv(out / "stability.csv", index=False)
    lan_table.round(4).to_csv(out / "lan.csv", index=False)
    setups(e).round(1).to_csv(out / "setups.csv", index=False)
    results.round(4).to_csv(out / "results.csv", index=False)
    print(cover.round(3).to_string(index=False))
    print(stab.round(4).to_string(index=False))
    print(lan_table.round(4).to_string(index=False))
    print(setups(e).round(1).to_string(index=False))
    shown = ["test", "features", "auc", "auc_lo", "auc_hi", "detect", "pos", "pos_players",
             "vs_without_auc", "vs_without_auc_lo", "vs_without_auc_hi"]
    print(results[[c for c in shown if c in results]].round(3).to_string(index=False))


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(description="Client frame rate as a hardware fingerprint, 14 dev maps.")
    cli.add_argument("--v1", action="store_true", help="V1 rerun, see experiments/V1_RERUN.md")
    cli.add_argument("--full-dataset", action="store_true",
                     help="the full dataset, see experiments/full_dataset/followups/SUMMARY.md")
    args = cli.parse_args()
    if args.v1 and args.full_dataset:
        cli.error("--v1 and --full-dataset are two data sets: choose one")
    if args.v1:  # also reads the V1 mouse sensitivity estimates
        main(tf.use_v1(HERE), SENSITIVITY.parent / "v1" / SENSITIVITY.name)
    elif args.full_dataset:  # also reads the full-dataset mouse sensitivity estimates
        out = full_dataset_out()
        main(out, out.parent / "mouse_sensitivity" / SENSITIVITY.name)
    else:
        main()
