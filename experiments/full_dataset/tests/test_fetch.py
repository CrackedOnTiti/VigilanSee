"""fetch.process keeps the verified size and hash, and the tick count, when the team check fails."""
import importlib.util
import json
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]


@pytest.fixture
def fetch(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("full_dataset_fetch", HERE / "fetch.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "DEMOS", tmp_path / "demos")
    monkeypatch.setattr(module, "DONE", tmp_path / "done")
    return module


def task():
    row = {"file_name": "demos/shard/1/a-vs-b-m1-dust2.dem", "match_id": "1", "event": "some-cup",
           "team1": "a", "team2": "b", "match_date": "2026-03-27 10:54:58+00:00", "map_name": "de_dust2",
           "patch_version": "14141", "names": "x;y"}
    return row, {"sha256": "ab" * 32, "size": 3}


def test_failing_team_check_keeps_size_hash_and_tick_rows(fetch, monkeypatch):
    def download(name, dest):  # stub: writes the demo and returns the Hub's size and hash
        dest.write_bytes(b"dem")
        return 3, "ab" * 32

    def teams(match, stem):
        raise ValueError("tick rows 10, demo players 10, fingerprint rows 10, teams 0")

    monkeypatch.setattr(fetch, "local_names", lambda row: ("cup-a-vs-b-1", "a-vs-b-m1-dust2"))
    monkeypatch.setattr(fetch, "download", download)
    monkeypatch.setattr(fetch.extract_ticks, "extract_one", lambda dem, out: None)
    monkeypatch.setattr(fetch.fingerprints, "extract_one", lambda dem, out, command_buttons: None)
    monkeypatch.setattr(fetch, "tick_rows", lambda match, stem: 10)
    monkeypatch.setattr(fetch, "check", teams)
    fetch.process(task())
    record = json.loads((fetch.DONE / "cup-a-vs-b-1__a-vs-b-m1-dust2.json").read_text())
    assert record["status"].startswith("failed: ValueError")
    assert (record["size"], record["sha256"], record["tick_rows"]) == (3, "ab" * 32, 10)
    assert not any((fetch.DEMOS).rglob("*.dem"))  # the demo is still deleted


def test_wrong_hash_records_no_size(fetch, monkeypatch):
    def download(name, dest):
        dest.write_bytes(b"dem")
        return 3, "cd" * 32

    monkeypatch.setattr(fetch, "local_names", lambda row: ("cup-a-vs-b-1", "a-vs-b-m1-dust2"))
    monkeypatch.setattr(fetch, "download", download)
    fetch.process(task())
    record = json.loads((fetch.DONE / "cup-a-vs-b-1__a-vs-b-m1-dust2.json").read_text())
    assert record["status"].startswith("failed: ValueError: hash or size differs")
    assert "sha256" not in record and "size" not in record
