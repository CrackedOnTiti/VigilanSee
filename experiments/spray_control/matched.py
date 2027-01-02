"""Compare AK pitch curves across six pairs of matches with same-step controls."""

import argparse
import csv
import hashlib
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import numpy as np
import pandas as pd

from experiments.mouse_sensitivity import extract, sensitivity
from experiments.spray_control import pilot

# Zero-based data rows of the pinned full-dataset manifest. Adjacent matches form a pair.
MANIFEST = "099ce3f6dc879d4d676ee17d397ec43255a02cb9e067f9188450a1a0dd4d443b"
MATCHES = (
    (4, 5),
    (196, 197),
    (302, 303, 304),
    (1527, 1528),
    (759, 760),
    (1111, 1112, 1113),
    (160, 161),
    (1467, 1468, 1469),
    (403, 404),
    (1172, 1173),
    (1422, 1423),
    (1534, 1535),
)


def selected(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != MANIFEST:
        raise ValueError("Expected the pinned manifest")
    with path.open() as f:
        rows = list(csv.DictReader(f))
    return [[rows[i] for i in match] for match in MATCHES]


def read_demo(path, row):
    import extract_ticks as et  # noqa: PLC0415

    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != row["sha256"]:
            raise ValueError("Unexpected demo")
    demo = et.DemoId.of(Path(row["match"]) / (row["map_game"] + ".dem"))
    tables = et.transform(*et.parse_demo(path), demo, row["match_date"][:10])
    ticks, events = tables["ticks"], tables["events"]
    mouse, header = extract.extract(path)
    if str(header["patch_version"]) != "14141" or len(ticks) != int(
        float(row["tick_rows"])
    ):
        raise ValueError("Unexpected build or tick count")
    ticks["steamid"] = ticks.steamid.astype(str)
    ticks = ticks.merge(
        mouse.drop_duplicates(), on=["tick", "steamid"], how="left", validate="1:1"
    )
    if not ticks.loc[ticks.alive & ticks.phase.eq("live"), "has_command"].all():
        raise ValueError("Missing live commands")
    return ticks, events[events.type.eq("shot")]


def collect_map(ticks, shots):
    """Keep player keys only in memory. Exclude a player on either axis changing step."""
    steps, excluded, curves = {}, set(), defaultdict(list)
    raw = 0
    for player, group in ticks.groupby("steamid", observed=True):
        t = group.sort_values("tick").reset_index(drop=True)
        events = shots[shots.steamid.eq(player)]
        fit = sensitivity.estimates(sensitivity.samples(t))
        q = round(fit["step_pitch"], 6)
        steps[player] = q
        runs = [ids for weapon, ids in pilot.sprays(t, events) if weapon == "AK-47"]
        raw += len(runs)
        axes = pilot.movements(t, events)
        try:
            changed = any(
                pilot.changed_step(d, quiet, t["round"].to_numpy())
                for d, quiet in axes.values()
            )
        except ValueError:
            changed = True
        if changed or not (q > 0 and round(fit["step_yaw"], 6) > 0):
            excluded.add(player)
            continue
        for ids in runs:
            pitch = axes["pitch"][0][ids[0] + 1 : ids[-1] + 1]
            if not np.isfinite(pitch).all():
                raise ValueError("Incomplete spray")
            curves[player].append(
                np.add.reduceat(np.rint(pitch / q), ids[:-1] - ids[0]).tolist()
            )
    return steps, excluded, curves, raw


def collect_match(maps):
    steps, excluded, curves = {}, set(), defaultdict(list)
    raw = 0
    for fits, bad, sprays, count in maps:
        if steps and steps.keys() != fits.keys():
            raise ValueError("Roster changed within a match")
        for player, step in fits.items():
            if steps.setdefault(player, step) != step:
                steps[player] = 0
        excluded.update(bad)
        for player, rows in sprays.items():
            curves[player].extend(rows)
        raw += count
    return steps, excluded, curves, raw


def distance(a, b):
    return sum(abs(x - y) for x, y in zip(a, b, strict=True))


def compare(left, right, minimum):
    a, b = left[0], right[0]
    bad = left[1] | right[1]
    profiles = [
        {
            x: [median(col) for col in zip(*rows, strict=True)]
            for x, rows in match[2].items()
            if len(rows) >= minimum and x not in bad
        }
        for match in (left, right)
    ]
    count = Counter()
    for x in (a.keys() & b.keys()) - bad:
        if not (a[x] > 0 and a[x] == b[x] and all(x in p for p in profiles)):
            continue
        # Replace one side at a time. Exclude the opposite roster even without usable sprays.
        controls = [
            [
                distance(profiles[j][y], profiles[1 - j][x])
                for y in own.keys() - other.keys()
                if own[y] == a[x] and y in profiles[j]
            ]
            for j, (own, other) in enumerate(((a, b), (b, a)))
        ]
        if all(controls):
            own = distance(profiles[0][x], profiles[1][x])
            control = median(controls[0] + controls[1])
            count["compared"] += 1
            count["closer"] += own < control
            count["ties"] += own == control
    return count


def summary(matches):
    counts = []
    for k in (2, 3, 4, 5):
        total = Counter()
        for a, b in zip(matches[::2], matches[1::2], strict=True):
            total.update(compare(a, b, k))
        counts.append(
            {
                "minimum": k,
                "raw": sum(m[3] for m in matches),
                "usable": sum(len(v) for m in matches for v in m[2].values()),
                "compared": total["compared"],
                "closer": total["closer"],
                "ties": total["ties"],
            }
        )
    return pd.DataFrame(counts)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("manifest", type=Path)
    cli.add_argument("root", type=Path)
    args = cli.parse_args()
    results = [
        collect_match(
            collect_map(*read_demo(args.root / r["file_path"], r)) for r in match
        )
        for match in selected(args.manifest)
    ]
    print(summary(results).to_csv(index=False), end="")
