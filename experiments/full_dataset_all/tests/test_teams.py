"""Team names from rosters (experiments/full_dataset/manifest.py) on synthetic maps only."""
import importlib.util
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("full_dataset_manifest", ROOT / "experiments/full_dataset/manifest.py")
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

# Keyne's case: A is named by its demo. B shares three players with A. C shares three with B and only one
# with A. The opponent OPP is the same, named, on every map.
A = ["1", "2", "3", "4", "5"]
B = ["1", "2", "3", "6", "7"]
C = ["1", "6", "7", "8", "9"]
OPP = ["11", "12", "13", "14", "15"]
UNNAMED = "failed: ValueError: tick rows 10, demo players 10, fingerprint rows 10, teams 0"


def _add_map(done: Path, fingerprints: Path, key: str, rosters: list[list[str]], teams: list[str] | None,
             meta: dict) -> None:
    players = [p for roster in rosters for p in roster]
    team = [t for roster, t in zip(rosters, teams, strict=True) for _ in roster] if teams else [None] * 10
    pd.DataFrame({"player": players, "name": players, "team": team}).to_csv(fingerprints / f"{key}.csv",
                                                                             index=False)
    status = "ok" if teams else UNNAMED
    (done / f"{key}.json").write_text(json.dumps({"status": status, "file_path": key}))
    meta[key] = [{"players": [{"steamid": int(p)} for p in roster]} for roster in rosters]


def _setup(tmp_path: Path, monkeypatch) -> tuple[Path, Path, dict]:
    done, fingerprints = tmp_path / "done", tmp_path / "fingerprints"
    done.mkdir(parents=True)
    fingerprints.mkdir()
    meta: dict = {}
    monkeypatch.setattr(m, "DONE", done)
    monkeypatch.setattr(m, "FINGERPRINTS", fingerprints)
    monkeypatch.setattr(m, "read_meta", lambda files: {f: meta[f] for f in files})
    return done, fingerprints, meta


def _outcome(done: Path, fingerprints: Path) -> dict:
    out = {}
    for p in sorted(done.glob("*.json")):
        status = json.loads(p.read_text())["status"]
        teams = sorted(pd.read_csv(fingerprints / f"{p.stem}.csv")["team"].dropna().unique())
        out[p.stem] = (status, teams if status.startswith("ok") else None)
    return out


def test_team_names_do_not_depend_on_a_checkpoint_after_b(tmp_path, monkeypatch):
    results = []
    for checkpoint in (False, True):
        done, fingerprints, meta = _setup(tmp_path / str(checkpoint), monkeypatch)
        _add_map(done, fingerprints, "a", [A, OPP], ["Alpha", "Omega"], meta)
        _add_map(done, fingerprints, "b", [B, OPP], None, meta)
        if checkpoint:
            m.fill_team_names()
        _add_map(done, fingerprints, "c", [C, OPP], None, meta)
        m.fill_team_names()
        results.append(_outcome(done, fingerprints))
    assert results[0] == results[1]
    assert results[0]["b"] == (m.ROSTER_NAMED, ["Alpha", "Omega"])
    assert results[0]["c"] == (UNNAMED, None)  # a roster named from rosters supplies no name


def test_a_map_named_by_an_earlier_run_goes_back_when_no_name_is_found(tmp_path, monkeypatch):
    done, fingerprints, meta = _setup(tmp_path, monkeypatch)
    _add_map(done, fingerprints, "a", [A, OPP], ["Alpha", "Omega"], meta)
    _add_map(done, fingerprints, "b", [B, OPP], None, meta)
    m.fill_team_names()
    assert _outcome(done, fingerprints)["b"][0] == m.ROSTER_NAMED
    (done / "a.json").write_text(json.dumps({"status": UNNAMED, "file_path": "a"}))  # A loses its name
    m.fill_team_names()
    assert json.loads((done / "b.json").read_text())["status"] == UNNAMED
