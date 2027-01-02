//! The transformation on a small synthetic demo, no network and no real demo.
//! Each test states the rule of ml/ticks/transform.py it checks.

use parser::second_pass::game_events::{EventField, GameEvent};
use parser::second_pass::variants::Variant;
use std::collections::HashMap;
use std::path::Path;
use vigilansee_extract::ExtractError;
use vigilansee_extract::frame::{Col, Strs};
use vigilansee_extract::parse::{Parsed, RawTicks};
use vigilansee_extract::transform::{Event, transform};
use vigilansee_extract::{DemoId, write};

// Fake SteamIDs, not real accounts.
const A: u64 = 100;
const B: u64 = 20;
const COACH: u64 = 3;

/// One raw row: (tick, steamid, team, alive, freeze, warmup).
type Row = (i32, u64, u32, bool, bool, bool);

fn raw(rows: &[Row]) -> RawTicks {
    let n = rows.len();
    let mut cols: HashMap<String, Col> = HashMap::new();
    let mut put = |name: &str, col: Col| {
        cols.insert(name.to_string(), col);
    };
    put("tick", Col::I32(rows.iter().map(|r| Some(r.0)).collect()));
    put(
        "steamid",
        Col::U64(rows.iter().map(|r| Some(r.1)).collect()),
    );
    put(
        "team_num",
        Col::U32(rows.iter().map(|r| Some(r.2)).collect()),
    );
    put(
        "is_alive",
        Col::Bool(rows.iter().map(|r| Some(r.3)).collect()),
    );
    put(
        "is_freeze_period",
        Col::Bool(rows.iter().map(|r| Some(r.4)).collect()),
    );
    put(
        "is_warmup_period",
        Col::Bool(rows.iter().map(|r| Some(r.5)).collect()),
    );
    put(
        "name",
        Col::Str(Strs::from_options(
            rows.iter().map(|r| Some(format!("p{}", r.1))),
        )),
    );
    put(
        "team_clan_name",
        Col::Str(Strs::from_options(
            rows.iter().map(|_| Some("Team".to_string())),
        )),
    );
    for f in [
        "X",
        "Y",
        "Z",
        "velocity_X",
        "velocity_Y",
        "velocity_Z",
        "pitch",
        "yaw",
    ] {
        put(f, Col::F32(vec![Some(0.0); n]));
    }
    for b in [
        "FORWARD",
        "BACK",
        "LEFT",
        "RIGHT",
        "RELOAD",
        "INSPECT",
        "USE",
        "FIRE",
        "RIGHTCLICK",
    ] {
        put(b, Col::Bool(vec![Some(false); n]));
    }
    for b in ["is_walking", "is_airborne", "ducked"] {
        put(b, Col::Bool(vec![Some(false); n]));
    }
    put(
        "active_weapon_name",
        Col::Str(Strs::from_options(vec![Some("AK-47".to_string()); n])),
    );
    put("active_weapon_ammo", Col::U32(vec![Some(30); n]));
    put("total_rounds_played", Col::I32(vec![Some(0); n]));
    RawTicks { len: n, cols }
}

fn set(raw: &mut RawTicks, name: &str, col: Col) {
    assert_eq!(col.len(), raw.len, "{name}");
    raw.cols.insert(name.to_string(), col);
}

fn event(name: &str, tick: i32, fields: Vec<(&str, Option<Variant>)>) -> GameEvent {
    let mut fields: Vec<EventField> = fields
        .into_iter()
        .map(|(n, data)| EventField {
            name: n.to_string(),
            data,
        })
        .collect();
    fields.push(EventField {
        name: "tick".into(),
        data: Some(Variant::I32(tick)),
    });
    GameEvent {
        name: name.to_string(),
        fields,
        tick,
    }
}

fn parsed(ticks: RawTicks, events: Vec<GameEvent>) -> Parsed {
    let mut by_name: HashMap<String, Vec<GameEvent>> = HashMap::new();
    for e in events {
        by_name.entry(e.name.clone()).or_default().push(e);
    }
    let header = HashMap::from([("map_name".to_string(), "de_test".to_string())]);
    Parsed {
        ticks,
        events: by_name,
        header,
        pickups: vec![],
    }
}

fn ident() -> DemoId {
    DemoId::of(Path::new("data/demos/match-x/a-vs-b-m1-test.dem")).unwrap()
}

/// Two players over ticks 1..=6, freeze on 1..=2, plus a coach on team 3 who is never alive and a
/// warmup row.
fn two_players() -> Vec<Row> {
    let mut rows = vec![(0, A, 2, true, false, true)];
    for t in 1..=6 {
        let freeze = t <= 2;
        rows.push((t, A, 2, true, freeze, false));
        rows.push((t, B, 3, true, freeze, false));
        rows.push((t, COACH, 3, false, freeze, false));
    }
    rows
}

#[test]
fn rows_drop_warmup_and_never_alive_players_and_sort_by_tick_then_steamid_text() {
    let tables = transform(&parsed(raw(&two_players()), vec![]), ident(), None).unwrap();
    let t = &tables.ticks;
    assert_eq!(t.len(), 12);
    assert_eq!(t.steamids, vec!["100", "20"]); // text order: "100" < "20"
    assert_eq!(&t.tick[..4], &[1, 1, 2, 2]);
    assert_eq!(&t.player[..2], &[0, 1]);
    assert_eq!((t.side[0], t.side[1]), ("T", "CT"));
    assert_eq!(tables.demo.players.len(), 2);
    assert_eq!(tables.demo.n_ticks, 6);
    assert_eq!(tables.demo.players[0].name.as_deref(), Some("p100"));
    assert_eq!(
        tables.demo.missing_buttons.as_deref(),
        Some("walk,jump,duck,scroll_jump")
    );
}

#[test]
fn phases_rounds_and_the_post_phase_follow_round_end_events() {
    let mut r = raw(&two_players());
    // total_rounds_played increments on the round_end tick (4); ticks 4..=6 are 'post'.
    let rounds: Vec<Option<i32>> = two_players()
        .iter()
        .map(|row| Some(i32::from(row.0 >= 4)))
        .collect();
    set(&mut r, "total_rounds_played", Col::I32(rounds));
    let events = vec![
        // The round_end at match start has no winner: it is dropped.
        event("round_end", 1, vec![("winner", None), ("reason", None)]),
        event(
            "round_end",
            4,
            vec![
                ("winner", Some(Variant::String("T".into()))),
                ("reason", Some(Variant::String("t_killed".into()))),
            ],
        ),
    ];
    let tables = transform(&parsed(r, events), ident(), None).unwrap();
    let t = &tables.ticks;
    let by_tick: Vec<(i32, &str, i16)> = (0..t.len())
        .step_by(2)
        .map(|i| (t.tick[i], t.phase[i], t.round[i]))
        .collect();
    assert_eq!(
        by_tick,
        vec![
            (1, "freeze", 0),
            (2, "freeze", 0),
            (3, "live", 0),
            (4, "post", 0),
            (5, "post", 0),
            (6, "post", 0)
        ]
    );
    let end: Vec<&Event> = tables
        .events
        .iter()
        .filter(|e| e.kind == "round_end")
        .collect();
    assert_eq!(end.len(), 1);
    assert_eq!(end[0].detail.as_deref(), Some("winner=T;reason=t_killed"));
}

#[test]
fn the_match_starts_at_the_freeze_before_the_last_announcement() {
    // Freeze on 1..=2 (voided round), live 3..=4, freeze again 5..=6 ending with the announcement.
    let mut rows = vec![];
    for t in 1..=8 {
        let freeze = t <= 2 || (5..=6).contains(&t);
        rows.push((t, A, 2, true, freeze, false));
    }
    let events = vec![
        event("round_announce_match_start", 2, vec![]),
        event("round_announce_match_start", 6, vec![]),
        event(
            "weapon_fire",
            3,
            vec![
                ("user_steamid", Some(Variant::String("100".into()))),
                ("weapon", Some(Variant::String("weapon_ak47".into()))),
            ],
        ),
    ];
    let tables = transform(&parsed(raw(&rows), events), ident(), None).unwrap();
    assert_eq!(tables.ticks.tick.first(), Some(&5));
    assert!(
        tables.events.iter().all(|e| e.kind != "shot"),
        "events before the start are dropped"
    );
}

#[test]
fn held_buttons_come_from_the_command_and_fall_back_where_it_is_missing() {
    let rows: Vec<Row> = (1..=3).map(|t| (t, A, 2, true, false, false)).collect();
    let mut r = raw(&rows);
    // Tick 1: command says jump (bit 1). Tick 2: no command, legacy `buttons` says attack (bit 0).
    // Tick 3: command present and zero: everything released.
    set(
        &mut r,
        "usercmd_buttonstate_1",
        Col::U64(vec![Some(1 << 1), None, Some(0)]),
    );
    set(&mut r, "buttons", Col::U64(vec![Some(0), Some(1), Some(1)]));
    set(
        &mut r,
        "FIRE",
        Col::Bool(vec![Some(false), Some(true), Some(true)]),
    );
    set(
        &mut r,
        "usercmd_buttonstate_3",
        Col::U64(vec![Some(0), Some(1 << 1), Some(0)]),
    );
    let tables = transform(&parsed(r, vec![]), ident(), None).unwrap();
    let t = &tables.ticks;
    let col = |name: &str| {
        t.btn[vigilansee_extract::transform::BUTTONS
            .iter()
            .position(|b| *b == name)
            .unwrap()]
        .clone()
    };
    assert_eq!(col("jump"), vec![true, false, false]);
    assert_eq!(col("attack"), vec![false, true, false]);
    assert_eq!(col("scroll_jump"), vec![false, true, false]);
    assert_eq!(t.has_command, vec![true, false, true]);
    assert_eq!(t.legacy[7], vec![false, true, true]); // legacy_btn_attack = FIRE
    assert_eq!(tables.demo.missing_buttons, None);
    let kinds: Vec<(&str, i64)> = tables.events.iter().map(|e| (e.kind, e.tick)).collect();
    assert_eq!(kinds, vec![("jump", 1), ("scroll_jump", 2)]);
}

#[test]
fn derived_events_weapon_switches_and_takeoffs() {
    let rows: Vec<Row> = (1..=4).map(|t| (t, A, 2, true, false, false)).collect();
    let mut r = raw(&rows);
    let w = ["Glock-18", "Glock-18", "AK-47", "AK-47"].map(|s| Some(s.to_string()));
    set(
        &mut r,
        "active_weapon_name",
        Col::Str(Strs::from_options(w)),
    );
    // Airborne from tick 2; vz is still 0 there and exceeds 200 one tick later: a take-off.
    set(
        &mut r,
        "is_airborne",
        Col::Bool(vec![Some(false), Some(true), Some(true), Some(true)]),
    );
    set(
        &mut r,
        "velocity_Z",
        Col::F32(vec![Some(0.0), Some(0.0), Some(285.0), Some(100.0)]),
    );
    let tables = transform(&parsed(r, vec![]), ident(), None).unwrap();
    let got: Vec<(&str, i64, Option<&str>, Option<&str>)> = tables
        .events
        .iter()
        .map(|e| {
            (
                e.kind,
                e.tick,
                e.weapon.as_deref(),
                e.prev_weapon.as_deref(),
            )
        })
        .collect();
    assert_eq!(
        got,
        vec![
            ("takeoff", 2, Some("Glock-18"), None),
            ("weapon_switch", 3, Some("AK-47"), Some("Glock-18"))
        ]
    );
}

#[test]
fn world_damage_has_no_attacker_and_damage_is_int16() {
    let rows: Vec<Row> = (1..=3).map(|t| (t, A, 2, true, false, false)).collect();
    let hurt = |attacker: Option<&str>| {
        event(
            "player_hurt",
            2,
            vec![
                (
                    "attacker_steamid",
                    attacker.map(|s| Variant::String(s.into())),
                ),
                ("user_steamid", Some(Variant::String("100".into()))),
                ("weapon", Some(Variant::String("ak47".into()))),
                ("hitgroup", Some(Variant::String("head".into()))),
                ("dmg_health", Some(Variant::I32(27))),
            ],
        )
    };
    let tables = transform(
        &parsed(
            raw(&rows),
            vec![hurt(Some("20")), hurt(None), hurt(Some("0"))],
        ),
        ident(),
        None,
    )
    .unwrap();
    let got: Vec<(Option<&str>, Option<i16>)> = tables
        .events
        .iter()
        .map(|e| (e.steamid.as_deref(), e.damage))
        .collect();
    assert_eq!(
        got,
        vec![(Some("20"), Some(27)), (None, Some(27)), (None, Some(27))]
    );
    assert_eq!(tables.events[0].round, 0);
}

#[test]
fn duplicate_rows_and_out_of_range_values_are_errors_not_panics() {
    let rows = vec![(1, A, 2, true, false, false), (1, A, 2, true, false, false)];
    assert!(matches!(
        transform(&parsed(raw(&rows), vec![]), ident(), None),
        Err(ExtractError::Schema(_))
    ));
    let rows = vec![(1, A, 2, true, false, false)];
    let mut r = raw(&rows);
    set(&mut r, "active_weapon_ammo", Col::U32(vec![Some(70_000)]));
    assert!(matches!(
        transform(&parsed(r, vec![]), ident(), None),
        Err(ExtractError::Schema(_))
    ));
    let mut r = raw(&rows);
    r.cols.remove("is_alive");
    assert!(matches!(
        transform(&parsed(r, vec![]), ident(), None),
        Err(ExtractError::MissingProps(_))
    ));
}

#[test]
fn an_empty_demo_gives_empty_tables() {
    let tables = transform(&parsed(raw(&[]), vec![]), ident(), None).unwrap();
    assert!(tables.ticks.is_empty() && tables.events.is_empty() && tables.demo.players.is_empty());
    assert!(write::batches(&tables).is_ok());
}
