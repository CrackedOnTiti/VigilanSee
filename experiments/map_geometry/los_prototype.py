"""Static line-of-sight comparison on a synthetic wall. Standard library only."""

from math import ceil, floor, inf, isclose
from platform import platform, python_version
from random import Random
from statistics import median
from time import perf_counter_ns

BOXES = [
    ((4.20, 0.15, 0.65), (4.45, 2.35, 3.35)),
    ((4.20, 3.65, 0.65), (4.45, 5.85, 3.35)),
]
EPSILON = 1e-10
ENDPOINT_DISTANCE = 1e-10


def subtract(a, b):
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def triangles(boxes):
    faces = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    for lo, hi in boxes:
        vertices = [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
        for a, b, c, d in faces:
            origin = vertices[a]
            diagonal = subtract(vertices[c], origin)
            yield origin, subtract(vertices[b], origin), diagonal
            yield origin, diagonal, subtract(vertices[d], origin)


def mesh_blocked(start, end, mesh):
    direction = subtract(end, start)
    for origin, edge_one, edge_two in mesh:
        perpendicular = cross(direction, edge_two)
        determinant = dot(edge_one, perpendicular)
        if abs(determinant) < EPSILON:
            continue
        offset = subtract(start, origin)
        u = dot(offset, perpendicular) / determinant
        if not -EPSILON <= u <= 1 + EPSILON:
            continue
        side = cross(offset, edge_one)
        v = dot(direction, side) / determinant
        if v < -EPSILON or u + v > 1 + EPSILON:
            continue
        time = dot(edge_two, side) / determinant
        if 0 <= time <= 1:
            return True
        # A nearly parallel ray magnifies rounding in the segment parameter.
        # Measure endpoint separation from the plane in world units instead.
        normal = cross(edge_one, edge_two)
        delta = offset if time < 0 else subtract(end, origin)
        norm_sq = dot(normal, normal)
        if not norm_sq or abs(dot(delta, normal)) > ENDPOINT_DISTANCE * max(map(abs, normal)):
            continue
        # The extended ray can hit a distant face while the segment misses it.
        a = dot(cross(delta, edge_two), normal) / norm_sq
        b = dot(cross(edge_one, delta), normal) / norm_sq
        if a >= -EPSILON and b >= -EPSILON and a + b <= 1 + EPSILON:
            return True
    return False


def occupancy(boxes, size):
    occupied = set()
    for lo, hi in boxes:
        # Closed boxes touch both cells when a face lies on a grid plane.
        spans = [range(ceil(a / size) - 1, floor(b / size) + 1) for a, b in zip(lo, hi, strict=True)]
        occupied.update((x, y, z) for x in spans[0] for y in spans[1] for z in spans[2])
    return occupied


def grid_blocked(start, end, occupied, size):
    direction = subtract(end, start)
    cell = [floor(value / size) for value in start]
    steps = [1 if movement > 0 else -1 for movement in direction]
    crossings = [
        ((index + (step > 0)) * size - origin) / movement if movement else inf
        for origin, index, step, movement in zip(start, cell, steps, direction, strict=True)
    ]
    intervals = [size / abs(movement) if movement else inf for movement in direction]
    while True:
        if tuple(cell) in occupied:
            return True
        crossing = min(crossings)
        if crossing > 1:
            return False
        # Traverse tied axes together when the ray crosses a grid edge or corner.
        for axis, at in enumerate(crossings):
            if isclose(at, crossing, rel_tol=0, abs_tol=EPSILON):
                cell[axis] += steps[axis]
                crossings[axis] += intervals[axis]


def box_blocked(start, end, boxes):
    """Independent slab check for the original solid boxes."""
    for lo, hi in boxes:
        near, far = 0.0, 1.0
        for origin, destination, minimum, maximum in zip(start, end, lo, hi, strict=True):
            delta = destination - origin
            if delta == 0:
                if not minimum <= origin <= maximum:
                    break
                continue
            first, second = sorted(((minimum - origin) / delta, (maximum - origin) / delta))
            near, far = max(near, first), min(far, second)
            if near > far:
                break
        else:
            return True
    return False


def test_cases():
    mesh = tuple(triangles(BOXES))
    open_pairs = [
        ((0.75, 3.00, 1.50), (7.25, 3.00, 1.50)),  # opening center
        ((0.75, 2.36, 1.50), (7.25, 2.36, 1.50)),  # just inside opening
        ((0.75, 1.00, 0.64), (7.25, 1.00, 0.64)),  # just below wall
        ((0.75, 1.00, 3.36), (7.25, 1.00, 3.36)),  # just above wall
        ((0.75, 1.00, 1.50), (4.19, 1.00, 1.50)),  # ends before the wall
        ((4.46, 1.00, 1.50), (7.25, 1.00, 1.50)),  # starts beyond the wall
    ]
    blocked_pairs = [
        ((0.75, 1.00, 1.50), (7.25, 1.00, 1.50)),  # left wall
        ((0.75, 2.34, 1.50), (7.25, 2.34, 1.50)),  # just outside opening
        ((0.75, 3.00, 1.50), (7.25, 5.10, 1.75)),  # oblique into right wall
    ]
    for expected, pairs in ((False, open_pairs), (True, blocked_pairs)):
        for start, end in pairs:
            assert box_blocked(start, end, BOXES) == expected
            assert mesh_blocked(start, end, mesh) == expected
            assert mesh_blocked(end, start, mesh) == expected
    for size in (0.125, 0.25, 0.5, 1.0):
        cells = occupancy(BOXES, size)
        assert grid_blocked(*open_pairs[0], cells, size) == (size == 1.0)
        assert grid_blocked(*open_pairs[1], cells, size)  # known conservative error
        for start, end in blocked_pairs:
            assert grid_blocked(start, end, cells, size)
            assert grid_blocked(end, start, cells, size)


def test_mesh_endpoint_contact():
    mesh = tuple(triangles(BOXES))
    start = (0.5, 1.0, 1.0)
    for x, expected in ((4.2 - 1e-9, False), (4.2, True), (4.2 + 1e-9, True)):
        end = (x, 1.0, 1.0)
        assert box_blocked(start, end, BOXES) == expected
        assert mesh_blocked(start, end, mesh) == expected
        assert mesh_blocked(end, start, mesh) == expected


def test_grid_aligned_faces():
    # A ray grazing a solid face must not pass through an empty neighbour.
    for offset in (-1, 0):
        boxes = [((offset, offset, offset), (offset + 1, offset + 1, offset + 1))]
        mesh = tuple(triangles(boxes))
        for size in (0.25, 0.5, 1.0):
            cells = occupancy(boxes, size)
            for face in (offset, offset + 1):
                a = (offset - 1, face, offset + 0.5)
                b = (offset + 2, face, offset + 0.5)
                for start, end in ((a, b), (b, a)):
                    assert box_blocked(start, end, boxes)
                    assert mesh_blocked(start, end, mesh)
                    assert grid_blocked(start, end, cells, size)


def benchmark():
    test_cases()
    test_mesh_endpoint_contact()
    test_grid_aligned_faces()
    rng = Random(144)
    rays = [
        (
            (rng.uniform(0.1, 3.0), rng.uniform(-0.2, 6.2), rng.uniform(0.1, 4.0)),
            (rng.uniform(5.1, 8.0), rng.uniform(-0.2, 6.2), rng.uniform(0.1, 4.0)),
        )
        for _ in range(10_000)
    ]
    expected = [box_blocked(*ray, BOXES) for ray in rays]
    print(f"{platform()} · Python {python_version()}")
    print(f"9 hand checks plus reversed mesh rays passed. {len(rays)} seeded oblique segments.")
    print(f"Independent box reference: {sum(expected)} blocked, {len(rays) - sum(expected)} clear.")
    print("Backend                 Build µs   Units  False clear/block   Median µs/check [min, max]")
    backends = [("Triangle scan", lambda: tuple(triangles(BOXES)), mesh_blocked, ())]
    backends += [
        (f"Grid {size:g}", lambda s=size: occupancy(BOXES, s), grid_blocked, (size,))
        for size in (0.125, 0.25, 0.5, 1.0)
    ]
    for name, build, query, options in backends:
        before = perf_counter_ns()
        geometry = build()
        build_us = (perf_counter_ns() - before) / 1000
        got = [query(*ray, geometry, *options) for ray in rays]
        false_clear = sum(reference and not actual for reference, actual in zip(expected, got, strict=True))
        false_blocked = sum(actual and not reference for reference, actual in zip(expected, got, strict=True))
        assert false_clear == 0
        if not options:
            assert false_blocked == 0
        timings = []
        for _ in range(5):
            before = perf_counter_ns()
            hits = sum(query(*ray, geometry, *options) for ray in rays)
            timings.append((perf_counter_ns() - before) / len(rays) / 1000)
            assert hits == sum(got)
        print(
            f"{name:21s} {build_us:9.1f} {len(geometry):7d} "
            f"{false_clear:8d} / {false_blocked:<8d}  {median(timings):8.2f} "
            f"[{min(timings):.2f}, {max(timings):.2f}]"
        )


if __name__ == "__main__":
    benchmark()
