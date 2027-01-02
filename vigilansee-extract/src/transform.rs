//! demoparser's output -> the three schema tables, a port of `ml/ticks/transform.py`.
//!
//! Every rule follows the Python reference, including its row order, so that the tables are equal
//! value for value. Function names match the Python ones where there is one.

use crate::error::ExtractError;
use crate::frame::{Col, Strs};
use crate::ident::DemoId;
use crate::parse::{Parsed, RawTicks, event_column};
use parser::second_pass::game_events::GameEvent;
use std::collections::{BTreeMap, HashMap, HashSet};

/// Same constant as `ml/common.py`; the header has no tick rate field.
pub const TICKRATE: i16 = 64;
/// `BUTTONS` of schema.py, in column order.
pub const BUTTONS: [&str; 13] = [
    "forward",
    "back",
    "left",
    "right",
    "jump",
    "duck",
    "walk",
    "attack",
    "attack2",
    "reload",
    "use",
    "inspect",
    "scroll_jump",
];
const HELD: &str = "usercmd_buttonstate_1";
const MATCH_START: &str = "round_announce_match_start";
/// A jump take-off: airborne turns on and `vz` exceeds TAKEOFF_VZ within TAKEOFF_LAG ticks.
const TAKEOFF_VZ: f64 = 200.0;
const TAKEOFF_LAG: usize = 2;

/// `BITS` of command_buttons.py.
fn bit(name: &str) -> Option<u32> {
    Some(match name {
        "attack" => 0,
        "jump" => 1,
        "duck" => 2,
        "forward" => 3,
        "back" => 4,
        "use" => 5,
        "left" => 9,
        "right" => 10,
        "attack2" => 11,
        "reload" => 13,
        "walk" => 16,
        "inspect" => 35,
        _ => return None,
    })
}

/// `BUTTON_SOURCES` of transform.py, in its order.
const BUTTON_SOURCES: [(&str, &[&str]); 13] = [
    ("forward", &["FORWARD"]),
    ("back", &["BACK"]),
    ("left", &["LEFT"]),
    ("right", &["RIGHT"]),
    ("reload", &["RELOAD"]),
    ("use", &["USE"]),
    ("inspect", &["INSPECT"]),
    ("attack", &["FIRE", "buttons", HELD]),
    ("attack2", &["RIGHTCLICK", "buttons", HELD]),
    ("walk", &["buttons", HELD]),
    ("jump", &["buttons", HELD]),
    ("duck", &["buttons", HELD]),
    ("scroll_jump", &["usercmd_buttonstate_3"]),
];
const OPTIONAL: [&str; 3] = ["buttons", HELD, "usercmd_buttonstate_3"];

/// How a game event maps onto the events table (`GAME_EVENTS` of transform.py).
struct EventSpec {
    name: &'static str,
    kind: &'static str,
    steamid: Option<&'static str>,
    target_steamid: Option<&'static str>,
    weapon: Option<&'static str>,
    hitgroup: Option<&'static str>,
    damage: Option<&'static str>,
    headshot: Option<&'static str>,
    detail: Option<&'static [&'static str]>,
}

const fn spec(name: &'static str, kind: &'static str) -> EventSpec {
    EventSpec {
        name,
        kind,
        steamid: None,
        target_steamid: None,
        weapon: None,
        hitgroup: None,
        damage: None,
        headshot: None,
        detail: None,
    }
}

const fn bomb(name: &'static str) -> EventSpec {
    EventSpec {
        steamid: Some("user_steamid"),
        detail: Some(&["site"]),
        ..spec(name, name)
    }
}

const GAME_EVENTS: [EventSpec; 13] = [
    spec("round_start", "round_start"),
    spec("round_freeze_end", "freeze_end"),
    EventSpec {
        detail: Some(&["winner", "reason"]),
        ..spec("round_end", "round_end")
    },
    EventSpec {
        steamid: Some("user_steamid"),
        weapon: Some("weapon"),
        ..spec("weapon_fire", "shot")
    },
    EventSpec {
        steamid: Some("attacker_steamid"),
        target_steamid: Some("user_steamid"),
        weapon: Some("weapon"),
        hitgroup: Some("hitgroup"),
        damage: Some("dmg_health"),
        ..spec("player_hurt", "hurt")
    },
    EventSpec {
        steamid: Some("attacker_steamid"),
        target_steamid: Some("user_steamid"),
        weapon: Some("weapon"),
        headshot: Some("headshot"),
        ..spec("player_death", "kill")
    },
    bomb("bomb_beginplant"),
    bomb("bomb_planted"),
    bomb("bomb_begindefuse"),
    bomb("bomb_defused"),
    bomb("bomb_exploded"),
    bomb("bomb_dropped"),
    bomb("bomb_pickup"),
];

/// The `ticks` table, rows in schema order (tick, then steamid as text).
#[derive(Debug, Default)]
pub struct Ticks {
    pub tick: Vec<i32>,
    pub round: Vec<i16>,
    pub phase: Vec<&'static str>,
    /// Index into `steamids`.
    pub player: Vec<usize>,
    /// Distinct SteamIDs as text, sorted.
    pub steamids: Vec<String>,
    pub side: Vec<&'static str>,
    /// x, y, z, vx, vy, vz, pitch, yaw.
    pub floats: [Vec<Option<f32>>; 8],
    /// One column per `BUTTONS` entry.
    pub btn: Vec<Vec<bool>>,
    pub weapon: Strs,
    pub ammo: Vec<Option<i16>>,
    pub alive: Vec<bool>,
    pub airborne: Vec<bool>,
    pub ducking: Vec<bool>,
    pub walking: Vec<bool>,
    /// One column per `BUTTONS` entry but scroll_jump.
    pub legacy: Vec<Vec<bool>>,
    pub has_command: Vec<bool>,
}

impl Ticks {
    pub fn len(&self) -> usize {
        self.tick.len()
    }

    pub fn is_empty(&self) -> bool {
        self.tick.is_empty()
    }
}

/// One row of the `events` table.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Event {
    pub tick: i64,
    pub round: i16,
    pub kind: &'static str,
    pub steamid: Option<String>,
    pub target_steamid: Option<String>,
    pub weapon: Option<String>,
    pub prev_weapon: Option<String>,
    pub headshot: Option<bool>,
    pub hitgroup: Option<String>,
    pub damage: Option<i16>,
    pub detail: Option<String>,
}

/// One row of the `demo` table (the demo-level fields repeat on every row).
#[derive(Debug, Clone, PartialEq)]
pub struct Player {
    pub steamid: String,
    pub name: Option<String>,
    pub team: Option<String>,
    pub first_side: &'static str,
}

/// The `demo` table.
#[derive(Debug)]
pub struct Demo {
    pub ident: DemoId,
    pub map: Option<String>,
    pub played_on: Option<String>,
    pub n_ticks: i32,
    pub players: Vec<Player>,
    pub missing_buttons: Option<String>,
}

pub struct Tables {
    pub ticks: Ticks,
    pub events: Vec<Event>,
    pub demo: Demo,
}

// ---------- helpers ----------

fn schema_err(msg: impl Into<String>) -> ExtractError {
    ExtractError::Schema(msg.into())
}

/// The tick of every raw row. demoparser always fills it; a null is refused.
fn raw_ticks(raw: &RawTicks) -> Result<Vec<i64>, ExtractError> {
    let col = raw.col("tick")?;
    (0..raw.len)
        .map(|i| {
            col.number(i)
                .map(|x| x as i64)
                .ok_or_else(|| schema_err("a tick row without a tick"))
        })
        .collect()
}

/// The SteamID of every raw row. A null SteamID is refused: pandas would print it as a float.
fn raw_steamids(raw: &RawTicks) -> Result<Vec<u64>, ExtractError> {
    match raw.col("steamid")? {
        Col::U64(v) => v
            .iter()
            .map(|x| x.ok_or_else(|| schema_err("a tick row without a steamid")))
            .collect(),
        _ => Err(schema_err("steamid is not an unsigned 64-bit column")),
    }
}

/// `playing_rows`: the given rows of real players outside warmup, whose SteamID is alive at least
/// once among those rows.
fn playing_rows(
    raw: &RawTicks,
    steamid: &[u64],
    rows: &[usize],
) -> Result<Vec<usize>, ExtractError> {
    let warmup = raw.col("is_warmup_period")?;
    let team = raw.col("team_num")?;
    let alive = raw.col("is_alive")?;
    let candidates: Vec<usize> = rows
        .iter()
        .copied()
        .filter(|&i| !warmup.flag(i) && matches!(team.number(i), Some(t) if t == 2.0 || t == 3.0))
        .collect();
    let ever_alive: HashSet<u64> = candidates
        .iter()
        .filter(|&&i| alive.flag(i))
        .map(|&i| steamid[i])
        .collect();
    Ok(candidates
        .into_iter()
        .filter(|&i| ever_alive.contains(&steamid[i]))
        .collect())
}

/// `_freeze_by_tick`: a tick is frozen if any of the rows reports it.
fn freeze_by_tick(
    raw: &RawTicks,
    tick: &[i64],
    rows: &[usize],
) -> Result<BTreeMap<i64, bool>, ExtractError> {
    let freeze = raw.col("is_freeze_period")?;
    let mut out = BTreeMap::new();
    for &i in rows {
        *out.entry(tick[i]).or_insert(false) |= freeze.flag(i);
    }
    Ok(out)
}

/// Rising edges of a per-tick flag, in tick order (the first tick counts when it is on).
fn freeze_starts(freeze: &BTreeMap<i64, bool>) -> Vec<i64> {
    let mut prev = false;
    let mut starts = vec![];
    for (&t, &on) in freeze {
        if on && !prev {
            starts.push(t);
        }
        prev = on;
    }
    starts
}

/// `phases`: 'post' from a round_end until the next freeze time starts, 'freeze', or 'live'.
/// A freeze start on the same tick as a round_end sorts before it, so 'post' wins on that tick.
fn phases(freeze: &BTreeMap<i64, bool>, round_end_ticks: &[i64]) -> HashMap<i64, &'static str> {
    let mut bounds: Vec<(i64, bool)> = freeze_starts(freeze)
        .into_iter()
        .map(|t| (t, false))
        .collect();
    bounds.extend(round_end_ticks.iter().map(|&t| (t, true)));
    bounds.sort_by_key(|&(t, _)| t); // stable: starts before round ends on the same tick
    freeze
        .iter()
        .map(|(&t, &on)| {
            let last = bounds.partition_point(|&(b, _)| b <= t);
            let after_end = last > 0 && bounds[last - 1].1;
            (
                t,
                if after_end {
                    "post"
                } else if on {
                    "freeze"
                } else {
                    "live"
                },
            )
        })
        .collect()
}

// ---------- events cleaning and match start ----------

/// `clean_events` then the cut at the match start: events by name, empty groups dropped,
/// `round_end` rows without a winner dropped.
fn clean_events(events: &HashMap<String, Vec<GameEvent>>) -> HashMap<String, Vec<GameEvent>> {
    let mut out = HashMap::new();
    for (name, list) in events {
        if list.is_empty() {
            continue;
        }
        let mut list = list.clone();
        if name == "round_end"
            && let Some(winner) = event_column(&list, "winner")
        {
            let keep: Vec<bool> = (0..list.len()).map(|i| !winner.is_null(i)).collect();
            let mut k = keep.iter();
            list.retain(|_| *k.next().unwrap_or(&false));
        }
        out.insert(name.clone(), list);
    }
    out
}

/// The `tick` field of every event of a group.
fn event_ticks(list: &[GameEvent]) -> Result<Vec<i64>, ExtractError> {
    let col = event_column(list, "tick").ok_or_else(|| schema_err("an event without a tick"))?;
    (0..list.len())
        .map(|i| {
            col.number(i)
                .map(|x| x as i64)
                .ok_or_else(|| schema_err("an event without a tick"))
        })
        .collect()
}

/// `match_start_tick`: start of the freeze time that ends at the last MATCH_START announcement.
fn match_start_tick(
    raw: &RawTicks,
    tick: &[i64],
    steamid: &[u64],
    events: &HashMap<String, Vec<GameEvent>>,
) -> Result<Option<i64>, ExtractError> {
    let Some(start) = events.get(MATCH_START).filter(|l| !l.is_empty()) else {
        return Ok(None);
    };
    let Some(announced) = event_ticks(start)?.into_iter().max() else {
        return Ok(None);
    };
    let all: Vec<usize> = (0..raw.len).collect();
    let rows: Vec<usize> = playing_rows(raw, steamid, &all)?
        .into_iter()
        .filter(|&i| tick[i] <= announced)
        .collect();
    let freeze = freeze_by_tick(raw, tick, &rows)?;
    if freeze.is_empty() {
        return Ok(Some(announced));
    }
    Ok(Some(
        freeze_starts(&freeze)
            .into_iter()
            .max()
            .unwrap_or(announced),
    ))
}

// ---------- ticks ----------

/// `buttons` + `prefer_command`: held flags, previous (legacy) flags, buttons with no source.
/// Values are per raw row.
struct Buttons {
    held: Vec<Vec<bool>>,
    previous: Vec<Vec<bool>>,
    missing: Vec<&'static str>,
}

fn buttons(raw: &RawTicks) -> Buttons {
    let has = |c: &str| raw.cols.contains_key(c);
    let mut previous: HashMap<&str, Vec<bool>> = HashMap::new();
    let mut missing = vec![];
    let mut masks: HashMap<&str, Vec<u64>> = HashMap::new();
    for (name, sources) in BUTTON_SOURCES {
        let source = sources.iter().copied().find(|c| has(c));
        let values = match source.and_then(|s| raw.cols.get(s).map(|c| (s, c))) {
            None => {
                if name == "scroll_jump" || !has(HELD) {
                    missing.push(name);
                }
                vec![false; raw.len]
            }
            Some((s, col)) if OPTIONAL.contains(&s) => {
                let mask = masks.entry(s).or_insert_with(|| col.u64_mask());
                let b = bit(if name == "scroll_jump" { "jump" } else { name }).unwrap_or(0);
                mask.iter().map(|m| m & (1u64 << b) != 0).collect()
            }
            Some((_, col)) => (0..raw.len).map(|i| col.flag(i)).collect(),
        };
        previous.insert(name, values);
    }
    let command = raw.cols.get(HELD).map(|col| {
        let mask = masks.remove(HELD).unwrap_or_else(|| col.u64_mask());
        (
            (0..raw.len).map(|i| !col.is_null(i)).collect::<Vec<bool>>(),
            mask,
        )
    });
    let mut held = vec![];
    let mut prev_out = vec![];
    for name in BUTTONS {
        let old = previous
            .remove(name)
            .unwrap_or_else(|| vec![false; raw.len]);
        let value = match (&command, bit(name)) {
            (Some((present, mask)), Some(b)) => old
                .iter()
                .enumerate()
                .map(|(i, &o)| {
                    if present[i] {
                        mask[i] & (1u64 << b) != 0
                    } else {
                        o
                    }
                })
                .collect(),
            _ => old.clone(),
        };
        held.push(value);
        prev_out.push(old);
    }
    Buttons {
        held,
        previous: prev_out,
        missing,
    }
}

fn f32_at(col: &Col, i: usize) -> Option<f32> {
    match col {
        Col::F32(v) => v.get(i).copied().flatten(),
        other => other.number(i).map(|x| x as f32),
    }
}

/// `pd.array(..., dtype="Int16")`: a value outside int16 is refused, as pandas refuses it.
fn int16_at(col: &Col, i: usize, what: &str) -> Result<Option<i16>, ExtractError> {
    match col.number(i) {
        None => Ok(None),
        Some(x) if x.fract() == 0.0 && x >= f64::from(i16::MIN) && x <= f64::from(i16::MAX) => {
            Ok(Some(x as i16))
        }
        Some(x) => Err(schema_err(format!("{what}: {x} does not fit int16"))),
    }
}

/// `ticks_table`: one row per player per tick, plus the buttons with no source.
fn ticks_table(
    raw: &RawTicks,
    tick: &[i64],
    steamid: &[u64],
    rows: &[usize],
    round_end_ticks: &[i64],
) -> Result<(Ticks, Vec<&'static str>), ExtractError> {
    // SteamIDs as text, ranked in text order: the schema sorts rows by (tick, steamid text).
    let mut distinct: Vec<u64> = rows
        .iter()
        .map(|&i| steamid[i])
        .collect::<HashSet<_>>()
        .into_iter()
        .collect();
    distinct.sort_by_key(|s| s.to_string());
    let rank: HashMap<u64, usize> = distinct.iter().enumerate().map(|(r, &s)| (s, r)).collect();
    let mut order = rows.to_vec();
    order.sort_by_key(|&i| (tick[i], rank[&steamid[i]]));
    if order
        .windows(2)
        .any(|w| tick[w[0]] == tick[w[1]] && steamid[w[0]] == steamid[w[1]])
    {
        return Err(schema_err("ticks: duplicate (tick, steamid) rows"));
    }
    let i32_tick =
        |t: i64| i32::try_from(t).map_err(|_| schema_err(format!("tick {t} does not fit int32")));

    let freeze = freeze_by_tick(raw, tick, rows)?;
    let phase = phases(&freeze, round_end_ticks);
    let rounds_col = raw.col("total_rounds_played")?;
    let mut completed: HashMap<i64, Option<f64>> = HashMap::new();
    for &i in rows {
        let slot = completed.entry(tick[i]).or_insert(None);
        if let Some(v) = rounds_col.number(i) {
            *slot = Some(slot.map_or(v, |s: f64| s.max(v)));
        }
    }
    let round_of = |t: i64| -> i16 {
        let done = completed.get(&t).copied().flatten().unwrap_or(0.0) as i64;
        let post = i64::from(phase.get(&t) == Some(&"post"));
        (done - post).max(0) as i16
    };

    let b = buttons(raw);
    let team = raw.col("team_num")?;
    let names = [
        "X",
        "Y",
        "Z",
        "velocity_X",
        "velocity_Y",
        "velocity_Z",
        "pitch",
        "yaw",
    ];
    let float_cols: Vec<&Col> = names.iter().map(|n| raw.col(n)).collect::<Result<_, _>>()?;
    let weapon = raw.col("active_weapon_name")?;
    let ammo = raw.col("active_weapon_ammo")?;
    let flags = ["is_alive", "is_airborne", "ducked", "is_walking"].map(|n| raw.col(n));
    let [alive, airborne, ducking, walking] = flags;
    let (alive, airborne, ducking, walking) = (alive?, airborne?, ducking?, walking?);
    let command = raw.cols.get(HELD);

    let mut out = Ticks {
        steamids: distinct.iter().map(u64::to_string).collect(),
        ..Ticks::default()
    };
    let n = order.len();
    for f in &mut out.floats {
        f.reserve(n);
    }
    let mut weapon_text = Vec::with_capacity(n);
    for &i in &order {
        let t = tick[i];
        out.tick.push(i32_tick(t)?);
        out.round.push(round_of(t));
        out.phase.push(phase.get(&t).copied().unwrap_or("live"));
        out.player.push(rank[&steamid[i]]);
        out.side.push(if team.number(i) == Some(2.0) {
            "T"
        } else {
            "CT"
        });
        for (f, col) in out.floats.iter_mut().zip(&float_cols) {
            f.push(f32_at(col, i));
        }
        weapon_text.push(match weapon {
            Col::Str(s) => s.codes[i],
            _ => -1,
        });
        out.ammo.push(int16_at(ammo, i, "active_weapon_ammo")?);
        out.alive.push(alive.flag(i));
        out.airborne.push(airborne.flag(i));
        out.ducking.push(ducking.flag(i));
        out.walking.push(walking.flag(i));
        out.has_command.push(command.is_some_and(|c| !c.is_null(i)));
    }
    out.weapon = match weapon {
        Col::Str(s) => Strs {
            codes: weapon_text,
            values: s.values.clone(),
        },
        _ => Strs {
            codes: vec![-1; n],
            values: vec![],
        },
    };
    out.btn = b
        .held
        .iter()
        .map(|col| order.iter().map(|&i| col[i]).collect())
        .collect();
    out.legacy = b.previous[..12]
        .iter()
        .map(|col| order.iter().map(|&i| col[i]).collect())
        .collect();
    Ok((out, b.missing))
}

// ---------- events ----------

/// `_steamid`: SteamIDs as text; world or missing actors (null, "0", "None", "nan", "") are null.
fn steamid_value(col: &Col, i: usize) -> Option<String> {
    if col.is_null(i) {
        return None;
    }
    let text = col.pandas_str(i);
    (!matches!(text.as_str(), "0" | "None" | "nan" | "")).then_some(text)
}

fn text_value(col: &Col, i: usize) -> Option<String> {
    match col {
        Col::Str(s) => s.get(i).map(str::to_string),
        other => (!other.is_null(i)).then(|| other.pandas_str(i)),
    }
}

/// `from_game_event`: one game event group -> events rows (round set later).
fn from_game_event(list: &[GameEvent], spec: &EventSpec) -> Result<Vec<Event>, ExtractError> {
    let ticks = event_ticks(list)?;
    let column = |f: Option<&str>| f.and_then(|f| event_column(list, f));
    let (steamid, target, weapon) = (
        column(spec.steamid),
        column(spec.target_steamid),
        column(spec.weapon),
    );
    let (hitgroup, damage, headshot) = (
        column(spec.hitgroup),
        column(spec.damage),
        column(spec.headshot),
    );
    let detail: Vec<(&str, Col)> = spec
        .detail
        .unwrap_or(&[])
        .iter()
        .filter_map(|&c| event_column(list, c).map(|col| (c, col)))
        .collect();
    let mut out = Vec::with_capacity(list.len());
    for (i, &tick) in ticks.iter().enumerate() {
        out.push(Event {
            tick,
            round: 0,
            kind: spec.kind,
            steamid: steamid.as_ref().and_then(|c| steamid_value(c, i)),
            target_steamid: target.as_ref().and_then(|c| steamid_value(c, i)),
            weapon: weapon.as_ref().and_then(|c| text_value(c, i)),
            prev_weapon: None,
            headshot: headshot
                .as_ref()
                .and_then(|c| (!c.is_null(i)).then(|| c.flag(i))),
            hitgroup: hitgroup.as_ref().and_then(|c| text_value(c, i)),
            damage: match &damage {
                Some(c) => int16_at(c, i, spec.name)?,
                None => None,
            },
            detail: (!detail.is_empty()).then(|| {
                detail
                    .iter()
                    .map(|(name, col)| format!("{name}={}", col.pandas_str(i)))
                    .collect::<Vec<_>>()
                    .join(";")
            }),
        });
    }
    Ok(out)
}

/// `derived_events`: weapon switches, inspect and jump presses, scroll jumps, take-offs, read from
/// the ticks table. Rows go kind by kind, each in (steamid, tick) order, as the Python builds them.
fn derived_events(t: &Ticks) -> Vec<Event> {
    // (steamid, tick) order: ticks are unique per player, so this is the stable sort of Python.
    let mut p: Vec<usize> = (0..t.len()).collect();
    p.sort_by_key(|&i| (t.player[i], t.tick[i]));
    let n = p.len();
    let same: Vec<bool> = (0..n)
        .map(|k| k > 0 && t.player[p[k]] == t.player[p[k - 1]])
        .collect();
    let starts = |flag: &dyn Fn(usize) -> bool| -> Vec<bool> {
        (0..n)
            .map(|k| flag(p[k]) && !(same[k] && flag(p[k - 1])))
            .collect()
    };
    let inspect_col = BUTTONS.iter().position(|b| *b == "inspect").unwrap_or(0);
    let jump_col = BUTTONS.iter().position(|b| *b == "jump").unwrap_or(0);
    let scroll_col = BUTTONS.len() - 1;
    let weapon = |i: usize| t.weapon.get(i).map(str::to_string);
    let event = |kind: &'static str, i: usize| Event {
        tick: i64::from(t.tick[i]),
        kind,
        steamid: Some(t.steamids[t.player[i]].clone()),
        weapon: weapon(i),
        ..Event::default()
    };
    let mut out = vec![];
    for k in 0..n {
        let (i, code) = (p[k], t.weapon.codes[p[k]]);
        if same[k] && t.alive[i] && t.alive[p[k - 1]] && code >= 0 {
            let prev = t.weapon.codes[p[k - 1]];
            if prev >= 0 && prev != code {
                out.push(Event {
                    prev_weapon: weapon(p[k - 1]),
                    ..event("weapon_switch", i)
                });
            }
        }
    }
    for (kind, picked) in [
        ("inspect", starts(&|i| t.btn[inspect_col][i])),
        ("jump", starts(&|i| t.btn[jump_col][i])),
        (
            "scroll_jump",
            (0..n).map(|k| t.btn[scroll_col][p[k]]).collect(),
        ),
        ("takeoff", takeoffs(t, &p, &same)),
    ] {
        out.extend((0..n).filter(|&k| picked[k]).map(|k| event(kind, p[k])));
    }
    out
}

/// `takeoffs`: airborne starts of a live player with `vz` > TAKEOFF_VZ on the start or within
/// TAKEOFF_LAG later ticks of the same player.
fn takeoffs(t: &Ticks, p: &[usize], same: &[bool]) -> Vec<bool> {
    let n = p.len();
    let airborne: Vec<bool> = p.iter().map(|&i| t.airborne[i]).collect();
    let start: Vec<bool> = (0..n)
        .map(|k| airborne[k] && !(same[k] && airborne[k - 1]) && t.alive[p[k]])
        .collect();
    // NaN > 200 is false, as in numpy.
    let fast: Vec<bool> = p
        .iter()
        .map(|&i| t.floats[5][i].is_some_and(|vz| f64::from(vz) > TAKEOFF_VZ))
        .collect();
    let tick: Vec<i64> = p.iter().map(|&i| i64::from(t.tick[i])).collect();
    let mut up = fast.clone();
    let mut candidates: Vec<usize> = (0..n).filter(|&k| start[k] && !up[k]).collect();
    for lag in 1..=TAKEOFF_LAG {
        candidates.retain(|&c| {
            c + lag < n && same[c + lag] && tick[c + lag] - tick[c] <= TAKEOFF_LAG as i64
        });
        for &c in &candidates {
            up[c] |= fast[c + lag];
        }
    }
    (0..n).map(|k| start[k] && up[k]).collect()
}

/// `events_table`: game events + derived events, each with the round of the last tick at or before
/// it. Events before the first kept tick are dropped.
fn events_table(
    events: &HashMap<String, Vec<GameEvent>>,
    t: &Ticks,
) -> Result<Vec<Event>, ExtractError> {
    let mut all = vec![];
    for spec in &GAME_EVENTS {
        if let Some(list) = events.get(spec.name).filter(|l| !l.is_empty()) {
            all.extend(from_game_event(list, spec)?);
        }
    }
    all.extend(derived_events(t));
    all.sort_by_key(|e| e.tick); // stable, as pandas' sort_values(kind="stable")
    // Round per tick of the ticks table, ticks ascending.
    let mut rounds: Vec<(i64, i16)> = vec![];
    for (&tick, &round) in t.tick.iter().zip(&t.round) {
        let tick = i64::from(tick);
        match rounds.last_mut() {
            Some((last, r)) if *last == tick => *r = (*r).max(round),
            _ => rounds.push((tick, round)),
        }
    }
    let mut out = Vec::with_capacity(all.len());
    for mut e in all {
        let at = rounds.partition_point(|&(tick, _)| tick <= e.tick);
        if at == 0 {
            continue;
        }
        e.round = rounds[at - 1].1;
        i32::try_from(e.tick)
            .map_err(|_| schema_err(format!("event tick {} does not fit int32", e.tick)))?;
        out.push(e);
    }
    Ok(out)
}

// ---------- demo ----------

/// `demo_table`: one row per player, name and team at the player's last tick (last non-null, as
/// pandas' groupby().last()), first side from the ticks table.
fn demo_table(
    raw: &RawTicks,
    tick: &[i64],
    steamid: &[u64],
    rows: &[usize],
    t: &Ticks,
    meta: DemoMeta,
) -> Result<Demo, ExtractError> {
    let mut by_tick = rows.to_vec();
    by_tick.sort_by_key(|&i| tick[i]); // stable
    let mut last: HashMap<u64, (Option<String>, Option<String>)> = HashMap::new();
    let text = |name: &str, i: usize| match raw.cols.get(name) {
        Some(Col::Str(s)) => s.get(i).map(str::to_string),
        Some(other) => (!other.is_null(i)).then(|| other.pandas_str(i)),
        None => None,
    };
    for &i in &by_tick {
        let slot = last.entry(steamid[i]).or_default();
        if let Some(name) = text("name", i) {
            slot.0 = Some(name);
        }
        if let Some(team) = text("team_clan_name", i) {
            slot.1 = Some(team);
        }
    }
    let mut first_side: Vec<Option<&'static str>> = vec![None; t.steamids.len()];
    for (&player, &side) in t.player.iter().zip(&t.side) {
        first_side[player].get_or_insert(side);
    }
    let mut players = vec![];
    for (r, sid) in t.steamids.iter().enumerate() {
        let key: u64 = sid.parse().map_err(|_| schema_err("demo: bad steamid"))?;
        let (name, team) = last.get(&key).cloned().unwrap_or_default();
        players.push(Player {
            steamid: sid.clone(),
            name,
            team,
            first_side: first_side[r].unwrap_or("T"),
        });
    }
    let n_ticks =
        t.tick.windows(2).filter(|w| w[0] != w[1]).count() + usize::from(!t.tick.is_empty());
    Ok(Demo {
        ident: meta.ident,
        map: meta.header.get("map_name").cloned(),
        played_on: meta.played_on,
        n_ticks: i32::try_from(n_ticks).map_err(|_| schema_err("n_ticks does not fit int32"))?,
        players,
        missing_buttons: None,
    })
}

struct DemoMeta<'a> {
    ident: DemoId,
    header: &'a HashMap<String, String>,
    played_on: Option<String>,
}

/// `transform`: everything parsed from one demo -> the three schema tables.
pub fn transform(
    parsed: &Parsed,
    ident: DemoId,
    played_on: Option<String>,
) -> Result<Tables, ExtractError> {
    let raw = &parsed.ticks;
    let tick = raw_ticks(raw)?;
    let steamid = raw_steamids(raw)?;
    let events = clean_events(&parsed.events);
    let first = match_start_tick(raw, &tick, &steamid, &events)?;
    // Drop a voided pre-match round and everything before it.
    let cut: Vec<usize> = (0..raw.len)
        .filter(|&i| first.is_none_or(|f| tick[i] >= f))
        .collect();
    let mut kept = HashMap::new();
    for (name, list) in events {
        let ticks = event_ticks(&list)?;
        let list: Vec<GameEvent> = list
            .into_iter()
            .zip(ticks)
            .filter(|(_, t)| first.is_none_or(|f| *t >= f))
            .map(|(e, _)| e)
            .collect();
        kept.insert(name, list);
    }
    let round_end_ticks = match kept.get("round_end") {
        Some(list) if !list.is_empty() => event_ticks(list)?,
        _ => vec![],
    };
    let rows = playing_rows(raw, &steamid, &cut)?;
    let (ticks, missing) = ticks_table(raw, &tick, &steamid, &rows, &round_end_ticks)?;
    let events = events_table(&kept, &ticks)?;
    let meta = DemoMeta {
        ident,
        header: &parsed.header,
        played_on,
    };
    let mut demo = demo_table(raw, &tick, &steamid, &rows, &ticks, meta)?;
    demo.missing_buttons = (!missing.is_empty()).then(|| missing.join(","));
    Ok(Tables {
        ticks,
        events,
        demo,
    })
}
