//! vigilansee-features-check <extraction folder> --baseline <baseline.json> --out <folder>
//!
//! For the comparison with the Python reference (`check/compare.py`): reads every map of an
//! extraction folder (`<match>/<map_game>/{ticks,fingerprint}[-pN].parquet`), then writes
//! `<out>/vectors.jsonl` (one line per player: jump, movement and inspect counts, habits,buy values)
//! and `<out>/distances.csv` (the four raw group distances of every pair of players, floats in
//! their shortest round-trip form, empty when undefined). SteamIDs appear in both files: they stay
//! in the local output folder. Exit code 0 on success, 1 on any error, 2 on bad arguments.

use std::fmt::Write as _;
use std::io::Write as _;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use vigilansee_features::{Baseline, PlayerVectors, group_distances, map_vectors};

const USAGE: &str =
    "usage: vigilansee-features-check <extraction folder> --baseline <json> --out <folder>";

fn find(dir: &Path, found: &mut Vec<PathBuf>) -> std::io::Result<()> {
    for entry in std::fs::read_dir(dir)? {
        let path = entry?.path();
        if path.is_dir() {
            find(&path, found)?;
        } else if path
            .file_name()
            .and_then(|n| n.to_str())
            .is_some_and(|n| n.starts_with("fingerprint") && n.ends_with(".parquet"))
        {
            found.push(path);
        }
    }
    Ok(())
}

fn number(x: Option<f64>) -> String {
    x.map(|v| format!("{v:?}")).unwrap_or_default()
}

fn run(root: &Path, baseline: &Path, out: &Path) -> Result<(), String> {
    let text =
        std::fs::read_to_string(baseline).map_err(|e| format!("{}: {e}", baseline.display()))?;
    let baseline: Baseline = serde_json::from_str(&text).map_err(|e| e.to_string())?;
    let baseline = baseline.check().map_err(|e| e.to_string())?;
    let mut files = vec![];
    find(root, &mut files).map_err(|e| format!("{}: {e}", root.display()))?;
    files.sort();
    let mut players: Vec<(String, PlayerVectors)> = vec![];
    for fp in files {
        let name = fp.file_name().and_then(|n| n.to_str()).unwrap_or_default();
        let suffix = name
            .trim_start_matches("fingerprint")
            .trim_end_matches(".parquet");
        let ticks = fp.with_file_name(format!("ticks{suffix}.parquet"));
        let dir = fp.parent().ok_or("no parent")?;
        let map_game = dir
            .file_name()
            .and_then(|n| n.to_str())
            .ok_or("bad folder")?;
        let match_folder = dir
            .parent()
            .and_then(|p| p.file_name())
            .and_then(|n| n.to_str())
            .ok_or("bad folder")?;
        let key = format!("{match_folder}__{map_game}{suffix}");
        let map = map_vectors(&ticks, &fp).map_err(|e| e.to_string())?;
        players.extend(map.players.into_iter().map(|p| (key.clone(), p)));
    }
    std::fs::create_dir_all(out).map_err(|e| format!("{}: {e}", out.display()))?;
    let mut vectors = String::new();
    for (map, p) in &players {
        let line = serde_json::json!({
            "map": map, "player": p.steamid, "jump": p.vectors.tick.jump,
            "movement": p.vectors.tick.movement, "inspect": p.vectors.tick.inspect,
            "habits_buy": p.vectors.habits_buy,
        });
        let _ = writeln!(vectors, "{line}");
    }
    std::fs::write(out.join("vectors.jsonl"), vectors).map_err(|e| e.to_string())?;
    let path = out.join("distances.csv");
    let file = std::fs::File::create(&path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut w = std::io::BufWriter::new(file);
    let header = "map_a,player_a,map_b,player_b,habits_buy,jump,movement,inspect";
    writeln!(w, "{header}").map_err(|e| e.to_string())?;
    for i in 0..players.len() {
        for j in i + 1..players.len() {
            let (ma, a) = &players[i];
            let (mb, b) = &players[j];
            let d = group_distances(&a.vectors, &b.vectors, &baseline);
            writeln!(
                w,
                "{ma},{},{mb},{},{},{},{},{}",
                a.steamid,
                b.steamid,
                number(d[0]),
                number(d[1]),
                number(d[2]),
                number(d[3])
            )
            .map_err(|e| e.to_string())?;
        }
    }
    w.flush().map_err(|e| e.to_string())?;
    println!(
        "{} players, {} pairs",
        players.len(),
        players.len() * players.len().saturating_sub(1) / 2
    );
    Ok(())
}

fn main() -> ExitCode {
    let mut args = std::env::args().skip(1);
    let (mut root, mut baseline, mut out) = (None, None, None);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--baseline" => baseline = args.next().map(PathBuf::from),
            "--out" => out = args.next().map(PathBuf::from),
            _ if root.is_none() && !arg.starts_with("--") => root = Some(PathBuf::from(arg)),
            _ => {
                eprintln!("{USAGE}");
                return ExitCode::from(2);
            }
        }
    }
    let (Some(root), Some(baseline), Some(out)) = (root, baseline, out) else {
        eprintln!("{USAGE}");
        return ExitCode::from(2);
    };
    match run(&root, &baseline, &out) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("{e}");
            ExitCode::FAILURE
        }
    }
}
