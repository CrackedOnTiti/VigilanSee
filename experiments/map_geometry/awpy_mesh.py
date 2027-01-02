"""Read one mesh from the pinned Awpy-data release outside the checkout."""

import hashlib
import struct
import sys
import zipfile
from io import BytesIO
from math import isfinite
from pathlib import Path
from urllib.request import urlopen

URL = "https://github.com/pnxenopoulos/awpy-data/releases/download/2000955/geometry.zip"
SIZE = 47_446_596
DIGEST = "d24bb0ec592bf188eaedbe8d6d370f034a0bf489b4648e3d4f597c5263659db1"


def triangles(data):
    if len(data) < 16:
        raise ValueError("missing mesh header")
    magic, version, n, count = struct.unpack_from("<4sIII", data)
    if magic != b"AWMH" or version != 1 or not n or not count:
        raise ValueError("unexpected mesh format")
    if len(data) != 16 + 12 * (n + count):
        raise ValueError("invalid mesh length")
    view = memoryview(data)
    end = 16 + 12 * n
    points = list(struct.iter_unpack("<fff", view[16:end]))
    if not all(isfinite(x) for p in points for x in p):
        raise ValueError("invalid coordinates")
    for i, j, k in struct.iter_unpack("<III", view[end:]):
        if max(i, j, k) >= n:
            raise ValueError("invalid vertex index")
        a, b, c = points[i], points[j], points[k]
        yield (
            a,
            tuple(x - y for x, y in zip(b, a, strict=True)),
            tuple(x - y for x, y in zip(c, a, strict=True)),
        )


def load(path, arena="de_dust2"):
    path = path.resolve()
    if path.is_relative_to(Path(__file__).resolve().parents[2]):
        raise ValueError("keep map data outside the repository")
    if path.exists():
        if path.stat().st_size != SIZE:
            raise ValueError("incomplete archive")
        data = path.read_bytes()
    else:
        with urlopen(URL, timeout=60) as response:
            data = response.read(SIZE + 1)
    if len(data) != SIZE or hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("unexpected archive")
    if not path.exists():
        with path.open("xb") as dest:
            dest.write(data)

    with zipfile.ZipFile(BytesIO(data)) as archive:
        return list(triangles(archive.read(f"{arena}.mesh")))


if __name__ == "__main__":
    print(len(load(Path(sys.argv[1]))), "triangles")
