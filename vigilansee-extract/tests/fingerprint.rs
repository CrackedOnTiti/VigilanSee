//! The habits and buy vectors on a small synthetic demo, no network and no real demo.
//! Each test states the rule of ml/vectors/habits.py, ml/vectors/buy.py or the roster of
//! experiments/tick_features/fingerprints.py it checks.

use parser::second_pass::game_events::{EventField, GameEvent};
use parser::second_pass::variants::Variant;
use std::collections::HashMap;
use vigilansee_extract::ExtractError;
use vigilansee_extract::fingerprint::{BUY, HABITS, fingerprint};
use vigilansee_extract::frame::{Col, Strs};
use vigilansee_extract::parse::RawTicks;

// Fake SteamIDs, not real accounts.
const A: u64 = 100;
const COACH: u64 = 3;

/// Ticks 0 (warmup), 1 and 2 (freeze), 3 to 5 (live) for player A, the same ticks for a coach
/// on a team slot who is never alive.
fn raw() -> RawTicks {
    let mut rows = vec![];
    for sid in [A, COACH] {
        for tick in 0..6 {
            rows.push((tick, sid));
        }
    }
    let n = rows.len();
    let mut cols: HashMap<String, Col> = HashMap::new();
    let mut put = |name: &str, col: Col| {
        cols.insert(name.to_string(), col);
    };
    let per_row = |f: &dyn Fn(i32, u64) -> bool| -> Col {
        Col::Bool(rows.iter().map(|&(t, s)| Some(f(t, s))).collect())
    };
    put("tick", Col::I32(rows.iter().map(|r| Some(r.0)).collect()));
    put(
        "steamid",
        Col::U64(rows.iter().map(|r| Some(r.1)).collect()),
    );
    put("team_num", Col::U32(vec![Some(2); n]));
    put("is_alive", per_row(&|_, s| s == A));
    put("is_warmup_period", per_row(&|t, _| t == 0));
    put("is_freeze_period", per_row(&|t, _| t == 1 || t == 2));
    put("RELOAD", per_row(&|t, s| s == A && matches!(t, 0 | 3 | 5)));
    for key in ["FORWARD", "BACK", "LEFT", "RIGHT", "INSPECT", "USE"] {
        put(key, per_row(&|_, _| false));
    }
    put("is_walking", per_row(&|_, _| false));
    put("is_airborne", per_row(&|_, _| false));
    put("ducking", per_row(&|t, s| s == A && t == 4));
    put(
        "name",
        Col::Str(Strs::from_options(
            rows.iter().map(|r| Some(format!("p{}", r.1))),
        )),
    );
    put(
        "team_clan_name",
        Col::Str(Strs::from_options(rows.iter().map(|_| Some("Team".into())))),
    );
    put(
        "active_weapon_name",
        Col::Str(Strs::from_options(rows.iter().map(|&(t, _)| {
            Some(if t == 5 { "M4A4" } else { "AK-47" }.to_string())
        }))),
    );
    put(
        "active_weapon_ammo",
        Col::U32(
            rows.iter()
                .map(|&(t, _)| Some(if t == 5 { 10 } else { 30 }))
                .collect(),
        ),
    );
    put("total_rounds_played", Col::I32(vec![Some(0); n]));
    RawTicks { len: n, cols }
}

fn pickup(tick: i32, item: &str, steamid: u64) -> GameEvent {
    let field = |name: &str, data: Variant| EventField {
        name: name.to_string(),
        data: Some(data),
    };
    GameEvent {
        name: "item_pickup".into(),
        fields: vec![
            field("item", Variant::String(item.into())),
            field("user_steamid", Variant::String(steamid.to_string())),
            field("tick", Variant::I32(tick)),
        ],
        tick,
    }
}

fn habit(values: &[Option<f64>; 12], name: &str) -> Option<f64> {
    HABITS
        .iter()
        .position(|h| *h == name)
        .and_then(|i| values[i])
}

fn buy(values: &[Option<f64>; 8], name: &str) -> Option<f64> {
    BUY.iter().position(|b| *b == name).and_then(|i| values[i])
}

#[test]
fn the_roster_keeps_players_alive_at_least_once() {
    let fp = fingerprint(&raw(), &[]).unwrap_or_else(|e| panic!("{e}"));
    let ids: Vec<&str> = fp.players.iter().map(|p| p.steamid.as_str()).collect();
    assert_eq!(ids, vec!["100"]);
    assert_eq!(fp.players[0].name.as_deref(), Some("p100"));
    assert_eq!(fp.players[0].team.as_deref(), Some("Team"));
}

#[test]
fn rates_count_rising_edges_on_playing_ticks_per_minute_alive() {
    let fp = fingerprint(&raw(), &[]).unwrap_or_else(|e| panic!("{e}"));
    let h = &fp.players[0].habits;
    // Playing ticks: 3, 4, 5 (alive, no freeze, no warmup). Reload turns on at 3 and 5.
    let minutes = 3.0 / 64.0 / 60.0;
    assert_eq!(habit(h, "reload_per_min"), Some(2.0 / minutes));
    // The crouch rate reads the ducking transition, not the ducked state.
    assert_eq!(habit(h, "crouch_per_min"), Some(1.0 / minutes));
    // One switch, AK-47 to M4A4 at tick 5.
    assert_eq!(habit(h, "switch_per_min"), Some(1.0 / minutes));
    // No movement key held: the movement shares are missing, the knife share is 0.
    assert_eq!(habit(h, "walk_frac"), None);
    assert_eq!(habit(h, "knife_out_frac"), Some(0.0));
    // Reloads with a 30-round rifle outside warmup: 30 then 10 bullets left.
    assert_eq!(habit(h, "clip_at_reload"), Some(20.0));
}

#[test]
fn the_command_mask_wins_where_it_is_present() {
    let mut raw = raw();
    // Bit 13 (reload) held at every row where the command is recorded; tick 4 has no command.
    let mask: Vec<Option<u64>> = (0..raw.len)
        .map(|i| if i % 6 == 4 { None } else { Some(1 << 13) })
        .collect();
    raw.cols
        .insert("usercmd_buttonstate_1".into(), Col::U64(mask));
    let fp = fingerprint(&raw, &[]).unwrap_or_else(|e| panic!("{e}"));
    // Outside warmup: held at 1, 2, 3, missing at 4 (named flag: released), held at 5. The edges
    // are at 1 (freeze, not counted) and 5: one on a playing tick.
    let minutes = 3.0 / 64.0 / 60.0;
    assert_eq!(
        habit(&fp.players[0].habits, "reload_per_min"),
        Some(1.0 / minutes)
    );
}

#[test]
fn purchases_are_freeze_time_pickups_without_spawn_items() {
    let events = [
        pickup(1, "knife", A),
        pickup(1, "vesthelm", A),
        pickup(2, "flashbang", A),
        pickup(4, "ak47", A), // live: not a purchase
    ];
    let fp = fingerprint(&raw(), &events).unwrap_or_else(|e| panic!("{e}"));
    let b = &fp.players[0].buy;
    assert_eq!(buy(b, "rank_armor"), Some(0.0));
    assert_eq!(buy(b, "rank_flash"), Some(0.5));
    assert_eq!(buy(b, "rank_smoke"), None);
    // The first freeze tick of the round is 1: first purchase at once, the next one tick later.
    assert_eq!(buy(b, "first_delay_s"), Some(0.0));
    assert_eq!(buy(b, "gap_s"), Some(1.0 / 64.0));
}

#[test]
fn a_missing_prop_is_an_error_not_a_panic() {
    let mut raw = raw();
    raw.cols.remove("ducking");
    assert!(matches!(
        fingerprint(&raw, &[]),
        Err(ExtractError::MissingProps(_))
    ));
}
