//! The thin demoparser layer: the same request as `ml/ticks/extract_ticks.py::parse_demo`, made on
//! demoparser's parser crate. Three calls, as in Python: the per-tick props, the game events, the
//! header. Both full parses run single-threaded. Nothing is transformed here.
//!
//! The same two parses also carry what the fingerprint needs (`fingerprint::EXTRA_PROPS` and the
//! `item_pickup` event). The tables never read them.

use crate::error::ExtractError;
use crate::fingerprint;
use crate::frame::{Col, Strs};
use ahash::AHashMap;
use parser::first_pass::parser_settings::{FirstPassParser, ParserInputs, rm_user_friendly_names};
use parser::parse_demo::{DemoOutput, Parser, ParsingMode};
use parser::second_pass::game_events::GameEvent;
use parser::second_pass::parser_settings::create_huffman_lookup_table;
use parser::second_pass::variants::{VarVec, Variant};
use std::collections::HashMap;
use std::panic::{AssertUnwindSafe, catch_unwind};

/// `VERIFIED_PROPS` of transform.py: demoparser must return every one of them.
pub const VERIFIED_PROPS: [&str; 28] = [
    "X",
    "Y",
    "Z",
    "velocity_X",
    "velocity_Y",
    "velocity_Z",
    "pitch",
    "yaw",
    "FORWARD",
    "BACK",
    "LEFT",
    "RIGHT",
    "RELOAD",
    "INSPECT",
    "USE",
    "FIRE",
    "RIGHTCLICK",
    "is_walking",
    "is_airborne",
    "ducked",
    "is_alive",
    "is_freeze_period",
    "is_warmup_period",
    "active_weapon_name",
    "active_weapon_ammo",
    "total_rounds_played",
    "team_num",
    "team_clan_name",
];
/// `OPTIONAL_PROPS` of transform.py: used when present.
pub const OPTIONAL_PROPS: [&str; 3] = ["buttons", "usercmd_buttonstate_1", "usercmd_buttonstate_3"];
/// The keys of `GAME_EVENTS` of transform.py, then `MATCH_START`.
pub const EVENTS: [&str; 14] = [
    "round_start",
    "round_freeze_end",
    "round_end",
    "weapon_fire",
    "player_hurt",
    "player_death",
    "bomb_beginplant",
    "bomb_planted",
    "bomb_begindefuse",
    "bomb_defused",
    "bomb_exploded",
    "bomb_dropped",
    "bomb_pickup",
    "round_announce_match_start",
];

/// Per-tick columns by name (the names demoparser2's `parse_ticks` gives, `tick`, `steamid` and
/// `name` included), all of the same length.
#[derive(Debug, Default, Clone)]
pub struct RawTicks {
    pub len: usize,
    pub cols: HashMap<String, Col>,
}

impl RawTicks {
    pub fn col(&self, name: &str) -> Result<&Col, ExtractError> {
        self.cols
            .get(name)
            .ok_or_else(|| ExtractError::MissingProps(vec![name.to_string()]))
    }
}

/// Everything parsed from one demo.
pub struct Parsed {
    pub ticks: RawTicks,
    /// Game events by name, in demoparser's order, for the names that occurred.
    pub events: HashMap<String, Vec<GameEvent>>,
    pub header: HashMap<String, String>,
    /// `item_pickup` events, for the fingerprint only. They are kept out of `events` so the tables
    /// see exactly the request of `extract_ticks.py`.
    pub pickups: Vec<GameEvent>,
}

fn settings<'a>(
    huf: &'a Vec<(u8, u8)>,
    props: &[String],
    events: &[String],
) -> Result<ParserInputs<'a>, ExtractError> {
    let real =
        rm_user_friendly_names(&props.to_vec()).map_err(|e| ExtractError::Parse(e.to_string()))?;
    let mut real_name_to_og_name = AHashMap::default();
    for (r, og) in real.iter().zip(props) {
        real_name_to_og_name.insert(r.clone(), og.clone());
    }
    Ok(ParserInputs {
        real_name_to_og_name,
        wanted_players: vec![],
        wanted_player_props: real,
        wanted_other_props: vec![],
        wanted_events: events.to_vec(),
        wanted_prop_states: AHashMap::default(),
        parse_ents: true,
        wanted_ticks: vec![],
        parse_projectiles: false,
        parse_grenades: false,
        parse_weapons: false,
        only_header: true,
        list_props: false,
        only_convars: false,
        huffman_lookup_table: huf,
        order_by_steamid: false,
        fallback_bytes: None,
    })
}

/// Run `f`, turning a demoparser panic into `ExtractError::Panic`. A stack overflow aborts the
/// process and cannot be caught here: run the extraction in its own process (the binary does).
fn guarded<T>(f: impl FnOnce() -> Result<T, ExtractError>) -> Result<T, ExtractError> {
    match catch_unwind(AssertUnwindSafe(f)) {
        Ok(result) => result,
        Err(payload) => {
            let msg = payload
                .downcast_ref::<String>()
                .cloned()
                .or_else(|| payload.downcast_ref::<&str>().map(|s| s.to_string()))
                .unwrap_or_else(|| "non-text panic payload".to_string());
            Err(ExtractError::Panic(msg))
        }
    }
}

fn run(bytes: &[u8], inputs: ParserInputs) -> Result<DemoOutput, ExtractError> {
    let mut parser = Parser::new(inputs, ParsingMode::ForceSingleThreaded);
    parser
        .parse_demo(bytes)
        .map_err(|e| ExtractError::Parse(e.to_string()))
}

/// Parse one demo's bytes: props, events, header.
pub fn parse(bytes: &[u8]) -> Result<Parsed, ExtractError> {
    guarded(|| {
        let huf = create_huffman_lookup_table();
        let props: Vec<String> = VERIFIED_PROPS
            .iter()
            .chain(&OPTIONAL_PROPS)
            .chain(&fingerprint::EXTRA_PROPS)
            .map(|s| s.to_string())
            .collect();
        let ticks = ticks_from(run(bytes, settings(&huf, &props, &[])?)?)?;
        // demoparser silently drops a prop it doesn't know instead of raising: check what came back.
        let absent: Vec<String> = VERIFIED_PROPS
            .iter()
            .chain(&fingerprint::EXTRA_PROPS)
            .filter(|p| !ticks.cols.contains_key(**p))
            .map(|p| p.to_string())
            .collect();
        if !absent.is_empty() {
            return Err(ExtractError::MissingProps(absent));
        }
        let names: Vec<String> = EVENTS
            .iter()
            .chain(&[fingerprint::PICKUP])
            .map(|s| s.to_string())
            .collect();
        let out = run(bytes, settings(&huf, &[], &names)?)?;
        let mut events: HashMap<String, Vec<GameEvent>> = HashMap::new();
        for event in out.game_events {
            events.entry(event.name.clone()).or_default().push(event);
        }
        let pickups = events.remove(fingerprint::PICKUP).unwrap_or_default();
        let header_settings = settings(&huf, &[], &[])?;
        let header = FirstPassParser::new(&header_settings)
            .parse_header_only(bytes)
            .map_err(|e| ExtractError::Parse(e.to_string()))?;
        Ok(Parsed {
            ticks,
            events,
            header: header.into_iter().collect(),
            pickups,
        })
    })
}

/// demoparser's columns, named as the Python binding names them. A column without data is absent,
/// as in the binding. List-valued props are not requested and are skipped.
fn ticks_from(out: DemoOutput) -> Result<RawTicks, ExtractError> {
    let DemoOutput {
        mut df,
        prop_controller,
        ..
    } = out;
    let mut cols = HashMap::new();
    for info in prop_controller.prop_infos {
        let Some(column) = df.remove(&info.id) else {
            continue;
        };
        let col = match column.data {
            Some(VarVec::Bool(v)) => Col::Bool(v),
            Some(VarVec::U32(v)) => Col::U32(v),
            Some(VarVec::I32(v)) => Col::I32(v),
            Some(VarVec::U64(v)) => Col::U64(v),
            Some(VarVec::F32(v)) => Col::F32(v),
            Some(VarVec::String(v)) => Col::Str(Strs::from_options(v)),
            _ => continue,
        };
        cols.insert(info.prop_friendly_name, col);
    }
    let lens: Vec<usize> = cols.values().map(Col::len).collect();
    let len = lens.iter().copied().max().unwrap_or(0);
    if lens.iter().any(|&l| l != len) {
        return Err(ExtractError::Parse(
            "per-tick columns of different lengths".into(),
        ));
    }
    Ok(RawTicks { len, cols })
}

/// One game event's field as a column over its events, typed as the Python binding types it
/// (`find_type_of_vals`): the variant of the first non-null value; values of another variant are
/// null. `None` when no event has the field.
pub fn event_column(events: &[GameEvent], field: &str) -> Option<Col> {
    fn field_value<'e>(e: &'e GameEvent, field: &str) -> Option<&'e Variant> {
        e.fields
            .iter()
            .find(|f| f.name == field)
            .and_then(|f| f.data.as_ref())
    }
    if !events
        .iter()
        .any(|e| e.fields.iter().any(|f| f.name == field))
    {
        return None;
    }
    let first = events.iter().find_map(|e| field_value(e, field));
    macro_rules! typed {
        ($variant:ident, $col:ident) => {
            Col::$col(
                events
                    .iter()
                    .map(|e| match field_value(e, field) {
                        Some(Variant::$variant(x)) => Some(x.clone()),
                        _ => None,
                    })
                    .collect(),
            )
        };
    }
    Some(match first {
        Some(Variant::Bool(_)) => typed!(Bool, Bool),
        Some(Variant::U32(_)) => typed!(U32, U32),
        Some(Variant::I32(_)) => typed!(I32, I32),
        Some(Variant::U64(_)) => typed!(U64, U64),
        Some(Variant::F32(_)) => typed!(F32, F32),
        Some(Variant::String(_)) => {
            Col::Str(Strs::from_options(events.iter().map(
                |e| match field_value(e, field) {
                    Some(Variant::String(s)) => Some(s.clone()),
                    _ => None,
                },
            )))
        }
        // An all-null field is an Int32 series of nulls in the binding. List fields are not used.
        _ => Col::I32(vec![None; events.len()]),
    })
}
