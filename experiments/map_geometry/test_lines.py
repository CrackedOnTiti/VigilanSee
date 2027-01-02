"""Synthetic cases only."""

from io import StringIO

import pytest

import check_lines as lines

WALL = [((0, 0, 0), (1, 0, 0), (0, 1, 0))]
DATA = "wall,0.2,0.2,-1,0.2,0.2,1,blocked\nopen,1,1,-1,1,1,1,visible\n"


def read(rows):
    return lines.read_lines(StringIO(lines.HEADER + "\n" + rows))


def test_expected_and_swapped_labels():
    cases = read(DATA)
    assert not any(lines.compare(cases, WALL).values())
    swapped = read(DATA.replace("blocked", "x").replace("visible", "blocked").replace("x", "visible"))
    errors = lines.compare(swapped, WALL)
    assert errors["false_visible"] == ["open"]
    assert errors["false_blocked"] == ["wall"]


def test_index_disagreement_is_separate(monkeypatch):
    monkeypatch.setattr(lines, "blocked", lambda *_: False)
    errors = lines.compare(read(DATA), WALL)
    assert errors == {
        "false_visible": [],
        "false_blocked": [],
        "inconsistent": ["wall"],
    }


@pytest.mark.parametrize(
    "extra",
    [
        "rev,1,1,1,1,1,-1,visible",
        "wall,1,1,1,1,1,2,visible",
        "bad,1,1,1,1,1,1,blocked",
        "bad,nan,1,1,1,1,3,blocked",
        "bad,1,1,1,1,1,2,unknown",
    ],
)
def test_invalid_case(extra):
    with pytest.raises(ValueError):
        read(DATA + extra)
