//! demoparser's Rust core (v0.42.2) called directly, with the same settings as the Python binding.
//!
//! Usage: dp2_direct <demo.dem> <request> [normal|st|mt] [requests.json]
//!
//! Requests (lists from requests.json; `mt_check` prints demoparser's threading choice per set):
//!   header        the header only (first pass, like `parse_header`)
//!   events_today  today's 14 events, like `parse_events(names)`
//!   events_all    every event, like `parse_events(["all"])`
//!   minimal | today_ticks | wide   `parse_ticks(props)`
//!   props:N       the first N props of `wide`
//!   today         today_ticks then events_today: two full parses, as extract_ticks.py does
//!   today_onepass today_ticks and events_today in one parse
//!   compare_modes  today_ticks single- then multi-threaded: differing cells per column
//!   today_no_ducked | ducked_only   today_ticks without `ducked`, or `ducked` alone
//!
//! Prints one JSON line: wall time per call, rows, events, columns, CPU time and peak RSS of the
//! process. Nothing is converted to Arrow or pandas: this is the parse alone.

use ahash::AHashMap;
use memmap2::Mmap;
use parser::first_pass::parser_settings::{
    check_multithreadability, rm_user_friendly_names, FirstPassParser, ParserInputs,
};
use parser::parse_demo::{Parser, ParsingMode};
use parser::second_pass::parser_settings::create_huffman_lookup_table;
use parser::second_pass::variants::{PropColumn, VarVec};
use serde_json::{json, Value};
use std::collections::hash_map::DefaultHasher;
use std::fs::File;
use std::hash::{Hash, Hasher};
use std::time::Instant;

fn inputs<'a>(
    huf: &'a Vec<(u8, u8)>,
    props: &[String],
    events: &[String],
    parse_ents: bool,
) -> ParserInputs<'a> {
    let real = rm_user_friendly_names(&props.to_vec()).expect("prop names");
    let mut real_name_to_og_name = AHashMap::default();
    for (r, og) in real.iter().zip(props) {
        real_name_to_og_name.insert(r.clone(), og.clone());
    }
    ParserInputs {
        real_name_to_og_name,
        wanted_players: vec![],
        wanted_player_props: real,
        wanted_other_props: vec![],
        wanted_events: events.to_vec(),
        wanted_prop_states: AHashMap::default(),
        parse_ents,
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
    }
}

fn column_len(col: &PropColumn) -> usize {
    match &col.data {
        Some(VarVec::U32(v)) => v.len(),
        Some(VarVec::Bool(v)) => v.len(),
        Some(VarVec::U64(v)) => v.len(),
        Some(VarVec::F32(v)) => v.len(),
        Some(VarVec::I32(v)) => v.len(),
        Some(VarVec::String(v)) => v.len(),
        Some(VarVec::StringVec(v)) => v.len(),
        Some(VarVec::U64Vec(v)) => v.len(),
        Some(VarVec::U32Vec(v)) => v.len(),
        Some(VarVec::XYVec(v)) => v.len(),
        Some(VarVec::XYZVec(v)) => v.len(),
        Some(VarVec::Stickers(v)) => v.len(),
        Some(VarVec::InputHistory(v)) => v.len(),
        Some(VarVec::UserCmdSubtickMoves(v)) => v.len(),
        None => 0,
    }
}

/// One full parse. Returns (seconds, rows, columns, events, per-column checksums).
fn run(
    bytes: &[u8],
    settings: ParserInputs,
    mode: ParsingMode,
) -> (f64, usize, usize, usize, Value) {
    let mut parser = Parser::new(settings, mode);
    let t = Instant::now();
    let out = parser.parse_demo(bytes).expect("parse");
    let secs = t.elapsed().as_secs_f64();
    let rows = out.df.values().map(column_len).max().unwrap_or(0);
    let cols = out.df.values().filter(|c| c.data.is_some()).count();
    // A checksum per column (Debug text of every value, f32 printed exactly). Off unless
    // DP2_CHECKSUMS is set: it costs about a third of a parse and is not part of parsing.
    let mut sums = serde_json::Map::new();
    let checksums = std::env::var("DP2_CHECKSUMS").is_ok();
    for info in out.prop_controller.prop_infos.iter().filter(|_| checksums) {
        if let Some(col) = out.df.get(&info.id) {
            let mut h = DefaultHasher::new();
            format!("{:?}", col.data).hash(&mut h);
            sums.insert(
                info.prop_friendly_name.clone(),
                json!(format!("{:016x}", h.finish())),
            );
        }
    }
    (secs, rows, cols, out.game_events.len(), Value::Object(sums))
}

/// The value of row `i` of a column as text (exact Debug form), for the mode comparison.
fn cell(col: &PropColumn, i: usize) -> String {
    macro_rules! at {
        ($v:expr) => {
            $v.get(i).map(|x| format!("{x:?}")).unwrap_or_default()
        };
    }
    match &col.data {
        Some(VarVec::U32(v)) => at!(v),
        Some(VarVec::Bool(v)) => at!(v),
        Some(VarVec::U64(v)) => at!(v),
        Some(VarVec::F32(v)) => at!(v),
        Some(VarVec::I32(v)) => at!(v),
        Some(VarVec::String(v)) => at!(v),
        Some(VarVec::StringVec(v)) => at!(v),
        Some(VarVec::U64Vec(v)) => at!(v),
        Some(VarVec::U32Vec(v)) => at!(v),
        Some(VarVec::XYVec(v)) => at!(v),
        Some(VarVec::XYZVec(v)) => at!(v),
        _ => String::new(),
    }
}

/// Parse twice, single-threaded then forced multi-threaded, and count the cells that differ per
/// column, matching rows on (tick, steamid).
fn compare_modes(bytes: &[u8], huf: &Vec<(u8, u8)>, props: &[String]) -> Value {
    let none: Vec<String> = vec![];
    let mut outs = vec![];
    for mode in [
        ParsingMode::ForceSingleThreaded,
        ParsingMode::ForceMultiThreaded,
    ] {
        let mut parser = Parser::new(inputs(huf, props, &none, true), mode);
        outs.push(parser.parse_demo(bytes).expect("parse"));
    }
    let by_name = |o: &parser::parse_demo::DemoOutput| -> AHashMap<String, u32> {
        o.prop_controller
            .prop_infos
            .iter()
            .map(|p| (p.prop_friendly_name.clone(), p.id))
            .collect()
    };
    let (st, mt) = (&outs[0], &outs[1]);
    let (st_ids, mt_ids) = (by_name(st), by_name(mt));
    let key_cols = |o: &parser::parse_demo::DemoOutput, ids: &AHashMap<String, u32>| {
        (o.df[&ids["tick"]].clone(), o.df[&ids["steamid"]].clone())
    };
    let (st_tick, st_sid) = key_cols(st, &st_ids);
    let (mt_tick, mt_sid) = key_cols(mt, &mt_ids);
    let mut mt_row = AHashMap::default();
    for i in 0..column_len(&mt_tick) {
        mt_row.insert((cell(&mt_tick, i), cell(&mt_sid, i)), i);
    }
    let mut report = serde_json::Map::new();
    let st_rows = column_len(&st_tick);
    let matched: Vec<(usize, usize)> = (0..st_rows)
        .filter_map(|i| {
            mt_row
                .get(&(cell(&st_tick, i), cell(&st_sid, i)))
                .map(|&j| (i, j))
        })
        .collect();
    for (name, id) in &st_ids {
        let (Some(a), Some(b)) = (st.df.get(id), mt_ids.get(name).and_then(|j| mt.df.get(j)))
        else {
            continue;
        };
        let mut differing = 0usize;
        let mut ticks = std::collections::BTreeSet::new();
        for &(i, j) in &matched {
            if cell(a, i) != cell(b, j) {
                differing += 1;
                ticks.insert(
                    cell(&st_tick, i)
                        .trim_start_matches("Some(")
                        .trim_end_matches(')')
                        .parse::<i64>()
                        .unwrap_or(-1),
                );
            }
        }
        report.insert(
            name.clone(),
            json!({
                "differing_rows": differing, "differing_ticks": ticks.len(),
                "first_ticks": ticks.iter().take(12).collect::<Vec<_>>(),
            }),
        );
    }
    json!({"st_rows": st_rows, "mt_rows": column_len(&mt_tick), "matched_rows": matched.len(), "columns": report})
}

fn list(requests: &Value, key: &str) -> Vec<String> {
    requests[key]
        .as_array()
        .unwrap_or_else(|| panic!("{key} missing from requests.json"))
        .iter()
        .map(|v| v.as_str().unwrap().to_string())
        .collect()
}

fn rusage() -> (f64, f64, i64) {
    let mut ru: libc::rusage = unsafe { std::mem::zeroed() };
    unsafe { libc::getrusage(libc::RUSAGE_SELF, &mut ru) };
    let secs = |t: libc::timeval| t.tv_sec as f64 + t.tv_usec as f64 / 1e6;
    (secs(ru.ru_utime), secs(ru.ru_stime), ru.ru_maxrss)
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.len() < 3 {
        eprintln!("usage: dp2_direct <demo.dem> <request> [normal|st|mt] [requests.json]");
        std::process::exit(2);
    }
    let (demo, request) = (&args[1], args[2].as_str());
    let mode_name = args.get(3).map(String::as_str).unwrap_or("normal");
    let mode = || match mode_name {
        "st" => ParsingMode::ForceSingleThreaded,
        "mt" => ParsingMode::ForceMultiThreaded,
        _ => ParsingMode::Normal,
    };
    let req_path = args
        .get(4)
        .cloned()
        .unwrap_or_else(|| concat!(env!("CARGO_MANIFEST_DIR"), "/../requests.json").to_string());
    let requests: Value =
        serde_json::from_str(&std::fs::read_to_string(req_path).unwrap()).unwrap();

    let start = Instant::now();
    let file = File::open(demo).expect("open demo");
    // The Python binding maps the file the same way (create_mmap).
    let mmap = unsafe { Mmap::map(&file).expect("mmap") };
    let huf = create_huffman_lookup_table();
    let open_s = start.elapsed().as_secs_f64();

    let mut calls = vec![];
    let (mut rows, mut cols, mut events) = (0, 0, 0);
    let mut checksums = serde_json::Map::new();
    let mut record = |name: &str, r: (f64, usize, usize, usize, Value)| {
        calls.push(json!({"call": name, "s": r.0}));
        if let Value::Object(m) = r.4 {
            checksums.extend(m);
        }
        rows = rows.max(r.1);
        cols = cols.max(r.2);
        events = events.max(r.3);
    };
    let none: Vec<String> = vec![];
    match request {
        "header" => {
            let settings = inputs(&huf, &none, &none, false);
            let t = Instant::now();
            let header = FirstPassParser::new(&settings)
                .parse_header_only(&mmap)
                .expect("header");
            calls.push(json!({"call": "header", "s": t.elapsed().as_secs_f64()}));
            cols = header.len();
        }
        "events_today" => record(
            "events",
            run(
                &mmap,
                inputs(&huf, &none, &list(&requests, "today_events"), true),
                mode(),
            ),
        ),
        "events_all" => record(
            "events",
            run(
                &mmap,
                inputs(&huf, &none, &["all".to_string()], true),
                mode(),
            ),
        ),
        "today" => {
            record(
                "ticks",
                run(
                    &mmap,
                    inputs(&huf, &list(&requests, "today_ticks"), &none, true),
                    mode(),
                ),
            );
            record(
                "events",
                run(
                    &mmap,
                    inputs(&huf, &none, &list(&requests, "today_events"), true),
                    mode(),
                ),
            );
        }
        "today_no_ducked" | "ducked_only" => {
            // `ducked` is the one prop of today's request in NON_MULTITHREADABLE_PROPS.
            let today = list(&requests, "today_ticks");
            let props: Vec<String> = if request == "ducked_only" {
                vec!["ducked".to_string()]
            } else {
                today.into_iter().filter(|p| p != "ducked").collect()
            };
            record(
                "ticks",
                run(&mmap, inputs(&huf, &props, &none, true), mode()),
            );
        }
        "mt_check" => {
            // demoparser's own choice of single- or multi-threaded second pass, per prop set.
            let mut sets: Vec<(String, Vec<String>)> =
                ["today_ticks", "minimal", "p2_same", "wide"]
                    .iter()
                    .map(|k| (k.to_string(), list(&requests, k)))
                    .collect();
            for n in [1, 2, 4, 8, 16, 32, 64, 128, 164] {
                sets.push((
                    format!("props:{n}"),
                    list(&requests, "wide").into_iter().take(n).collect(),
                ));
            }
            for (name, props) in sets {
                let real = rm_user_friendly_names(&props).expect("prop names");
                let blocking: Vec<&String> = props
                    .iter()
                    .zip(&real)
                    .filter(|(_, r)| !check_multithreadability(&[r.to_string()]))
                    .map(|(p, _)| p)
                    .collect();
                println!(
                    "{}",
                    json!({"request": name, "props": props.len(), "multithreaded": check_multithreadability(&real),
                           "blocking_props": blocking})
                );
            }
            return;
        }
        "compare_modes" => {
            let report = compare_modes(&mmap, &huf, &list(&requests, "today_ticks"));
            println!("{report}");
            return;
        }
        "today_onepass" => {
            // Props and events in one parse: the Rust API allows it, the Python API does not.
            let settings = inputs(
                &huf,
                &list(&requests, "today_ticks"),
                &list(&requests, "today_events"),
                true,
            );
            record("ticks+events", run(&mmap, settings, mode()));
        }
        name if name.starts_with("props:") => {
            let n: usize = name[6..].parse().expect("props:N");
            let wide = list(&requests, "wide");
            let props: Vec<String> = wide.into_iter().take(n).collect();
            record(
                "ticks",
                run(&mmap, inputs(&huf, &props, &none, true), mode()),
            );
        }
        key => record(
            "ticks",
            run(
                &mmap,
                inputs(&huf, &list(&requests, key), &none, true),
                mode(),
            ),
        ),
    }
    let (user, sys, maxrss_kb) = rusage();
    println!(
        "{}",
        json!({
            "tool": "dp2_direct", "demo": demo, "request": request, "mode": mode_name,
            "open_s": open_s, "calls": calls, "wall_s": start.elapsed().as_secs_f64(),
            "user_s": user, "sys_s": sys, "maxrss_kb": maxrss_kb,
            "rows": rows, "cols": cols, "events": events, "checksums": checksums,
        })
    );
}
