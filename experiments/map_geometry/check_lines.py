"""Compare hand-labelled static sight lines on Dust II with the pinned mesh."""

import argparse
import csv
from math import isfinite
from pathlib import Path

from awpy_mesh import DIGEST, load
from los_prototype import mesh_blocked
from mesh_index import blocked, build

HEADER = "id,ax,ay,az,bx,by,bz,expected"


def read_lines(stream):
    rows = csv.reader(stream, strict=True)
    if next(rows, None) != HEADER.split(","):
        raise ValueError(f"expected {HEADER}")
    cases = {}
    seen = set()
    for row in rows:
        if len(row) != 8 or row[-1] not in ("visible", "blocked"):
            raise ValueError(f"invalid row {rows.line_num}")
        name = row[0].strip()
        if not name or name in cases:
            raise ValueError(f"missing or duplicate id on row {rows.line_num}")
        coords = tuple(map(float, row[1:7]))
        a, b = coords[:3], coords[3:]
        if not all(map(isfinite, coords)) or a == b:
            raise ValueError(f"invalid endpoints on row {rows.line_num}")
        pair = frozenset((a, b))
        if pair in seen:
            raise ValueError(f"duplicate segment on row {rows.line_num}")
        seen.add(pair)
        cases[name] = (a, b, row[-1])
    if {label for _, _, label in cases.values()} != {"visible", "blocked"}:
        raise ValueError("include both visible and blocked lines")
    return cases


def compare(cases, mesh):
    tree = build(mesh)
    if tree is None:
        raise ValueError("empty mesh")
    errors = {"false_visible": [], "false_blocked": [], "inconsistent": []}
    for name, (a, b, expected) in cases.items():
        hit = blocked(a, b, tree)
        if not (hit == blocked(b, a, tree) == mesh_blocked(a, b, mesh) == mesh_blocked(b, a, mesh)):
            errors["inconsistent"].append(name)
        elif hit and expected == "visible":
            errors["false_blocked"].append(name)
        elif not hit and expected == "blocked":
            errors["false_visible"].append(name)
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("labels", type=Path)
    args = parser.parse_args()
    if args.labels.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        parser.error("keep labels outside the repository")
    with args.labels.open(encoding="utf-8-sig", newline="") as stream:
        cases = read_lines(stream)
    errors = compare(cases, load(args.archive))
    print("Dust II archive SHA-256", DIGEST)
    print("total", len(cases))
    for key, ids in errors.items():
        print(key, len(ids), ids)
    return int(any(errors.values()))


if __name__ == "__main__":
    raise SystemExit(main())
