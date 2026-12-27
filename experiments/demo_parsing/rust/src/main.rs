//! Usage: vsdem <stage> <demo.dem> [--dump FILE] [--every K]
//!
//! Stages:
//!   check     the 16-byte file header and the FileHeader frame only
//!   frames    every frame read and decompressed, frames counted by type (no packet decoding)
//!   messages  frames, plus every packet's messages counted by type
//!   precheck  intake check: header, frame sizes and claimed decompressed sizes, nothing decompressed
//!   events    stage 2: every game event decoded (`--dump` writes them as JSON lines)
//!   entities  stage 3: every entity update decoded; player rows per tick (`--dump`: every Kth tick, default 1000)
//!
//! Prints one JSON line with the counts, the wall time, CPU time and peak RSS of the process.

use std::io::Write;
use std::time::Instant;

use serde_json::{Map, Value, json};
use vsdem::events::Val;
use vsdem::frames::COMMAND_NAMES;
use vsdem::{Limits, events, stats};

fn rusage() -> (f64, i64) {
    // getrusage without a libc dependency: read /proc/self.
    let stat = std::fs::read_to_string("/proc/self/stat").unwrap_or_default();
    let fields: Vec<&str> = stat
        .rsplit(')')
        .next()
        .unwrap_or("")
        .split_whitespace()
        .collect();
    let ticks = |i: usize| {
        fields
            .get(i)
            .and_then(|v| v.parse::<f64>().ok())
            .unwrap_or(0.0)
    };
    // utime and stime are fields 14 and 15 of the stat line (11 and 12 after the name).
    let cpu = (ticks(11) + ticks(12)) / 100.0;
    let status = std::fs::read_to_string("/proc/self/status").unwrap_or_default();
    let hwm = status
        .lines()
        .find(|l| l.starts_with("VmHWM:"))
        .and_then(|l| l.split_whitespace().nth(1))
        .and_then(|v| v.parse().ok())
        .unwrap_or(0);
    (cpu, hwm)
}

fn val_json(v: &Val) -> Value {
    match v {
        Val::Str(s) => json!(s),
        Val::Float(f) => json!(f),
        Val::Int(i) => json!(i),
        Val::Bool(b) => json!(b),
        Val::U64(u) => json!(u.to_string()),
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.len() < 3 {
        eprintln!(
            "usage: vsdem <check|precheck|frames|messages|events|entities> <demo.dem> [--dump FILE] [--every K]"
        );
        std::process::exit(2);
    }
    let (stage, path) = (args[1].as_str(), &args[2]);
    let dump = args
        .iter()
        .position(|a| a == "--dump")
        .and_then(|i| args.get(i + 1));
    let every: i32 = args
        .iter()
        .position(|a| a == "--every")
        .and_then(|i| args.get(i + 1))
        .and_then(|v| v.parse().ok())
        .unwrap_or(1000)
        .max(1);
    let start = Instant::now();
    let bytes = match std::fs::read(path) {
        Ok(b) => b,
        Err(e) => {
            eprintln!("cannot read {path}: {e}");
            std::process::exit(2);
        }
    };
    let read_s = start.elapsed().as_secs_f64();
    let limits = Limits::default();
    let t = Instant::now();
    let result: vsdem::Result<Value> = match stage {
        "precheck" => stats::precheck(&bytes, &limits).map(|p| {
            json!({"frames": p.frames, "stored_bytes": p.stored_bytes, "claimed_decompressed": p.claimed_decompressed,
                   "largest_claimed": p.largest_claimed, "saw_stop": p.saw_stop})
        }),
        "check" => stats::header_only(&bytes, &limits).map(|h| json!({"map": h.map_name, "patch": h.patch_version, "build": h.build_num})),
        "frames" | "messages" => stats::frame_stats(&bytes, &limits, stage == "messages").map(|s| {
            let frames: Map<String, Value> = s.frames.iter().map(|(k, c)| {
                (COMMAND_NAMES.get(*k as usize).unwrap_or(&"?").to_string(), json!({"n": c.n, "stored": c.stored_bytes, "bytes": c.bytes}))
            }).collect();
            let messages: Map<String, Value> = s.messages.iter().map(|(k, c)| (k.to_string(), json!({"n": c.n, "bytes": c.bytes}))).collect();
            json!({
                "map": s.header.map_name, "patch": s.header.patch_version, "build": s.header.build_num,
                "playback_ticks": s.header.playback_ticks, "playback_frames": s.header.playback_frames,
                "last_tick": s.last_tick, "largest_frame": s.largest_frame,
                "largest_decompressed": s.largest_decompressed, "total_decompressed": s.total_decompressed,
                "frames": frames, "messages": messages,
                "n_frames": s.frames.values().map(|c| c.n).sum::<u64>(),
                "n_messages": s.messages.values().map(|c| c.n).sum::<u64>(),
            })
        }),
        "events" => events::parse_events(&bytes, &limits, |_| dump.is_some()).map(|(evs, counts)| {
            if let Some(file) = dump {
                let mut w = std::io::BufWriter::new(std::fs::File::create(file).expect("dump file"));
                for e in &evs {
                    let keys: Map<String, Value> = e.keys.iter().map(|(k, v)| (k.clone(), val_json(v))).collect();
                    writeln!(w, "{}", json!({"name": e.name, "tick": e.tick, "keys": keys})).unwrap();
                }
            }
            json!({"n_events": counts.values().sum::<u64>(), "counts": counts})
        }),
        "entities" => {
            let mut ep = vsdem::entities::EntityParser::default();
            ep.parse(&bytes, &limits, true).map(|()| {
                let r = &ep.rows;
                if let Some(file) = dump {
                    // Every Kth tick, for the comparison with demoparser2. Holds SteamIDs: data/ only.
                    let opt = |v: i32| (v != vsdem::entities::MISSING).then_some(v);
                    let mut w = std::io::BufWriter::new(std::fs::File::create(file).expect("dump file"));
                    for i in (0..r.tick.len()).filter(|&i| r.tick[i] % every == 0) {
                        writeln!(w, "{}", json!({"tick": r.tick[i], "steamid": r.steamid[i].to_string(),
                            "X": r.x[i], "Y": r.y[i], "Z": r.z[i], "pitch": r.pitch[i], "yaw": r.yaw[i],
                            "health": opt(r.health[i]), "team_num": opt(r.team[i])})).unwrap();
                    }
                }
                let s = &ep.stats;
                json!({"rows": r.tick.len(), "packet_entities": s.packet_entities, "creates": s.creates,
                       "updates": s.updates, "deletes": s.deletes, "fields_decoded": s.fields_decoded,
                       "classes": s.classes, "serializers": s.serializers})
            })
        }
        other => {
            eprintln!("unknown stage {other}");
            std::process::exit(2);
        }
    };
    let parse_s = t.elapsed().as_secs_f64();
    let (cpu_s, maxrss_kb) = rusage();
    let mut out = json!({"tool": "vsdem", "stage": stage, "demo": path, "read_s": read_s, "parse_s": parse_s,
                         "wall_s": start.elapsed().as_secs_f64(), "cpu_s": cpu_s, "maxrss_kb": maxrss_kb});
    match result {
        Ok(v) => {
            out["result"] = v;
            println!("{out}");
        }
        Err(e) => {
            out["error"] = json!(e.to_string());
            println!("{out}");
            std::process::exit(1);
        }
    }
}
