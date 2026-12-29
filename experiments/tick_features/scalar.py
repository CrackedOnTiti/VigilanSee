# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Simpler jump and inspect features against the current ones, on the protocol of run.py.

The current jump vector mixes a scroll-burst histogram with a raw count of spacebar presses, and the
current inspect distance (Jensen-Shannon on sparse histograms) mostly tracks how often a player inspects.

Fixed before any result was seen:
  jump (scalar)     one value per player-map: scroll share = scroll jumps / (scroll jumps + spacebar jumps).
                    Scroll jumps: ticks with btn_scroll_jump while alive (the `scroll_jump` event of
                    ml/ticks/SCHEMA.md); spacebar jumps: rising edges of btn_jump while alive (the `jump`
                    event). Both as the current jump vector reads them, any phase. NaN if both are 0.
                    Pair distance: absolute difference. Nothing is fitted.
  inspect (scalar)  two values per player-map, live phase only (from freeze end to round end): the share
                    of rounds with at least one inspect (rounds where the player is alive at some live
                    tick; an inspect is a rising edge of btn_inspect while alive) and the median delay in
                    seconds from freeze end to the round's first inspect (over rounds with one; NaN if
                    none). Pair distance: sum of the absolute differences of the two values, each divided
                    by its standard deviation over the training player-maps (z-scores: the mean cancels),
                    fitted with the fold rule of habits,buy: on players outside the pair's folds, and for a
                    reference pair of the standardisation, outside the evaluated pair's folds as well (its
                    own held-out columns, as run.held_out does for habits,buy). NaN if a value is missing.
  sets              each group alone (current and scalar jump, current and scalar inspect), habits,buy +
                    jump (current and scalar), and the best set (habits,buy + jump + movement + inspect)
                    with both jump and inspect replaced by their scalar versions. A single group is scored
                    on its raw distance, a set on the mean of its standardised groups, as in run.py.
  comparisons       paired differences, scalar minus current, on the same pairs and bootstrap draws.
Same 14 maps (5 dev matches), pairs, seed-0 folds and 1,000 player draws as run.py. Rows for the current
versions equal results.csv. Numbers use the current extraction (FIRE and inspect one tick late on the
patch 14141 and 14160 maps) and will be rerun once that fix lands.

Usage (repo root, after run.py has built its cache): uv run experiments/tick_features/scalar.py
Writes experiments/tick_features/results_scalar.csv.
"""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("tick_features_robustness", HERE / "robustness.py")
rb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rb)
tf = rb.tf
import features as f  # noqa: E402  (ml/ticks, put on sys.path by run.py)

JUMP_S, INSPECT_S = "jump (scalar)", "inspect (scalar)"
INSPECT_VALUES = ["inspect_round_share", "inspect_delay_s"]
BEST = rb.BEST
BEST_S = "habits,buy + jump (scalar) + movement + inspect (scalar)"
SETS = {
    "jump": ["jump"], JUMP_S: [JUMP_S],
    "inspect": ["inspect"], INSPECT_S: [INSPECT_S],
    "habits,buy + jump": [tf.BASELINE, "jump"], "habits,buy + jump (scalar)": [tf.BASELINE, JUMP_S],
    BEST: tf.FEATURE_SETS[BEST], BEST_S: [tf.BASELINE, JUMP_S, "movement", INSPECT_S],
}
PAIRED = [(JUMP_S, "jump"), (INSPECT_S, "inspect"), ("habits,buy + jump (scalar)", "habits,buy + jump"),
          (BEST_S, BEST)]
TESTS = ("cross-match", "all", "transfer")  # output order: cross-match first
COLUMNS = ["tick", "round", "phase", "alive", "btn_jump", "btn_scroll_jump", "btn_inspect"]


def player_scalars(rows: pd.DataFrame, freeze_end: pd.Series) -> dict[str, float]:
    """Scroll share, share of rounds with an inspect and median first-inspect delay of one player's rows
    (sorted by tick) on one map; freeze_end: first live tick per round."""
    alive = rows["alive"].to_numpy(bool)
    live = rows["phase"].astype(str).to_numpy() == "live"
    scroll = int((rows["btn_scroll_jump"].to_numpy(bool) & alive).sum())
    space = int(f.rising(rows["btn_jump"].to_numpy(bool) & alive).sum())
    edges = f.rising(rows["btn_inspect"].to_numpy(bool) & alive) & live
    rounds = np.unique(rows["round"].to_numpy()[alive & live])
    tick, rnd = rows["tick"].to_numpy()[edges], rows["round"].to_numpy()[edges]
    first = pd.Series(tick).groupby(rnd).min()
    delays = (first - freeze_end.reindex(first.index).to_numpy()) / f.TICKRATE
    return {"scroll_share": scroll / (scroll + space) if scroll + space else np.nan,
            "inspect_round_share": len(first) / len(rounds) if len(rounds) else np.nan,
            "inspect_delay_s": float(np.median(delays)) if len(delays) else np.nan}


def scalar_features(obs: pd.DataFrame, ticks: Path | None = None) -> pd.DataFrame:
    """The three scalars of every observation (row order of obs)."""
    ticks = tf.TICKS if ticks is None else ticks
    out = pd.DataFrame(np.nan, index=obs.index, columns=["scroll_share", *INSPECT_VALUES])
    for demo, rows in obs.groupby("demo", sort=False):
        folder = ticks.joinpath(*demo.split("__", 1))
        t = pd.read_parquet(folder / "ticks.parquet", columns=["steamid", *COLUMNS])
        t["steamid"] = t["steamid"].astype(str)
        freeze_end = f.round_bounds(t)["freeze_end"]
        by_player = {sid: g.sort_values("tick", kind="stable")
                     for sid, g in t.groupby("steamid", observed=True)}
        for i, sid in rows["player"].items():
            out.loc[i] = pd.Series(player_scalars(by_player[sid], freeze_end))
    return out


class ScalarDistance:
    """Sum of absolute differences of z-scored values, the std fitted on the training observations; the
    interface run.group_distances expects of its habits,buy distance."""

    def __init__(self, values: pd.DataFrame):
        self.values = values.to_numpy(float)

    def distances(self, a: np.ndarray, b: np.ndarray, train: np.ndarray) -> np.ndarray:
        std = np.nanstd(self.values[train], axis=0, ddof=1)
        return (np.abs(self.values[a] - self.values[b]) / std).sum(axis=1)


def held_out_inspect(folds) -> str:
    return f"{INSPECT_S} | {tf.held_out(folds)}"


def scalar_distances(pairs: pd.DataFrame, obs: pd.DataFrame, values: pd.DataFrame, fold: np.ndarray,
                     tick: list[dict]) -> pd.DataFrame:
    """jump (scalar) and inspect (scalar) distances of every pair, with inspect's held-out columns."""
    inspect = tf.group_distances(pairs, obs, tick, ScalarDistance(values[INSPECT_VALUES]), fold)
    extra = [c for c in inspect.columns if c.startswith(f"{tf.BASELINE} without folds")]
    out = inspect[[tf.BASELINE, *extra]].rename(columns={tf.BASELINE: INSPECT_S, **{c: held_out_inspect(
        tuple(int(x) for x in c.rsplit(" ", 1)[1].split(","))) for c in extra}})
    share = values["scroll_share"].to_numpy()
    out.insert(0, JUMP_S, np.abs(share[pairs["a"].to_numpy()] - share[pairs["b"].to_numpy()]))
    return out


def standardised(dist: pd.DataFrame, pairs: pd.DataFrame, reference: pd.DataFrame, ref_dist: pd.DataFrame,
                 fold: np.ndarray, *, groups: list[str], fitted: dict) -> pd.DataFrame:
    """run.standardised for any groups: fitted maps each fold-fitted group to the function naming its
    held-out column for a set of folds (run.held_out for habits,buy)."""
    ref_folds = np.c_[fold[reference["a"]], fold[reference["b"]]]
    out = pd.DataFrame(np.nan, index=dist.index, columns=groups)
    pair_folds = np.c_[fold[pairs["a"]], fold[pairs["b"]]]
    for fa, fb in {tuple(sorted(x)) for x in pair_folds.tolist()}:
        rows = (np.sort(pair_folds, axis=1) == [fa, fb]).all(axis=1)
        train = ~np.isin(ref_folds, [fa, fb]).any(axis=1)
        ref = ref_dist.loc[train, groups].copy()
        for group, column_of in fitted.items():
            names = [column_of((fa, fb, c, d)) for c, d in ref_folds[train].tolist()]
            columns = pd.Series(names, index=ref.index)
            for column, index in columns.groupby(columns).groups.items():
                ref.loc[index, group] = ref_dist.loc[index, column]
        mean, std = ref.mean(), ref.std()
        out.loc[rows] = ((dist.loc[rows, groups] - mean) / std).to_numpy()
    return out


def main(out: Path = HERE) -> None:
    run = rb.setup()
    obs, player, tests = run["obs"], run["player"], run["tests"]
    fold = rb.folds(run["n_players"], player, tf.SEED)
    values = scalar_features(obs)
    print(f"{len(obs)} observations; scalars missing: {values.isna().sum().to_dict()}")
    base = tf.Baseline(run["features"], player)
    raw = {}
    for name, pairs in tests.items():
        current = tf.group_distances(pairs, obs, run["tick"], base, fold)
        raw[name] = pd.concat([current, scalar_distances(pairs, obs, values, fold, run["tick"])], axis=1)
    groups = [tf.BASELINE, *tf.TICK_GROUPS, JUMP_S, INSPECT_S]
    fitted = {tf.BASELINE: tf.held_out, INSPECT_S: held_out_inspect}
    rows = []
    for name in TESTS:
        pairs = tests[name]
        ref = "all" if name == "transfer" else name
        z = standardised(raw[name], pairs, tests[ref], raw[ref], fold, groups=groups, fitted=fitted)
        a, b, same = (pairs[c].to_numpy() for c in ("a", "b", "same"))
        on = {"same": same, "pa": player[a], "pb": player[b], "draws": run["draws"]}
        distances = {label: tf.set_distance(z, members) if len(members) > 1
                     else raw[name][members[0]].to_numpy() for label, members in SETS.items()}
        current_of = {new: old for new, old in PAIRED}
        for label in SETS:
            row = {"test": name, "features": label, **tf.measure(distances[label], **on)}
            if label in current_of:
                row |= {k.replace("d_", "vs_current_", 1): v
                        for k, v in tf.paired(distances[label], distances[current_of[label]], **on).items()}
            rows.append(row)
    table = pd.DataFrame(rows)
    table.round(4).to_csv(out / "results_scalar.csv", index=False)
    shown = ["test", "features", "auc", "auc_lo", "auc_hi", "detect", "vs_current_auc", "vs_current_auc_lo",
             "vs_current_auc_hi"]
    print(table[shown].round(3).to_string(index=False))


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(description="Scalar jump and inspect features, 14 dev maps.")
    cli.add_argument("--v1", action="store_true", help="V1 rerun, see experiments/V1_RERUN.md")
    cli.add_argument("--full-dataset", action="store_true",
                     help="the full dataset, see experiments/full_dataset/SUMMARY.md")
    args = cli.parse_args()
    if args.v1 and args.full_dataset:
        cli.error("--v1 and --full-dataset are two data sets: choose one")
    main(tf.use_v1(HERE) if args.v1 else tf.use_full_dataset(HERE) if args.full_dataset else HERE)
