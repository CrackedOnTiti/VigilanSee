import contextlib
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


def test_parse_demo_reads_the_header_in_the_read_block(monkeypatch, tmp_path):
    order = []

    class Parser:
        def __init__(self, _path):
            order.append("open")

        def parse_header(self):
            order.append("header")
            return {}

        def parse_ticks(self, _props):
            order.append("ticks")
            return pd.DataFrame(columns=VERIFIED_PROPS)

        def parse_events(self, _events):
            order.append("events")
            return []

    @contextlib.contextmanager
    def step(block):
        order.append(f"<{block}")
        yield
        order.append(f"{block}>")

    monkeypatch.setitem(sys.modules, "demoparser2", SimpleNamespace(DemoParser=Parser))
    extract_ticks.parse_demo(tmp_path / "map.dem", step)
    assert order == ["<read", "open", "header", "read>", "<parse", "ticks", "events", "parse>"]
