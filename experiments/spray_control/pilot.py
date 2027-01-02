"""Eight-shot rifle pilot on the fourteen V1 development maps (#161)."""

import argparse
import hashlib
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from experiments.mouse_sensitivity.sensitivity import step

ESTIMATES = Path(__file__).resolve().parents[1] / "mouse_sensitivity/estimates.csv"
MAP_DIGEST = "92da8726952bbcd7565d467da9209113ea2d639cc73c5d5d5ee5a4be9c546f56"
RIFLES = {
    "weapon_ak47": "AK-47",
    "weapon_m4a1": "M4A4",
    "weapon_m4a1_silencer": "M4A1-S",
}
# First round of each new period (one-based). Chosen after inspecting quiet movement.
BREAKS = {"cache": [8], "inferno": [10, 11], "mirage": [10]}


def development_maps(names):
    maps = sorted(set(names))
    if (
        hashlib.sha256(("".join(m + "\n" for m in maps)).encode()).hexdigest()
        != MAP_DIGEST
    ):
        raise ValueError("Use the original 14 development maps")
    return maps


def sprays(t, shots):
    """Indices of the first eight shots of each uninterrupted run, for one player."""
    held = (
        t.alive
        & t.phase.eq("live")
        & t.has_command
        & t.btn_attack
        & t.weapon.isin(RIFLES.values())
    )
    valid = t[held].copy()
    new = valid.tick.diff().ne(1) | valid.weapon.ne(valid.weapon.shift())
    valid["press"] = (new | valid["round"].diff().ne(0)).cumsum()
    valid["row"] = valid.index
    hits = (
        shots.assign(weapon=shots.weapon.map(RIFLES))
        .merge(valid, on=["round", "tick", "weapon"], validate="m:1")
        .sort_values("tick")
    )
    repeat = (
        hits.press.diff().eq(0)
        & hits.tick.diff().between(1, 10)
        & hits.ammo.astype(float).diff().eq(-1)
    )
    for _, run in hits.groupby((~repeat.fillna(False)).cumsum()):
        if len(run) >= 8:
            yield run.weapon.iloc[0], run.row.iloc[:8].to_numpy(int)


def movements(t, shots):
    """All deltas and quiet deltas for each axis. Use zero-based round indices."""
    n = t.tick.to_numpy(np.int64)
    if (np.diff(n) <= 0).any():
        raise ValueError("Expected distinct ticks per player")
    rounds = t["round"].to_numpy()
    times = np.sort(shots.tick.to_numpy(np.int64))
    far = np.searchsorted(times, n - 64) == np.searchsorted(times, n + 64, side="right")
    ok = (
        t.alive
        & t.phase.eq("live")
        & t.weapon.notna()
        & ~t.weapon.isin(["AWP", "SSG 08", "AUG", "SG 553"])
    ).to_numpy(bool)
    quiet = (
        far
        & np.r_[False, ok[1:] & ok[:-1] & (np.diff(n) == 1) & (np.diff(rounds) == 0)]
    )
    result = {}
    for axis in ("pitch", "yaw"):
        a = t[axis].to_numpy(float)
        d = np.diff(a, prepend=np.nan)
        if axis == "yaw":
            d = (d + 180) % 360 - 180
        else:
            d[(abs(a) >= 88) | (abs(np.roll(a, 1)) >= 88)] = np.nan
        sample = quiet & (abs(d) <= 2) & (d != 0)
        result[axis] = d, sample
    return result


def changed_step(d, quiet, rounds):
    sample = d[quiet & (rounds % 2 == 0)]
    if len(sample) < 1000:
        raise ValueError("Insufficient quiet movement")
    early, late = step(sample[:500]), step(sample[-500:])
    if not (early > 0 and late > 0):
        raise ValueError("Missing angular step")
    return abs(late / early - 1) > 0.01


def period_steps(game, rounds, axes):
    breaks = BREAKS.get(game.split("-")[-1])
    if not breaks:
        raise ValueError("No reviewed periods for this map")
    periods = np.searchsorted(breaks, rounds + 1, side="right")
    if not np.array_equal(np.unique(periods), np.arange(len(breaks) + 1)):
        raise ValueError("Missing period")
    steps = []
    for p in range(len(breaks) + 1):
        sample = np.concatenate(
            [d[quiet & (periods == p)] for d, quiet in axes.values()]
        )
        q = round(step(sample[:500]), 5)
        if not q > 0:
            raise ValueError("Missing period step")
        steps.append(q)
    return periods, steps


def misses(d, q):
    counts = d / q
    return int((abs(counts - np.rint(counts)) > 0.15).sum())


def profile(t, shots, fit, game):
    t = t.sort_values("tick").reset_index(drop=True)
    rounds = t["round"].to_numpy()
    axes = movements(t, shots)
    changed = any(changed_step(d, quiet, rounds) for d, quiet in axes.values())
    if changed:
        periods, steps = period_steps(game, rounds, axes)
    for weapon, ids in sprays(t, shots):
        span = slice(ids[0] + 1, ids[-1] + 1)
        baseline = adjusted = swapped = count = 0
        for axis, (delta, _) in axes.items():
            d = delta[span]
            q = fit["step_" + axis]
            if not np.isfinite(d).all() or not q > 0:
                raise ValueError("Incomplete angle or step")
            count += np.count_nonzero(d)
            baseline += misses(d, q)
            if changed:
                p = periods[ids[0]]
                adjusted += misses(d, steps[p])
                swapped += misses(d, steps[-1 - p])
        pitch = axes["pitch"][0][span]
        curve = np.add.reduceat(np.rint(pitch / fit.step_pitch), ids[:-1] - ids[0])
        yield {
            "weapon": weapon,
            "changed": changed,
            "deltas": count,
            "fixed": baseline,
            "adjusted": adjusted if changed else baseline,
            "swapped": swapped,
            "step": fit.step_pitch,
            "curve": curve,
        }


def collect(root):
    estimates = pd.read_csv(
        ESTIMATES, usecols=["demo_id", "name", "step_pitch", "step_yaw"]
    )
    maps = development_maps(estimates.demo_id)
    estimates = estimates.set_index(["demo_id", "name"])
    if not estimates.index.is_unique:
        raise ValueError("Duplicate estimate")
    rows = []
    for name in maps:
        match, game = name.split("__")
        path = root / match / game
        ticks = pd.read_parquet(
            path / "ticks.parquet",
            columns=[
                "demo_id",
                "steamid",
                "tick",
                "round",
                "weapon",
                "phase",
                "alive",
                "btn_attack",
                "has_command",
                "ammo",
                "pitch",
                "yaw",
            ],
        )
        events = pd.read_parquet(
            path / "events.parquet",
            columns=["demo_id", "steamid", "tick", "round", "weapon", "type"],
        )
        if any(set(frame.demo_id) != {name} for frame in [ticks, events]):
            raise ValueError("Unexpected demo")
        roster = (
            pd.read_parquet(path / "demo.parquet", columns=["steamid", "name"])
            .set_index("steamid")
            .name
        )
        if (
            not roster.index.is_unique
            or not roster.is_unique
            or set(ticks.steamid) != set(roster.index)
            or set(roster) != set(estimates.loc[name].index)
        ):
            raise ValueError("Unexpected roster")
        events = events[events.type.eq("shot")]
        for player, t in ticks.groupby("steamid", observed=True):
            shots = events[events.steamid == player]
            for row in profile(t, shots, estimates.loc[name, roster[player]], game):
                rows.append(dict(row, player=player, match=match, game=game))
    return pd.DataFrame(rows)


def comparisons(rows):
    """Replace one side at a time, within that match and within 5% of its step."""
    profiles = {}
    groups = rows[(rows.weapon == "AK-47") & ~rows.changed].groupby(["player", "match"])
    for key, g in groups:
        if len(g) >= 3:
            profiles[key] = (np.median(np.stack(g.curve), axis=0), g.step.median())
    values = []
    for (player, m), (other, n) in combinations(profiles, 2):
        if player != other or m == n:
            continue
        left, right = profiles[player, m][0], profiles[player, n][0]
        same = np.mean(abs(left - right))
        controls = []
        for (who, match), (curve, q) in profiles.items():
            if who == player or match not in (m, n):
                continue
            target = profiles[player, match][1]
            if max(q, target) / min(q, target) <= 1.05:
                controls.append(np.mean(abs(curve - (right if match == m else left))))
        if controls:
            values.append(
                (
                    len(controls),
                    same,
                    np.median(controls),
                    int(same < np.median(controls)),
                )
            )
    return pd.DataFrame(
        sorted(values),
        columns=["controls", "same_steps", "median_control_steps", "closer"],
    )


def main(root, out):
    rows = collect(root)
    counts = rows.groupby("weapon").agg(
        sprays=("curve", "size"),
        changed_sprays=("changed", "sum"),
        nonzero_deltas=("deltas", "sum"),
        fixed_misses=("fixed", "sum"),
        period_misses=("adjusted", "sum"),
        swapped_misses_changed_only=("swapped", "sum"),
    )
    counts.loc["all"] = counts.sum()
    shifted = rows[rows.changed]
    changes = shifted.groupby("weapon")[["game", "player"]].apply(
        lambda x: len(x.drop_duplicates())
    )
    counts["changed_profiles"] = changes
    counts.loc["all", "changed_profiles"] = len(
        shifted[["game", "player"]].drop_duplicates()
    )
    out.mkdir(exist_ok=True, parents=True)
    counts.fillna(0).astype(int).to_csv(out / "counts.csv")
    comparisons(rows).round(6).to_csv(out / "comparisons.csv", index=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ticks", type=Path)
    cli.add_argument("--out", type=Path, default=Path(__file__).parent)
    args = cli.parse_args()
    main(args.ticks, args.out)
