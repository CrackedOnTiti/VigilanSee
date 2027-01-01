"""Transformation + validation + Parquet round trip, on fake demoparser2-shaped frames."""
import contextlib
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from conftest import P1, P2, P3

import extract_ticks as extractor
import schema
from transform import DemoId, buttons, derived_events, match_start_tick, phases, takeoffs, transform

IDENT = DemoId.of(Path("data/demos/some-match/team-a-vs-team-b-m1-mirage-p2.dem"))


@pytest.fixture
def tables(raw_ticks, raw_events) -> dict[str, pd.DataFrame]:
    return transform(raw_ticks, raw_events, {"map_name": "de_mirage"}, IDENT, "2026-11-20")


def test_weapon_changes_skip_missing_values_and_player_boundaries(tables):
    ticks = tables["ticks"].iloc[:6].copy()
    ticks["steamid"] = [P1] * 4 + [P2] * 2
    ticks["tick"] = [1, 2, 3, 4, 1, 2]
    ticks["weapon"] = pd.Categorical(["A", None, "B", "C", "A", "B"])
    ticks["alive"] = [True] * 5 + [False]
    ticks.index = [0] * len(ticks)
    events = derived_events(ticks.iloc[::-1])
    switches = events.loc[events["type"] == "weapon_switch"]
    assert switches[["steamid", "tick", "prev_weapon", "weapon"]].values.tolist() == [[P1, 4, "B", "C"]]


def test_airborne_lookahead_and_jump_presses_stop_at_player_boundaries(tables):
    ticks = tables["ticks"].iloc[:6].copy()
    ticks["steamid"] = [P1, P1, P2, P3, P3, P3]
    ticks["tick"] = [1, 2, 1, 1, 2, 3]
    ticks["alive"] = ticks["airborne"] = ticks["btn_jump"] = True
    ticks["vz"] = [0, 0, 210, 0, 0, 210]
    events = derived_events(ticks.iloc[::-1])
    assert events.loc[events["type"] == "jump", "steamid"].tolist() == [P1, P2, P3]
    assert events.loc[events["type"] == "takeoff", "steamid"].tolist() == [P2, P3]


def test_demo_id_follows_extract_naming_with_part_suffix():
    assert IDENT.match == "some-match"
    assert IDENT.map_game == "team-a-vs-team-b-m1-mirage"
    assert IDENT.part == 2
    assert IDENT.demo_id == "some-match__team-a-vs-team-b-m1-mirage-p2"
    out = IDENT.output_path(Path("data/ticks"), "ticks")
    assert out == Path("data/ticks/some-match/team-a-vs-team-b-m1-mirage/ticks-p2.parquet")
    single = DemoId.of(Path("x/m/a-vs-b-m1-nuke.dem"))
    assert single.part == 0
    assert single.output_path(Path("o"), "events") == Path("o/m/a-vs-b-m1-nuke/events.parquet")


def test_submit_parts_in_numeric_order_and_skip_existing_outputs(tmp_path):
    out = tmp_path / "out"
    demos = [tmp_path / f"map-p{i}.dem" for i in (1, 2, 3, 9, 10)]
    for path in reversed(demos):
        path.touch()
    complete = DemoId.of(demos[1])
    complete.output_dir(out).mkdir(parents=True)
    for name in schema.TABLES:
        complete.output_path(out, name).touch()
    # Earlier extractors could leave ticks alone, without a staging directory.
    DemoId.of(demos[0]).output_path(out, "ticks").touch()
    assert extractor.demos_to_process(tmp_path, out, force=True) == demos
    assert extractor.demos_to_process(tmp_path, out, force=False) == [demos[0], *demos[2:]]


@pytest.mark.parametrize("force", [False, True])
def test_duplicate_destinations_rejected_before_skip_or_pool(tmp_path, monkeypatch, force):
    out = tmp_path / "out"
    first = tmp_path / "map-p01.dem"
    second = tmp_path / "map-p1.dem"
    first.touch()
    second.touch()
    existing = DemoId.of(first).output_path(out, "ticks")
    existing.parent.mkdir(parents=True)
    existing.touch()
    monkeypatch.setattr(extractor, "ProcessPoolExecutor", lambda workers: pytest.fail("pool started"))
    with pytest.raises(ValueError, match="Duplicate output") as error:
        extractor.main(tmp_path, out, force=force, workers=2)
    assert str(first) in str(error.value) and str(second) in str(error.value)


def test_duplicate_match_and_map_from_different_folders(tmp_path):
    for folder in ("first", "second"):
        demo = tmp_path / folder / "match" / "map.dem"
        demo.parent.mkdir(parents=True)
        demo.touch()
    with pytest.raises(ValueError, match="Duplicate output"):
        extractor.demos_to_process(tmp_path, tmp_path / "out", force=False)


def test_ticks_drop_warmup_and_non_players(tables):
    ticks = tables["ticks"]
    assert ticks["tick"].min() == 5
    assert set(ticks["steamid"]) == {P1, P2, P3}
    assert len(ticks) == 3 * 35


def test_ticks_phases_follow_freeze_flag_and_round_end(tables):
    phase = tables["ticks"].drop_duplicates("tick").set_index("tick")["phase"]
    assert set(phase.loc[5:9]) == {"freeze"}
    assert set(phase.loc[10:24]) == {"live"}
    assert set(phase.loc[25:29]) == {"post"}
    assert set(phase.loc[30:34]) == {"freeze"}
    assert set(phase.loc[35:39]) == {"live"}


def test_ticks_columns_values_and_sides(tables):
    ticks = tables["ticks"].set_index(["steamid", "tick"])
    assert list(tables["ticks"].columns) == schema.TICKS.names
    assert ticks.loc[(P1, 12), "btn_reload"]
    assert ticks.loc[(P1, 16), "btn_jump"]  # from the buttons bitmask
    assert not ticks.loc[(P1, 17), "btn_jump"]
    assert ticks.loc[(P3, 10), "side"] == "CT"
    assert ticks.loc[(P1, 10), "side"] == "T"
    assert not ticks.loc[(P3, 30), "alive"]
    assert ticks.loc[(P2, 12), "btn_scroll_jump"]  # from usercmd_buttonstate_3, not from buttons
    assert not ticks.loc[(P2, 12), "btn_jump"]
    assert ticks.loc[(P1, 30), "round"] == 1


def test_post_ticks_belong_to_the_round_that_just_ended(tables):
    rounds = tables["ticks"].drop_duplicates("tick").set_index("tick")["round"]
    assert set(rounds.loc[5:29]) == {0}  # total_rounds_played is already 1 from tick 25 on
    assert set(rounds.loc[30:39]) == {1}


def test_voided_round_before_the_last_match_start_is_dropped(raw_ticks, raw_events):
    # a match restarted after its first round: announced again at the freeze end of round 1 (tick 35)
    events = {**raw_events, "round_announce_match_start": pd.DataFrame({"tick": [10, 35]})}
    tables = transform(raw_ticks, events, {}, IDENT, None)
    assert tables["ticks"]["tick"].min() == 30  # start of the freeze time that ends at 35
    assert "round_end" not in set(tables["events"]["type"])
    assert set(tables["ticks"].query("tick < 35")["phase"]) == {"freeze"}


def test_match_start_uses_late_spawns_but_ignores_later_freezes(raw_ticks):
    raw_ticks["is_freeze_period"] = raw_ticks["tick"].isin([7, 8, 30])
    raw_ticks["is_alive"] = raw_ticks["tick"] > 10
    events = {"round_announce_match_start": pd.DataFrame({"tick": [10]})}
    assert match_start_tick(raw_ticks, events) == 7
    assert match_start_tick(raw_ticks.query("tick > 10"), events) == 10


def test_split_part_without_announcement_keeps_early_live_ticks(raw_ticks, raw_events):
    del raw_events["round_announce_match_start"]
    part = raw_ticks[raw_ticks["tick"] >= 15]
    tables = transform(part, raw_events, {}, IDENT, played_on=None)
    assert tables["ticks"]["tick"].min() == 15
    assert set(tables["ticks"].query("tick == 15")["phase"]) == {"live"}


def test_match_end_freeze_flag_stays_post():
    # last round ends at tick 6 and the server sets the freeze flag on that same tick (intermission)
    raw = pd.DataFrame({"tick": range(10), "is_freeze_period": [True, True] + [False] * 4 + [True] * 4})
    phase = phases(raw, np.array([6]))
    assert phase.tolist() == ["freeze"] * 2 + ["live"] * 4 + ["post"] * 4


def test_winnerless_round_end_at_match_start_is_ignored(tables):
    phase = tables["ticks"].drop_duplicates("tick").set_index("tick")["phase"]
    assert set(phase.loc[10:24]) == {"live"}
    assert tables["events"].query("type == 'round_end'")["tick"].tolist() == [25]


def test_held_buttons_use_commands_on_new_patches(raw_ticks):
    held, _, missing = buttons(raw_ticks.drop(columns=["buttons"]))  # patch 14172+: no `buttons` prop
    assert missing == []
    jump_ticks = raw_ticks.loc[held["jump"], ["tick", "steamid"]].to_numpy().tolist()
    assert jump_ticks == [[t, int(P1)] for t in (16, 18, 20)]


def test_command_masks_cover_each_held_key_without_affecting_scroll():
    flags = {0: "attack", 1: "jump", 2: "duck", 3: "forward", 4: "back", 5: "use", 9: "left",
             10: "right", 11: "attack2", 13: "reload", 16: "walk", 35: "inspect"}
    raw = pd.DataFrame({"usercmd_buttonstate_1": [1 << bit for bit in flags]})
    held, _, missing = buttons(raw)
    assert missing == ["scroll_jump"]
    assert not held["scroll_jump"].any()
    for i, name in enumerate(flags.values()):
        assert np.flatnonzero(held[name]).tolist() == [i]


def test_command_timing_is_per_button_and_keeps_the_previous_signal(raw_ticks, raw_events):
    player = raw_ticks["steamid"] == int(P1)
    raw_ticks.loc[player, "FIRE"] = raw_ticks.loc[player, "tick"].eq(16)
    raw_ticks.loc[player, "INSPECT"] = raw_ticks.loc[player, "tick"].eq(16)
    raw_ticks.loc[player & raw_ticks["tick"].eq(15), "usercmd_buttonstate_1"] = (1 << 35) | 1
    result = transform(raw_ticks, raw_events, {}, IDENT, None)
    ticks = result["ticks"].set_index(["steamid", "tick"]).loc[P1]
    for key in ("attack", "inspect"):
        assert ticks.loc[15:16, f"btn_{key}"].tolist() == [True, False]
        assert ticks.loc[15:16, f"legacy_btn_{key}"].tolist() == [False, True]
    assert ticks["btn_jump"].equals(ticks["legacy_btn_jump"])
    assert result["events"].query("type == 'inspect'")["tick"].tolist() == [15, 31]


def test_missing_command_uses_previous_value_but_zero_is_a_release(raw_ticks, raw_events):
    raw_ticks["usercmd_buttonstate_1"] = pd.array([0] * len(raw_ticks), dtype="UInt64")
    raw_ticks.loc[raw_ticks["tick"] == 12, "usercmd_buttonstate_1"] = pd.NA
    ticks = transform(raw_ticks, raw_events, {}, IDENT, None)["ticks"].set_index(["steamid", "tick"]).loc[P1]
    assert ticks.loc[12:13, "has_command"].tolist() == [False, True]
    assert ticks.loc[12:13, "legacy_btn_reload"].tolist() == [True, True]
    assert ticks.loc[12:13, "btn_reload"].tolist() == [True, False]


def test_no_command_column_keeps_previous_signals(raw_ticks, raw_events):
    raw = raw_ticks.drop(columns=["usercmd_buttonstate_1"])
    ticks = transform(raw, raw_events, {}, IDENT, None)["ticks"]
    assert not ticks["has_command"].any()
    for name in schema.BUTTONS:
        if name != "scroll_jump":
            assert ticks[f"btn_{name}"].equals(ticks[f"legacy_btn_{name}"])


def test_missing_button_sources_are_reported_and_false(raw_ticks):
    held, _, missing = buttons(raw_ticks.drop(columns=["buttons", "usercmd_buttonstate_1", "FIRE"]))
    assert set(missing) == {"jump", "duck", "attack", "walk"}
    assert not held["jump"].any()
    held, _, missing = buttons(raw_ticks.drop(columns=["usercmd_buttonstate_3"]))
    assert missing == ["scroll_jump"]
    assert not held["scroll_jump"].any()


def test_events_from_game_events_and_ticks(tables):
    events = tables["events"]
    assert list(events.columns) == schema.EVENTS.names
    assert 2 not in set(events["tick"])  # warmup shot dropped
    kill = events[events["type"] == "kill"].iloc[0]
    assert (kill["steamid"], kill["target_steamid"], bool(kill["headshot"])) == (P1, P3, True)
    hurt = events[events["type"] == "hurt"].iloc[0]
    assert hurt["damage"] == 100 and hurt["hitgroup"] == "head"
    switch = events[events["type"] == "weapon_switch"]
    columns = ["tick", "steamid", "prev_weapon", "weapon"]
    assert switch[columns].to_numpy().tolist() == [[14, P1, "AK-47", "Glock-18"]]
    assert sorted(events[events["type"] == "inspect"]["tick"]) == [15, 31]
    assert sorted(events[events["type"] == "jump"]["tick"]) == [16, 18, 20]
    scroll = events[events["type"] == "scroll_jump"]
    assert scroll["tick"].tolist() == [11, 12, 13] and set(scroll["steamid"]) == {P2}
    assert events.query("type == 'takeoff'")[["tick", "steamid"]].to_numpy().tolist() == [[36, P2]]
    end = events[events["type"] == "round_end"].iloc[0]
    assert end["detail"] == "winner=T;reason=ct_killed" and end["round"] == 0
    assert events[events["type"] == "bomb_planted"].iloc[0]["round"] == 1


def test_demo_table_has_one_row_per_player(tables):
    demo = tables["demo"].set_index("steamid")
    assert sorted(demo.index) == sorted([P1, P2, P3])
    assert demo.loc[P3, "first_side"] == "CT"
    assert demo.loc[P1, "team"] == "Team A"
    assert set(demo["map"]) == {"de_mirage"}
    assert set(demo["part"]) == {2}
    assert demo["missing_buttons"].isna().all()


def test_old_tick_projection_still_reads_without_comparison_columns(tables, tmp_path):
    ticks = tables["ticks"]
    old = ticks.loc[:, :"walking"]
    assert not any(c.startswith("legacy_btn_") or c == "has_command" for c in old)
    path = tmp_path / "old.parquet"
    old.to_parquet(path, index=False)
    pd.testing.assert_frame_equal(schema.read(path), old)
    with pytest.raises(schema.SchemaError, match="columns"):
        schema.to_arrow(old, "ticks")


def test_demo_keeps_last_known_name_without_a_team_column(raw_ticks, raw_events):
    raw = raw_ticks.drop(columns="team_clan_name").sort_values("tick", ascending=False)
    player = raw["steamid"] == int(P1)
    last = raw.loc[player, "tick"].max()
    raw.loc[player & (raw["tick"] == last - 1), "name"] = "new name"
    raw.loc[player & (raw["tick"] == last), "name"] = None
    demo = transform(raw, raw_events, {}, IDENT, None)["demo"].set_index("steamid")
    assert demo.loc[P1, "name"] == "new name"
    assert demo["team"].isna().all()


def test_read_selects_columns_in_parquet(tables, tmp_path, monkeypatch):
    path = tmp_path / "ticks.parquet"
    schema.write(tables["ticks"], "ticks", path)
    full = schema.read(path)
    columns = ("weapon", "x", "steamid", "tick")
    read_table = pq.read_table

    def check_projection(source, **kwargs):
        assert kwargs["columns"] == list(columns)
        return read_table(source, **kwargs)

    monkeypatch.setattr(pq, "read_table", check_projection)
    selected = schema.read(path, columns=columns)
    pd.testing.assert_frame_equal(selected, full[list(columns)], check_exact=True)


def test_parquet_round_trip_keeps_schema(tables, tmp_path):
    for name, table in tables.items():
        path = IDENT.output_path(tmp_path, name)
        schema.write(table, name, path)
        back = schema.read(path)
        assert list(back.columns) == list(table.columns)
        assert len(back) == len(table)
        pd.testing.assert_frame_equal(
            back.astype(object).where(back.notna(), None).reset_index(drop=True),
            table.astype(object).where(table.notna(), None).reset_index(drop=True), check_dtype=False)
    assert pq.read_schema(IDENT.output_path(tmp_path, "ticks")).equals(schema.TICKS, check_metadata=False)


def test_validation_rejects_duplicate_tick_rows(tables):
    ticks = tables["ticks"]
    with pytest.raises(schema.SchemaError, match="duplicate"):
        schema.to_arrow(pd.concat([ticks, ticks.iloc[:1]], ignore_index=True), "ticks")


def test_validation_rejects_missing_column_and_bad_type_and_bad_value(tables):
    ticks = tables["ticks"]
    with pytest.raises(schema.SchemaError, match="columns"):
        schema.to_arrow(ticks.drop(columns=["yaw"]), "ticks")
    with pytest.raises(schema.SchemaError, match="type"):
        schema.to_arrow(ticks.assign(x="not a number"), "ticks")
    with pytest.raises(schema.SchemaError, match="phase"):
        schema.to_arrow(ticks.assign(phase="halftime"), "ticks")
    with pytest.raises(schema.SchemaError, match="non-nullable"):
        schema.to_arrow(ticks.assign(tick=np.where(ticks.index == 0, np.nan, ticks["tick"])), "ticks")


def test_empty_event_kinds_are_fine(raw_ticks):
    tables = transform(raw_ticks, {}, {}, IDENT, None)
    for name, table in tables.items():
        schema.to_arrow(table, name)
    assert set(tables["events"]["type"]) <= {"weapon_switch", "inspect", "jump", "scroll_jump", "takeoff"}
    assert P2 in set(tables["demo"]["steamid"])


def test_freeze_flag_combines_players_and_ignores_missing_values():
    flags = pd.array([False, False, True, None, None, None], dtype="boolean")
    raw = pd.DataFrame({"tick": [2, 1, 1, 2, 3, 3], "is_freeze_period": flags}, index=[2, 2, 1, 1, 0, 0])
    assert phases(raw, np.array([], dtype=int)).to_dict() == {1: "freeze", 2: "live", 3: "live"}


def test_tick_storage_keeps_arrow_schema_categories_and_float_bits(tables, tmp_path):
    ticks = tables["ticks"]
    ticks.loc[[0, 1, 2], "x"] = np.array([0.0, -0.0, np.nan], dtype=np.float32)
    ticks.loc[1, "weapon"] = None
    ticks.loc[1, "ammo"] = pd.NA
    validated = schema.to_arrow(ticks, "ticks")
    original, result = tmp_path / "legacy.parquet", tmp_path / "new" / "ticks.parquet"
    pq.write_table(validated, original, compression="zstd")
    schema.write(ticks, "ticks", result)

    legacy_schema = pq.read_schema(original)
    assert pq.read_schema(result).equals(legacy_schema, check_metadata=True)
    assert legacy_schema.equals(schema.TICKS, check_metadata=False)
    before, after = schema.read(original), schema.read(result)
    pd.testing.assert_frame_equal(before, after, check_exact=True)
    before_bits = validated["x"].combine_chunks().view(pa.uint32())
    after_bits = pq.read_table(result)["x"].combine_chunks().view(pa.uint32())
    assert before_bits.equals(after_bits)

    first_group = pq.ParquetFile(result).metadata.row_group(0)
    encodings = {name: first_group.column(i).encodings for i, name in enumerate(schema.TICKS.names)}
    assert "RLE_DICTIONARY" in encodings["steamid"]
    assert "DELTA_BINARY_PACKED" in encodings["tick"]
    assert "PLAIN" in encodings["x"] and "RLE_DICTIONARY" not in encodings["x"]


@pytest.mark.parametrize("step", ["write", "replace"])
@pytest.mark.parametrize("refresh", [False, True])
def test_retry_interrupted_part(tmp_path, tables, monkeypatch, step, refresh):
    source = tmp_path / "map-p2.dem"
    source.touch()
    out = tmp_path / "out"
    ident = DemoId.of(source)
    paths = [ident.output_path(out, name) for name in tables]
    if refresh:
        paths[0].parent.mkdir(parents=True)
        for path in paths:
            path.write_bytes(b"old")
    monkeypatch.setattr(extractor, "parse_demo", lambda *_: (None, None, None))
    monkeypatch.setattr(extractor, "transform", lambda *_: tables.copy())
    owner, method = (schema, "write_arrow") if step == "write" else (Path, "replace")
    original = getattr(owner, method)

    def interrupt(*args):
        original(*args)
        raise OSError("interrupted")

    with monkeypatch.context() as patch, pytest.raises(OSError, match="interrupted"):
        patch.setattr(owner, method, interrupt)
        extractor.extract_one(source, out)
    if refresh and step == "write":
        assert all(path.read_bytes() == b"old" for path in paths)
    assert extractor.demos_to_process(source, out, force=False) == [source]
    extractor.extract_one(source, out)
    assert extractor.demos_to_process(source, out, force=False) == []
    for path, (name, frame) in zip(paths, tables.items(), strict=True):
        assert pq.read_table(path).equals(schema.to_arrow(frame, name), check_metadata=True)


def test_extract_validates_once_before_writing(tables, tmp_path, monkeypatch):
    calls = []
    convert = schema.to_arrow

    def counted(df, name):
        calls.append(name)
        return convert(df, name)

    monkeypatch.setattr(schema, "to_arrow", counted)
    monkeypatch.setattr(extractor, "parse_demo", lambda *_: (None, None, None))
    monkeypatch.setattr(extractor, "transform", lambda *_: tables.copy())
    source = tmp_path / "map.dem"
    source.touch()
    out = tmp_path / "out"
    demo = tables["demo"]
    tables["demo"] = demo.drop(columns=["steamid"])
    with pytest.raises(schema.SchemaError):
        extractor.extract_one(source, out)
    assert not out.exists()

    calls.clear()
    tables["demo"] = demo
    extractor.extract_one(source, out)
    assert calls == list(tables)
    for name, frame in tables.items():
        path = DemoId.of(source).output_path(out, name)
        assert pq.read_table(path).equals(convert(frame, name), check_metadata=True)


@pytest.mark.parametrize(("times", "expected"), [
    ([36, 81, 89], []),
    ([36, 37, 38], [36]),
    ([36, 38], [36]),
    ([36, 39], []),
    ([36], [36]),
])
def test_takeoff_uses_elapsed_ticks_across_missing_samples(tables, times, expected):
    ticks = tables["ticks"].iloc[:len(times)].copy()
    ticks["tick"] = times
    ticks["steamid"] = P1
    ticks["alive"] = ticks["airborne"] = True
    ticks["vz"] = [0] * (len(times) - 1) + [210]
    assert ticks.loc[takeoffs(ticks), "tick"].tolist() == expected


def test_timed_blocks_run_in_order_and_write_the_same_tables(tables, tmp_path, monkeypatch):
    seen = []

    @contextlib.contextmanager
    def step(block):
        seen.append((block, "in"))
        yield
        seen.append((block, "out"))

    def parse(_dem, step=extractor.no_timing):
        for block in ("read", "parse"):
            with step(block):
                pass
        return None, None, None

    monkeypatch.setattr(extractor, "parse_demo", parse)
    monkeypatch.setattr(extractor, "transform", lambda *_: tables.copy())
    source = tmp_path / "map.dem"
    source.touch()
    plain, timed = tmp_path / "plain", tmp_path / "timed"
    extractor.extract_one(source, plain)
    extractor.extract_one(source, timed, step)
    assert seen == [(b, side) for b in extractor.BLOCKS for side in ("in", "out")]
    ident = DemoId.of(source)
    for name in tables:
        assert pq.read_table(ident.output_path(timed, name)).equals(
            pq.read_table(ident.output_path(plain, name)), check_metadata=True)
