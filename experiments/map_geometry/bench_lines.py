"""Benchmark private Dust II segments. Only write aggregate counts and timings."""

import csv
import sys
from math import isfinite
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter

from awpy_mesh import load
from los_prototype import mesh_blocked
from mesh_index import blocked, build


def read_pairs(stream):
    reader = csv.reader(stream, strict=True)
    if next(reader, None) != ["ax", "ay", "az", "bx", "by", "bz"]:
        raise ValueError("expected ax,ay,az,bx,by,bz")
    pairs = []
    for row in reader:
        coords = tuple(map(float, row))
        if len(coords) != 6 or not all(map(isfinite, coords)) or coords[:3] == coords[3:]:
            raise ValueError(f"invalid endpoints on row {reader.line_num}")
        pairs.append((coords[:3], coords[3:]))
    if not pairs:
        raise ValueError("empty sample")
    return pairs


def run(mesh, pairs):
    start = perf_counter()
    tree = build(mesh)
    seconds = perf_counter() - start
    hits = [blocked(a, b, tree) for a, b in pairs]
    if hits != [blocked(b, a, tree) for a, b in pairs]:
        raise ValueError("forward and reverse disagree")
    rng = Random(160)
    checked = 0
    for verdict in (True, False):
        group = [pair for pair, hit in zip(pairs, hits, strict=True) if hit == verdict]
        for a, b in rng.sample(group, min(10, len(group))):
            if mesh_blocked(a, b, mesh) != verdict:
                raise ValueError("scan and index disagree")
            checked += 1

    times = []
    for _ in range(7):
        start = perf_counter()
        again = [blocked(a, b, tree) for a, b in pairs]
        times.append((perf_counter() - start) * 1e6 / len(pairs))
        if hits != again:
            raise ValueError("unstable results")

    changed = sum(
        any(
            blocked((*a[:2], a[2] + da), (*b[:2], b[2] + db), tree) != hit for da in (-2, 2) for db in (-2, 2)
        )
        for (a, b), hit in zip(pairs, hits, strict=True)
    )
    print("faces,build_s,segments,blocked,reverse_agree,scan_agree,height_sensitive,median_us")
    print(
        f"{len(mesh)},{seconds:.3f},{len(hits)},{sum(hits)},{len(hits)},{checked},{changed},{median(times):.2f}"
    )


if __name__ == "__main__":
    run(load(Path(sys.argv[1])), read_pairs(sys.stdin))
