"""compare.py on small synthetic extraction folders: the inventory check, then a clean pass.

Run from the repo root:
  uv run --with pytest --with pyarrow==26.0.1 --with numpy==2.5.5 python -m pytest vigilansee-extract/check/tests
"""
import importlib.util
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

_spec = importlib.util.spec_from_file_location("compare", Path(__file__).parents[1] / "compare.py")
compare = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(compare)

DEMO = "match-a/map-1"
TABLES = {
    "ticks": pa.table({"tick": [1, 1, 2], "steamid": ["a", "b", "a"], "x": [0.5, 1.5, 2.5]}),
    "events": pa.table({"tick": [1, 2], "type": ["shot", "kill"]}),
    "demo": pa.table({"steamid": ["a", "b"], "map": ["de_dust2", "de_dust2"]}),
}


def extraction(root: Path, demo: str = DEMO, tables=tuple(TABLES), suffix: str = "") -> Path:
    folder = root / demo
    folder.mkdir(parents=True, exist_ok=True)
    for name in tables:
        pq.write_table(TABLES[name], folder / f"{name}{suffix}.parquet")
    return root


def run(tmp_path: Path, python: Path, rust: Path, capsys) -> tuple[int, str]:
    out = tmp_path / "report" / "comparison.csv"
    code = compare.main(python, rust, out, None)
    printed = capsys.readouterr().out
    if code != 0 or "inventory" in printed:
        assert not out.exists()
    return code, printed


def test_identical_extractions_pass(tmp_path, capsys):
    code, printed = run(tmp_path, extraction(tmp_path / "py"), extraction(tmp_path / "rs"), capsys)
    assert code == 0
    assert "3 tables" in printed and "0 not equal" in printed


@pytest.mark.parametrize("empty", ["python", "rust", "both"])
def test_an_empty_root_fails(tmp_path, capsys, empty):
    python, rust = tmp_path / "py", tmp_path / "rs"
    python.mkdir(), rust.mkdir()
    if empty not in ("python", "both"):
        extraction(python)
    if empty not in ("rust", "both"):
        extraction(rust)
    code, printed = run(tmp_path, python, rust, capsys)
    assert code == 1
    sides = ["python", "rust"] if empty == "both" else [empty]
    for side in sides:
        assert f"{side}: no table under" in printed


def test_a_missing_root_fails(tmp_path, capsys):
    code, printed = run(tmp_path, extraction(tmp_path / "py"), tmp_path / "nowhere", capsys)
    assert code == 1 and "rust:" in printed and "is not a folder" in printed


@pytest.mark.parametrize("side", ["python", "rust"])
def test_a_table_on_one_side_only_fails(tmp_path, capsys, side):
    full, partial = extraction(tmp_path / "full"), extraction(tmp_path / "partial", tables=("ticks", "demo"))
    python, rust = (full, partial) if side == "python" else (partial, full)
    code, printed = run(tmp_path, python, rust, capsys)
    assert code == 1 and f"{DEMO}: events only in {side}" in printed


def test_a_table_missing_on_both_sides_fails(tmp_path, capsys):
    python = extraction(tmp_path / "py", tables=("ticks", "demo"))
    rust = extraction(tmp_path / "rs", tables=("ticks", "demo"))
    code, printed = run(tmp_path, python, rust, capsys)
    assert code == 1 and f"{DEMO}: events missing on both sides" in printed


def test_a_part_is_checked_on_its_own(tmp_path, capsys):
    python = extraction(extraction(tmp_path / "py"), suffix="-p2")
    rust = extraction(extraction(tmp_path / "rs"), tables=("ticks", "events"), suffix="-p2")
    code, printed = run(tmp_path, python, rust, capsys)
    assert code == 1 and f"{DEMO} part 2: demo only in python" in printed
    assert f"{DEMO}: demo" not in printed


@pytest.mark.parametrize("side", ["python", "rust"])
def test_a_leftover_writing_marker_fails(tmp_path, capsys, side):
    python, rust = extraction(tmp_path / "py"), extraction(tmp_path / "rs")
    marker = (python if side == "python" else rust) / DEMO / ".writing-0"
    marker.mkdir()
    (marker / "ticks.tmp").write_bytes(b"partial")
    code, printed = run(tmp_path, python, rust, capsys)
    assert code == 1 and f"{side}: interrupted extraction, {DEMO}/.writing-0 left" in printed
