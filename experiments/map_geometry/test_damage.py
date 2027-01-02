"""Synthetic events. No game files are needed."""

from types import SimpleNamespace

import pytest

from damage import measure, replay
from mesh_index import build


def event(kind, weapon="ak47"):
    return SimpleNamespace(
        tick=30, round=1, steamid="a", target_steamid="b", type=kind, weapon=weapon, damage=1
    )


def frame(tick, target=False, **changes):
    fields = dict(
        tick=tick,
        steamid="b" if target else "a",
        round=1,
        phase="live",
        alive=True,
        side="T" if target else "CT",
        ducking=False,
        x=20 if target else 0,
        y=0,
        z=0,
    )
    return SimpleNamespace(**(fields | changes))


EVENTS = [event("shot", "weapon_ak47"), event("hurt"), event("kill")]
LETHAL = [frame(30), frame(30, True, alive=False)]


def test_previous_tick_recovers_eligibility_even_behind_cover():
    tree = build([((10, -100, -100), (0, 400, 0), (0, 0, 400))])
    counts = measure(EVENTS, [frame(29), frame(29, True), *LETHAL], tree)
    assert counts["lethal"] == counts["lethal_previous"] == counts["lethal_previous_blocked"] == 1
    assert counts["lethal_now"] == counts["paired"] == 0


@pytest.mark.parametrize("changes", [{"round": 0}, {"side": "CT"}, {"alive": False}, {"phase": "post"}])
def test_no_fallback_to_older_frames(changes):
    ticks = [frame(28), frame(28, True), frame(29), frame(29, True, **changes), *LETHAL]
    counts = measure(EVENTS, ticks, None)
    assert counts["lethal"] == 1
    assert counts["lethal_previous"] == 0


def test_require_a_matching_shot_and_unique_player_ticks():
    assert measure(EVENTS[1:], LETHAL, None)["matched"] == 0
    with pytest.raises(ValueError, match="duplicate"):
        measure(EVENTS, [*LETHAL, frame(30)], None)


def test_change_requires_two_eligible_frames():
    tree = build([((10, -100, -100), (0, 400, 0), (0, 0, 400))])
    ticks = [frame(29), frame(29, True), frame(30), frame(30, True, x=5)]
    counts = measure(EVENTS[:2], ticks, tree)
    assert counts["paired"] == counts["changed"] == 1
    assert counts["lethal"] == 0


def test_reject_mismatched_input_before_parsing(tmp_path):
    path = tmp_path / "sample"
    path.write_bytes(b"test")
    with pytest.raises(ValueError, match="unexpected demo"):
        replay(path, {"size": "4", "sha256": "0" * 64}, None)
