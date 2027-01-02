//! vigilansee-extract <demo.dem | folder> [--out data/ticks] [--force]
//!
//! Writes <out>/<match_folder>/<map_game>/{ticks,events,demo,fingerprint}[-pN].parquet for each
//! demo, one demo at a time, as `ml/ticks/extract_ticks.py` does with one worker. A folder is searched recursively
//! for `.dem` files. Complete demos are skipped unless --force. Duplicate output paths stop the
//! batch before parsing. Exit code 0 when every demo was extracted, 1 when any failed, 2 on bad
//! arguments.

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::time::Instant;
use vigilansee_extract::{DemoId, extract, is_complete};

const USAGE: &str = "usage: vigilansee-extract <demo.dem | folder> [--out data/ticks] [--force]";

struct Args {
    target: PathBuf,
    out: PathBuf,
    force: bool,
}

fn parse_args(mut args: impl Iterator<Item = String>) -> Result<Args, String> {
    let (mut target, mut out, mut force) = (None, PathBuf::from("data/ticks"), false);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--out" => {
                out = args
                    .next()
                    .map(PathBuf::from)
                    .ok_or("--out needs a folder")?
            }
            "--force" => force = true,
            "-h" | "--help" => return Err(String::new()),
            flag if flag.starts_with("--") => return Err(format!("unknown option {flag}")),
            _ if target.is_some() => return Err("only one target".into()),
            _ => target = Some(PathBuf::from(arg)),
        }
    }
    Ok(Args {
        target: target.ok_or("missing target")?,
        out,
        force,
    })
}

fn find_demos(dir: &Path, found: &mut Vec<PathBuf>) -> std::io::Result<()> {
    for entry in std::fs::read_dir(dir)? {
        let path = entry?.path();
        if path.is_dir() {
            find_demos(&path, found)?;
        } else if path.extension().is_some_and(|e| e == "dem") {
            found.push(path);
        }
    }
    Ok(())
}

/// `demos_to_process`: pending demos sorted by (output folder, part); duplicates are an error.
fn demos_to_process(args: &Args) -> Result<Vec<PathBuf>, String> {
    let mut demos = vec![];
    if args.target.extension().is_some_and(|e| e == "dem") {
        demos.push(args.target.clone());
    } else {
        find_demos(&args.target, &mut demos)
            .map_err(|e| format!("{}: {e}", args.target.display()))?;
    }
    let mut sources: BTreeMap<(PathBuf, i8), PathBuf> = BTreeMap::new();
    let mut pending = vec![];
    for demo in demos {
        let id = DemoId::of(&demo).map_err(|e| e.to_string())?;
        let key = (id.output_dir(&args.out), id.part);
        if let Some(other) = sources.get(&key) {
            return Err(format!(
                "duplicate output for {} and {}: {}",
                other.display(),
                demo.display(),
                key.0.display()
            ));
        }
        if args.force || !is_complete(&id, &args.out) {
            pending.push(key.clone());
        }
        sources.insert(key, demo);
    }
    pending.sort();
    Ok(pending
        .into_iter()
        .filter_map(|k| sources.remove(&k))
        .collect())
}

fn main() -> ExitCode {
    let args = match parse_args(std::env::args().skip(1)) {
        Ok(args) => args,
        Err(msg) => {
            if !msg.is_empty() {
                eprintln!("{msg}");
            }
            eprintln!("{USAGE}");
            return ExitCode::from(2);
        }
    };
    let demos = match demos_to_process(&args) {
        Ok(demos) => demos,
        Err(msg) => {
            eprintln!("{msg}");
            return ExitCode::from(2);
        }
    };
    println!("{} demo(s) to process, one at a time", demos.len());
    let mut failed = 0;
    for demo in &demos {
        let start = Instant::now();
        let name = demo
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_default();
        match extract(demo, &args.out) {
            Ok(s) => {
                let note = s
                    .missing_buttons
                    .map(|m| format!(", no source for buttons: {m}"))
                    .unwrap_or_default();
                println!(
                    "{name}: {} tick rows, {} events, {} players{note}, {:.0}s",
                    s.tick_rows,
                    s.event_rows,
                    s.player_rows,
                    start.elapsed().as_secs_f64()
                );
            }
            Err(e) => {
                failed += 1;
                eprintln!("{name}: failed: {e}");
            }
        }
    }
    if failed > 0 {
        ExitCode::from(1)
    } else {
        ExitCode::SUCCESS
    }
}
