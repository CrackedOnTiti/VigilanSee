import sys
from types import SimpleNamespace

import pandas as pd

import extract_ticks
from transform import GAME_EVENTS, MATCH_START, VERIFIED_PROPS


def test_parse_demo_batches_events_and_preserves_requested_order(monkeypatch, tmp_path):
    calls = []
    names = [*GAME_EVENTS, MATCH_START]
    ticks = pd.DataFrame(columns=VERIFIED_PROPS)
    end = pd.DataFrame({"tick": [10, 20], "winner": [None, 2], "reason": [None, 1]})
    start = pd.DataFrame({"tick": [8]})

    class Parser:
        def __init__(self, _path):
            pass

        def parse_ticks(self, _props):
            return ticks

        def parse_events(self, events):
            calls.append(list(events))
            return [(MATCH_START, start), ("round_end", end)]

        def parse_header(self):
            return {"map_name": "de_mirage"}

    monkeypatch.setitem(sys.modules, "demoparser2", SimpleNamespace(DemoParser=Parser))
    parsed_ticks, events, header = extract_ticks.parse_demo(tmp_path / "map.dem")
    assert calls == [names]
    assert parsed_ticks is ticks
    assert list(events) == names
    assert events["round_end"] is end
    assert events[MATCH_START] is start
    assert events["weapon_fire"] == []
    assert header["map_name"] == "de_mirage"
