"""Compare a triangle scan with a bounding volume hierarchy on the same mesh."""

from operator import itemgetter
from random import Random
from statistics import median
from time import perf_counter

from los_prototype import EPSILON, box_blocked, mesh_blocked, triangles


def build(mesh):
    """Index triangles without knowing the objects they came from."""
    # Keep one flat record per triangle while building the tree. Low and high
    # coordinates alternate, followed by the triangle used by the leaf.
    items = []
    for triangle in mesh:
        origin, u, v = triangle
        bounds = []
        for x, a, b in zip(origin, u, v, strict=True):
            pad = EPSILON * (1 + abs(a) + abs(b))
            bounds.append(x + min(0, a, b) - pad)
            bounds.append(x + max(0, a, b) + pad)
        items.append((*bounds, triangle))
    return split(items) if items else None


def split(items):
    low = tuple(min(map(itemgetter(k), items)) for k in (0, 2, 4))
    high = tuple(max(map(itemgetter(k), items)) for k in (1, 3, 5))
    if len(items) <= 12:
        return (low, high), tuple(item[-1] for item in items), ()
    axis = 2 * max(range(3), key=lambda k: high[k] - low[k])
    items.sort(key=lambda item: item[axis] + item[axis + 1])
    mid = len(items) // 2
    return (low, high), (), (split(items[:mid]), split(items[mid:]))


def overlaps(bounds, slabs):
    near, far = 0.0, 1.0
    for axis, x, scale, entry, exit_side in slabs:
        if scale is None:
            if not bounds[0][axis] <= x <= bounds[1][axis]:
                return False
            continue
        a = (bounds[entry][axis] - x) * scale
        if a > far:
            return False
        b = (bounds[exit_side][axis] - x) * scale
        if b < near:
            return False
        if a > near:  # noqa: PLR1730 - avoid a function call per overlapping slab
            near = a
        if b < far:  # noqa: PLR1730
            far = b
    return True


def blocked(start, end, tree):
    if tree is None:
        return False
    # The ray enters every box through the same side on a given axis.
    slabs = [
        (i, a, 1 / (b - a) if a != b else None, int(a > b), int(a <= b))
        for i, (a, b) in enumerate(zip(start, end, strict=True))
    ]
    pending = [tree]
    while pending:
        bounds, faces, children = pending.pop()
        if not overlaps(bounds, slabs):
            continue
        if faces and mesh_blocked(start, end, faces):
            return True
        pending.extend(children)
    return False


def rotate(p):
    x, y, z = p
    return (0.8 * x - 0.6 * y, 0.6 * x + 0.8 * y, z)


def fixture(n):
    """Rotate the mesh and rays together. Keep the original boxes as a reference."""
    boxes = [((4 * i + 1, 4 * j + 1, 0), (4 * i + 1.4, 4 * j + 3, 3)) for i in range(n) for j in range(n)]
    mesh = [tuple(map(rotate, t)) for t in triangles(boxes)]
    Random(144).shuffle(mesh)
    rng = Random(144)
    rays = []
    for i in range(300):
        p = (rng.uniform(0, 4 * n), rng.uniform(0.1, 4))
        q = (rng.uniform(0, 4 * n), rng.uniform(0.1, 4))
        a, b = (-1, *p), (4 * n + 1, *q)
        if i % 2:
            a, b = (a[1], a[0], a[2]), (b[1], b[0], b[2])
        rays.append((rotate(a), rotate(b), box_blocked(a, b, boxes)))
    return mesh, rays


def test_segment():
    a, b = (-1, 0, 0), (1, 0, 0)
    assert not blocked(a, b, build([]))
    face = ((0, 0, 0), (0, 1, 0), (0, 0, 1))
    tree = build([face] * 17)
    for end, expected in [((-0.001, 0, 0), False), ((0, 0, 0), True), (b, True)]:
        assert blocked(a, end, tree) == blocked(end, a, tree) == expected


def test_rotated_mesh():
    mesh, rays = fixture(4)
    for order in (mesh, mesh[::-1]):
        tree = build(order)
        for a, b, expected in rays:
            assert mesh_blocked(a, b, order) == expected
            assert blocked(a, b, tree) == blocked(b, a, tree) == expected


def benchmark():
    print("faces blocked clear build_ms scan_us indexed_us")
    for n in (1, 4, 8, 16):
        mesh, rays = fixture(n)
        before = perf_counter()
        tree = build(mesh)
        build_ms = 1000 * (perf_counter() - before)
        expected = [hit for _, _, hit in rays]
        assert [blocked(b, a, tree) for a, b, _ in rays] == expected
        times = [[], []]
        for repeat in range(4):
            for i in (repeat % 2, 1 - repeat % 2):
                check, data = (blocked, tree) if i else (mesh_blocked, mesh)
                before = perf_counter()
                actual = [check(a, b, data) for a, b, _ in rays]
                times[i].append((perf_counter() - before) * 1e6 / len(rays))
                assert actual == expected
        print(
            len(mesh),
            sum(expected),
            len(rays) - sum(expected),
            round(build_ms, 2),
            *(round(median(values), 2) for values in times),
        )


if __name__ == "__main__":
    benchmark()
