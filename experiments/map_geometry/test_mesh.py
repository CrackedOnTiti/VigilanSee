"""Small in-memory meshes only."""

import struct
from io import StringIO
from pathlib import Path

import pytest

from awpy_mesh import load, triangles
from bench_lines import read_pairs, run


def sample(index=2, x=1.0):
    return struct.pack("<4sIII9fIII", b"AWMH", 1, 3, 1, 0, 0, 0, x, 0, 0, 0, 1, 0, 0, 1, index)


def test_read_and_query(capsys):
    mesh = list(triangles(sample()))
    assert mesh == [((0, 0, 0), (1, 0, 0), (0, 1, 0))]
    run(mesh, read_pairs(StringIO("ax,ay,az,bx,by,bz\n0,0,-1,0,0,1\n3,4,-1,3,4,1\n")))
    assert capsys.readouterr().out.splitlines()[1].split(",")[2:7] == ["2", "1", "2", "2", "1"]


@pytest.mark.parametrize("data", [b"", sample()[:-1], sample(index=3), sample(x=float("nan"))])
def test_bad_mesh(data):
    with pytest.raises(ValueError):
        list(triangles(data))


def test_refuse_project_path():
    with pytest.raises(ValueError, match="outside"):
        load(Path(__file__))
