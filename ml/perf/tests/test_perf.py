import csv
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"perf_{name}", HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


measure, dashboard = _load("measure"), _load("dashboard")


def test_held_out_names_are_refused():
    for text in ["data/heldout_singapore/demos/x.dem", "PGL Major Singapore 2026", "held_out/a.dem"]:
        with pytest.raises(measure.HeldOutError):
            measure.check_not_held_out(text)
    measure.check_not_held_out("data/perf/demos/a-vs-b-2391550/a-vs-b-m2-mirage.dem")


def test_the_demo_set_is_five_public_maps_named_by_hash():
    rows = measure.demo_set()
    assert len(rows) == 5
    assert len({r["map"] for r in rows}) == 5
    assert all(re.fullmatch(r"[0-9a-f]{64}", r["sha256"]) for r in rows)
    assert all(r["license"] == "CC-BY-4.0" and len(r["revision"]) == 40 for r in rows)
    assert [int(r["size"]) for r in rows] == sorted(int(r["size"]) for r in rows)
    assert all(r["path"].is_relative_to(measure.DEMOS) for r in rows)


def test_the_peak_counter_resets_between_blocks():
    block = bytearray(64 * 2**20)
    block[:: 4096] = b"x" * len(block[:: 4096])
    before = measure.high_water_kb()
    del block
    measure.reset_high_water()
    assert measure.high_water_kb() < before - 32 * 1024


def _records(walls):
    blocks = {b: {"wall_s": 1.0, "cpu_s": 2.0, "peak_rss_mb": 100.0 + i}
              for i, b in enumerate(measure.BLOCKS)}
    return [{"status": "ok", "wall_s": w, "cpu_s": 9.0, "blocks": blocks, "tick_rows": 10, "event_rows": 2,
             "player_rows": 10} for w in walls]


def _demos(n):
    return [{"map_game": f"d{i}", "size": "500000000"} for i in range(n)]


def test_rows_give_demos_per_hour_and_cost_from_the_batch():
    batch = {"batch_wall_s": 60.0, "batch_peak_rss_sum_mb": 1.0, "min_mem_available_mb": 1.0}
    table = measure.rows_of(_records([50.0, 55.0]), batch, _demos(2), {"scenario": "five"}, 0.36)
    totals = [r for r in table if r["block"] == "total"]
    assert len(table) == 2 * (len(measure.BLOCKS) + 1)
    assert [t["demos_per_hour"] for t in totals] == [120.0, 120.0]
    assert totals[0]["cost_per_demo"] == pytest.approx(0.003)
    assert totals[0]["peak_rss_mb"] == 100.0 + len(measure.BLOCKS) - 1
    no_price = measure.rows_of(_records([5.0]), batch | {"batch_wall_s": 5.0}, _demos(1), {}, None)
    assert no_price[-1]["cost_per_demo"] is None and no_price[-1]["demos_per_hour"] == 720.0


def test_the_target_needs_every_demo_of_every_repetition_under_a_minute():
    batch = {"batch_wall_s": 60.0, "batch_peak_rss_sum_mb": 1.0, "min_mem_available_mb": 1.0}
    rows = []
    for rep, walls in [(1, [40.0, 59.0]), (2, [41.0, 58.0])]:
        common = {"scenario": "five", "repetition": rep}
        rows += measure.rows_of(_records(walls), batch, _demos(2), common, None)
    assert "target (5 at once, each under 60 s): met" in measure.summary(rows, ["d0", "d1"])[-1]
    rows[-1]["wall_s"] = 61.0
    assert ": not met" in measure.summary(rows, ["d0", "d1"])[-1]


def test_a_failed_worker_misses_the_target():
    batch = {"batch_wall_s": 10.0, "batch_peak_rss_sum_mb": 1.0, "min_mem_available_mb": 1.0}
    failed = {"status": "error: worker exit -9: ", "wall_s": 6.0, "cpu_s": 1.0, "blocks": {}}
    records = [*_records([5.0]), failed]
    rows = measure.rows_of(records, batch, _demos(2), {"scenario": "five", "repetition": 1}, None)
    assert rows[-1]["block"] == "total" and rows[-1]["peak_rss_mb"] is None
    line = measure.summary(rows, ["d0", "d1"])[-1]
    assert "not met" in line and "failed extractions 1" in line


def test_the_dashboard_embeds_the_csv_and_loads_nothing_from_outside(tmp_path):
    batch = {"batch_wall_s": 60.0, "batch_peak_rss_sum_mb": 1.0, "min_mem_available_mb": 1.0}
    common = {"run": "2027-01-01T000000Z", "scenario": "five", "repetition": 1, "label": "t</script>",
              "git_commit": "abc", "currency": ""}
    rows = measure.rows_of(_records([50.0]), batch, _demos(1), common, None)
    with (tmp_path / "2027-01-01_t.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=measure.COLUMNS)
        writer.writeheader()
        writer.writerows(measure.rounded({k: r.get(k) for k in measure.COLUMNS}) for r in rows)
    loaded = dashboard.load(tmp_path)
    assert len(loaded) == len(rows) and loaded[-1]["wall_s"] == 50.0
    page = dashboard.build(loaded)
    assert "2027-01-01T000000Z" in page and "t<\\/script>" in page and "t</script>" not in page
    assert not re.search(r"""(src|href)=["']?https?:""", page)
    assert "fetch(" not in page and "XMLHttpRequest" not in page


# ---------- a failed run must not pass (Keyne's cases in #214) ----------

STUB = """import json, sys
dem = sys.argv[2]
print(json.dumps({"status": "ok", "blocks": {}, "tick_rows": 1, "event_rows": 1, "player_rows": 1}))
sys.exit(1 if "bad" in dem else 0)
"""
PUBLISHED = HERE / "results" / "2026-12-29_cloud-xeon-4vcpu.csv"


def test_a_worker_exiting_non_zero_fails_whatever_its_json_says(tmp_path, monkeypatch):
    stub = tmp_path / "stub_worker.py"
    stub.write_text(STUB)
    monkeypatch.setattr(measure, "__file__", str(stub))
    names = ["d0", "d1", "bad2", "d3", "d4"]
    records, batch = measure.run_batch([tmp_path / f"{n}.dem" for n in names], tmp_path / "out")
    assert [r["status"] == "ok" for r in records] == [True, True, False, True, True]
    assert records[2]["status"].startswith("error: worker exit 1")
    demos = [{"map_game": n, "size": "1"} for n in names]
    rows = measure.rows_of(records, batch, demos, {"scenario": "five", "repetition": 1}, 0.36)
    totals = [r for r in rows if r["block"] == "total"]
    assert all(t["demos_per_hour"] is None and t["cost_per_demo"] is None for t in totals)
    line = measure.summary(rows, names)[-1]
    assert ": not met" in line and "failed extractions 1" in line


def published_cases():
    rows = dashboard.load(PUBLISHED.parent)
    rows = [r for r in rows if r["file"] == PUBLISHED.name]
    totals = [i for i, r in enumerate(rows) if r["scenario"] == "five" and r["block"] == "total"
              and r["repetition"] == 3.0]
    removed = rows[:totals[0]] + rows[totals[0] + 1:]
    duplicated = [*rows[:totals[0]], rows[totals[1]], *rows[totals[0] + 1:]]
    return {"published": (rows, True), "one total removed": (removed, False),
            "a duplicate in its place": (duplicated, False)}


@pytest.mark.parametrize("case", ["published", "one total removed", "a duplicate in its place"])
def test_summary_needs_one_ok_total_per_demo_and_repetition(case):
    rows, met = published_cases()[case]
    line = measure.summary(rows, dashboard.expected_demos())[-1]
    assert (": met;" in line) is met


def dashboard_target(rows: list[dict]) -> str:
    """The page's own target() run under node on these rows."""
    page = dashboard.build(rows)
    script = page[page.index("const TARGET_S"):page.index("function render()")]
    js = f"const ROWS = {json.dumps(rows)};\n{script}\nconsole.log(target(ROWS[0].run));"
    return subprocess.run(["node"], input=js, capture_output=True, text=True, check=True).stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="node is needed to run the page's script")
@pytest.mark.parametrize("case", ["published", "one total removed", "a duplicate in its place"])
def test_the_dashboard_target_needs_one_ok_total_per_demo_and_repetition(case):
    rows, met = published_cases()[case]
    out = dashboard_target(rows)
    assert ('class="met"' in out) is met and ('class="not"' in out) is not met
