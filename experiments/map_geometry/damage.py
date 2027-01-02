"""Compare static contact at AK damage and one tick earlier on a fixed public sample."""

import argparse
import csv
import hashlib
import sys
from collections import Counter
from math import hypot, isfinite
from pathlib import Path

from awpy_mesh import load
from mesh_index import blocked, build

MANIFEST = "099ce3f6dc879d4d676ee17d397ec43255a02cb9e067f9188450a1a0dd4d443b"
# Zero-based row numbers below the header. All are single-file recordings.
ROWS = (
    4,
    5,
    196,
    197,
    302,
    303,
    304,
    1527,
    1528,
    759,
    760,
    1111,
    1112,
    1113,
    160,
    161,
    1467,
    1468,
    1469,
    403,
    404,
    1172,
    1173,
    1422,
    1423,
    1534,
    1535,
)
FIELDS = (
    "demos",
    "damage",
    "matched",
    "lethal",
    "lethal_now",
    "lethal_previous",
    "lethal_previous_blocked",
    "paired",
    "changed",
)


def obstruction(a, b, tree):
    """Sample a centre line and two widths on either side. None means no usable pair."""
    if a.side == b.side or not all(isfinite(x) for p in (a, b) for x in (p.x, p.y, p.z)):
        return None
    dx, dy = b.x - a.x, b.y - a.y
    norm = hypot(dx, dy)
    if not norm:
        return None
    start = (a.x, a.y, a.z + (46 if a.ducking else 64))
    height = 46 if b.ducking else 64
    for offset in (0, 4, -4, 8, -8):
        x, y = b.x - dy / norm * offset, b.y + dx / norm * offset
        for fraction in (1, 0.75, 0.5, 0.25) if not offset else (0.75, 0.5):
            if not blocked(start, (x, y, b.z + height * fraction), tree):
                return False
    return True


def at(frames, event, tick, tree):
    pair = [frames.get((tick, key)) for key in (event.steamid, event.target_steamid)]
    if all(p and p.round == event.round and p.phase == "live" and p.alive for p in pair):
        return obstruction(*pair, tree)
    return None


def measure(events, ticks, tree):
    shots = {(r.tick, r.steamid) for r in events if r.type == "shot" and r.weapon == "weapon_ak47"}
    kills = {(r.tick, r.steamid, r.target_steamid) for r in events if r.type == "kill"}
    damage = [r for r in events if r.type == "hurt" and r.weapon == "ak47" and r.damage > 0]
    wanted = {t for r in damage for t in (r.tick, r.tick - 1)}
    frames = {}
    for p in ticks:
        if p.tick in wanted:
            key = p.tick, p.steamid
            if key in frames:
                raise ValueError("duplicate player tick")
            frames[key] = p
    counts = Counter(demos=1, damage=len(damage))
    for r in damage:
        if (r.tick, r.steamid) not in shots:
            continue
        counts["matched"] += 1
        now = at(frames, r, r.tick, tree)
        previous = at(frames, r, r.tick - 1, tree)
        if (r.tick, r.steamid, r.target_steamid) in kills:
            counts["lethal"] += 1
            counts["lethal_now"] += now is not None
            counts["lethal_previous"] += previous is not None
            counts["lethal_previous_blocked"] += previous is True
        if now is not None and previous is not None:
            counts["paired"] += 1
            counts["changed"] += now != previous
    return counts


def replay(path, row, tree):
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
        if path.stat().st_size != int(row["size"]) or digest != row["sha256"]:
            raise ValueError("unexpected demo")
    import extract_ticks as et  # noqa: PLC0415 - only needed for a verified input

    ident = et.DemoId.of(Path(row["match"]) / (row["map_game"] + ".dem"))
    tables = et.transform(*et.parse_demo(path), ident, row["match_date"][:10])
    ticks = tables["ticks"]
    if len(ticks) != float(row["tick_rows"]) or len(tables["demo"]) != 10:
        raise ValueError("unexpected extraction size")
    columns = ["tick", "steamid", "round", "phase", "alive", "side", "ducking", "x", "y", "z"]
    return measure(list(tables["events"].itertuples()), ticks[columns].itertuples(), tree)


def run(manifest, demos, archive):
    if hashlib.sha256(manifest.read_bytes()).hexdigest() != MANIFEST:
        raise ValueError("unexpected manifest")
    with manifest.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    sample = [rows[i] for i in ROWS]
    for row in sample:
        if row["status"] != "ok" or row["patch"] != "14141" or "singapore" in str(row).lower():
            raise ValueError("unexpected sample")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["arena", *FIELDS])
    total = Counter()
    for arena in sorted({r["map"] for r in sample}):
        tree = build(load(archive, arena))
        counts = Counter()
        for i, row in zip(ROWS, sample, strict=True):
            if row["map"] == arena:
                counts.update(replay(demos / f"{i}.dem", row, tree))
        writer.writerow([arena, *(counts[k] for k in FIELDS)])
        total.update(counts)
        del tree
    writer.writerow(["total", *(total[k] for k in FIELDS)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("manifest", "demos", "archive"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    run(args.manifest, args.demos, args.archive)
