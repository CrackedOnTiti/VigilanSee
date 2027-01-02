# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Parts 2 and 3 of the follow-ups, on the 250 maps of experiments/full_dataset/.

Same protocol, data, pairs, folds, seeds and bootstrap draws as experiments/tick_features/run.py with
--full-dataset: this script imports it and repeats its main() setup in the same order, so the best-set
rows must come out identical to experiments/full_dataset/tick_features/results.csv (checked, check.csv).
Fixed before any result was seen (committed before the run):

Part 2, the removals (removals.csv). pitch and routes were taken out of the best set; the best set today
is habits,buy + jump + movement + inspect. Reading taken: "as today" is the set before those removals,
habits,buy + every tick group (pitch, inspect, jump, movement, routes); the three other versions take out
pitch, routes, or both. The last one is the best set: it is the final set, as one measured row. The four
versions run on the same pairs and draws of the three tests (all, cross-match, transfer). Each row has the
AUC and detect@5%, and the paired difference against "as today" and against the final set.

Part 3, what drops after a team change (team_change.csv, team_change_drop.csv).
  groups      habits and buy each get their own distance, fitted the same way on the habits.* or buy.*
              columns only (as experiments/behaviour_only/). Sensitivity: |ln(step_a / step_b)| of the
              unscoped yaw steps of followups/mouse_sensitivity/estimates.csv, NaN if either is missing.
              Kinds, from GROUP_KIND in tick_features and the config list of experiments/hardware_
              fingerprint/run.py: config = buy, jump, sensitivity (buy binds, jump binding, an in-game
              setting); behaviour = habits, movement, inspect, plus pitch and routes (behaviour, not in
              the best set; routes only on two maps of the same map name).
  sets        each group alone (on its raw distance, as tick_features scores a single group); the best
              set split into its five groups, habits + buy + jump + movement + inspect, equal weights on
              the standardised distances; that split set minus each of its five groups; the best set as
              defined (habits,buy as one distance) for reference.
  pair sets   transfer: the transfer pairs of tick_features (after-map query against the before-maps and
              against other players' maps). cross-match: the sampled cross-match pairs. cross-match, same
              players: the cross-match pairs with a transfer player on either side (the same players where
              possible: their genuine pairs inside one team, against impostors). Genuine pairs whose two
              maps lie on both sides of the move are left out: they are transfer pairs. (Fixed after the
              first run, which kept them: 671 of its 1,027 genuine pairs. The rule above was already
              this one; the code did not apply it.)
  drop        per row, AUC on transfer minus AUC on cross-match (and on cross-match, same players). The
              pairs differ, so the difference is not paired by pair; its 95% interval comes from the same
              1,000 player draws applied to both (one replicate difference per draw). A negative value is
              a loss after the move.
Report only: no group is called config-free or a sign of a new player from these numbers.

Usage (repo root, after experiments/tick_features/run.py --full-dataset has built its cache and
experiments/mouse_sensitivity/run.py --full-dataset):
  uv run experiments/full_dataset/followups/groups.py [--resamples 1000]
Writes experiments/full_dataset/followups/groups/{removals,team_change,team_change_drop,check}.csv.
"""
import argparse
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
OUT = HERE / "groups"
EXP = ROOT / "experiments"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tf = _load("tick_features_run", EXP / "tick_features" / "run.py")
rb = _load("tick_features_robustness", EXP / "tick_features" / "robustness.py")
BASELINE, BEST = tf.BASELINE, "habits,buy + jump + movement + inspect"
SENS = "sensitivity"
SENSITIVITY = HERE / "mouse_sensitivity" / "estimates.csv"
PUBLISHED = EXP / "full_dataset" / "tick_features" / "results.csv"

REMOVALS = {
    "as today (habits,buy + all tick groups)": [BASELINE, "pitch", "inspect", "jump", "movement", "routes"],
    "without pitch": [BASELINE, "inspect", "jump", "movement", "routes"],
    "without routes": [BASELINE, "pitch", "inspect", "jump", "movement"],
    "without pitch and routes (final set)": [BASELINE, "inspect", "jump", "movement"],
}
TODAY, FINAL = next(iter(REMOVALS)), list(REMOVALS)[-1]

KIND = {"habits": "behaviour", "buy": "config", "jump": "config", SENS: "config", "movement": "behaviour",
        "inspect": "behaviour", "pitch": "behaviour", "routes": "behaviour"}
SPLIT = ["habits", "buy", "jump", "movement", "inspect"]
SPLIT_LABEL = "habits + buy + jump + movement + inspect"


def team_change_sets() -> dict[str, tuple[str, list[str]]]:
    sets = {g: (f"{KIND[g]}, alone", [g]) for g in KIND}
    sets[BEST] = ("best set", [BASELINE, "jump", "movement", "inspect"])
    sets[SPLIT_LABEL] = ("best set, split", SPLIT)
    for g in SPLIT:
        sets[f"{SPLIT_LABEL} minus {g}"] = (f"minus a {KIND[g]} group", [x for x in SPLIT if x != g])
    return sets


def standardise_column(values: np.ndarray, pairs: pd.DataFrame, reference: pd.DataFrame,
                       ref_values: np.ndarray, fold: np.ndarray) -> np.ndarray:
    """One extra group (sensitivity) standardised as tf.standardised does the others: mean / std over the
    reference pairs whose players are all outside the folds of the pair's two players."""
    ref_folds = np.c_[fold[reference["a"]], fold[reference["b"]]]
    pair_folds = np.sort(np.c_[fold[pairs["a"]], fold[pairs["b"]]], axis=1)
    out = np.full(len(pairs), np.nan)
    for fa, fb in {tuple(x) for x in pair_folds.tolist()}:
        rows = (pair_folds == [fa, fb]).all(axis=1)
        ref = ref_values[~np.isin(ref_folds, [fa, fb]).any(axis=1)]
        out[rows] = (values[rows] - np.nanmean(ref)) / np.nanstd(ref, ddof=1)
    return out


def drop(d_t: np.ndarray, on_t: dict, d_c: np.ndarray, on_c: dict) -> dict:
    """AUC on transfer minus AUC on cross-match pairs, interval from the same player draws."""
    pt, rt = tf.replicates(d_t, np.isfinite(d_t), **on_t)
    pc, rc = tf.replicates(d_c, np.isfinite(d_c), **on_c)
    diff = rt[:, 0] - rc[:, 0]
    lo, hi = np.nanpercentile(diff, [2.5, 97.5]) if np.isfinite(diff).any() else (np.nan, np.nan)
    return {"auc_transfer": pt[0], "auc_cross": pc[0], "drop": pt[0] - pc[0], "drop_lo": lo, "drop_hi": hi}


def move_sides(obs: pd.DataFrame) -> np.ndarray:
    """Per observation: 0 before a transfer player's move, 1 after, -1 for everyone else."""
    sides = {k.lower(): v for k, v in tf.TRANSFERS.items()}
    out = np.full(len(obs), -1)
    for i, (name, match) in enumerate(zip(obs["name"].str.lower(), obs["match"], strict=True)):
        for k, matches in enumerate(sides.get(name, ())):
            if match.startswith(tuple([matches] if isinstance(matches, str) else matches)):  # prefixes
                out[i] = k
    return out


def removal_rows(name: str, z: pd.DataFrame, on: dict) -> tuple[list[dict], float]:
    d = {label: tf.set_distance(z, members) for label, members in REMOVALS.items()}
    rows = []
    for label in REMOVALS:
        row = {"test": name, "features": label, **tf.measure(d[label], **on)}
        for other, prefix in ((TODAY, "vs_today_"), (FINAL, "vs_final_")):
            if label != other:
                row |= {k.replace("d_", prefix, 1): v for k, v in tf.paired(d[label], d[other], **on).items()}
        rows.append(row)
    return rows, next(r["auc"] for r in rows if r["features"] == FINAL)


def sensitivity_log_steps(obs: pd.DataFrame) -> np.ndarray:
    public = rb.public_names(dict(zip(obs["player"].astype(str), obs["name"], strict=True)))
    sens = pd.read_csv(SENSITIVITY)[["demo_id", "player", "step_yaw"]].rename(columns={"player": "public"})
    keys = pd.DataFrame({"demo_id": obs["demo"].to_numpy(),
                         "public": obs["player"].astype(str).map(public).to_numpy()})
    joined = keys.merge(sens, on=["demo_id", "public"], how="left", validate="one_to_one")
    return np.log(joined["step_yaw"].to_numpy(float))


def write(removals: list, change: list, drops: list, checks: list) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for file, rows in (("removals", removals), ("team_change", change), ("team_change_drop", drops),
                       ("check", checks)):
        pd.DataFrame(rows).round(4).to_csv(OUT / f"{file}.csv", index=False)
    cols = ["test", "features", "auc", "auc_lo", "auc_hi", "pos", "neg"]
    print(pd.DataFrame(removals)[cols].round(4).to_string(index=False))
    print(pd.DataFrame(checks).round(4).to_string(index=False))
    print(pd.DataFrame(drops).round(4).to_string(index=False))


def main(resamples: int) -> None:
    tf.use_full_dataset(EXP / "full_dataset")
    obs, features, tick = tf.load_observations()
    ids, player = np.unique(obs["player"], return_inverse=True)
    fold_of = np.random.default_rng([tf.SEED, 1]).permutation(len(ids)) % tf.FOLDS
    fold = fold_of[player]
    both = tf.Baseline(features, player)
    only = {g: tf.Baseline(features[[c for c in features.columns if c.startswith(f"{g}.")]], player)
            for g in ("habits", "buy")}
    rng = np.random.default_rng(tf.SEED)
    draws = rng.multinomial(len(ids), np.full(len(ids), 1 / len(ids)), resamples).astype(float)
    print(f"{len(obs)} observations, {len(ids)} players, {obs['demo'].nunique()} maps", flush=True)
    tests = {"all": tf.sample_pairs(obs, rng, cross_match=False),
             "cross-match": tf.sample_pairs(obs, rng, cross_match=True),
             "transfer": tf.transfer_pairs(obs)}
    log_step = sensitivity_log_steps(obs)
    raw, own, sens_raw = {}, {}, {}
    for name, pairs in tests.items():
        raw[name] = tf.group_distances(pairs, obs, tick, both, fold)
        # whole frames: tf.standardised reads their held_out() columns for the fold-disjoint references
        own[name] = {g: tf.group_distances(pairs, obs, tick, base, fold) for g, base in only.items()}
        a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
        sens_raw[name] = np.abs(log_step[a] - log_step[b])
        print(f"  distances: {name}, {len(pairs)} pairs", flush=True)
    removals, change, on_of, dist_of, checks = [], [], {}, {}, []
    sets = team_change_sets()
    for name, pairs in tests.items():
        ref = "all" if name == "transfer" else name
        z = tf.standardised(raw[name], pairs, tests[ref], raw[ref], fold)
        for g in ("habits", "buy"):
            z[g] = tf.standardised(own[name][g], pairs, tests[ref], own[ref][g], fold)[BASELINE].to_numpy()
        z[SENS] = standardise_column(sens_raw[name], pairs, tests[ref], sens_raw[ref], fold)
        single = raw[name].assign(habits=own[name]["habits"][BASELINE].to_numpy(),
                                  buy=own[name]["buy"][BASELINE].to_numpy(), **{SENS: sens_raw[name]})
        a, b, same = (pairs[c].to_numpy() for c in ("a", "b", "same"))
        on = {"same": same, "pa": player[a], "pb": player[b], "draws": draws}
        rows, final_auc = removal_rows(name, z, on)
        removals += rows
        published = pd.read_csv(PUBLISHED).set_index(["test", "features"])
        checks.append({"test": name, "auc_here": final_auc,
                       "auc_tick_features": published.loc[(name, BEST), "auc"]})
        if name == "all":
            continue
        dist = {label: single[members[0]].to_numpy() if len(members) == 1 else tf.set_distance(z, members)
                for label, (_, members) in sets.items()}
        for label, (kind, _) in sets.items():
            change.append({"test": name, "features": label, "kind": kind, **tf.measure(dist[label], **on)})
        on_of[name], dist_of[name] = on, dist
        if name == "cross-match":
            moved = np.isin(obs["player"].to_numpy(), obs.loc[tests["transfer"]["a"], "player"].unique())
            side = move_sides(obs)  # genuine pairs inside one team: drop those that span the move
            keep = (moved[a] | moved[b]) & ~(same & (side[a] != side[b]))
            on_same = {k: (v[keep] if k != "draws" else v) for k, v in on.items()}
            on_of["cross-match, same players"] = on_same
            dist_of["cross-match, same players"] = {k: v[keep] for k, v in dist.items()}
            for label, (kind, _) in sets.items():
                change.append({"test": "cross-match, same players", "features": label, "kind": kind,
                               **tf.measure(dist_of["cross-match, same players"][label], **on_same)})
    drops = []
    for against in ("cross-match", "cross-match, same players"):
        for label, (kind, _) in sets.items():
            drops.append({"against": against, "features": label, "kind": kind,
                          **drop(dist_of["transfer"][label], on_of["transfer"],
                                 dist_of[against][label], on_of[against])})
    write(removals, change, drops, checks)

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Removals and team-change drops on the full dataset.")
    cli.add_argument("--resamples", type=int, default=tf.RESAMPLES)
    main(cli.parse_args().resamples)
