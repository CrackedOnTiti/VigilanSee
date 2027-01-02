"""Synthetic geometry only. The first case comes from random seed 44."""

from los_prototype import mesh_blocked, subtract
from mesh_index import blocked, build


def check_both_ways(mesh, start, end, expected):
    tree = build(mesh)
    for a, b in [(start, end), (end, start)]:
        assert mesh_blocked(a, b, mesh) == expected
        assert blocked(a, b, tree) == expected


def test_endpoint_inside_face():
    a = (-2943.03125, 1271.666015625, -2418.431640625)
    b = (267.5322265625, 739.1943359375, 1453.1611328125)
    c = (1869.1279296875, -1155.5322265625, 1838.2041015625)
    start = (-1213.529296875, 2661.0341796875, 1242.404296875)
    end = tuple((2 * x + y + z) / 4 for x, y, z in zip(a, b, c, strict=True))
    check_both_ways([(a, subtract(b, a), subtract(c, a))], start, end, True)


def test_nearly_parallel_segment_ends_outside_face():
    mesh = [((0, 0, 0), (10, 0, 0), (0, 10, 0))]
    check_both_ways(mesh, (-2, 1, 4e-11), (-1, 1, 3e-11), False)
