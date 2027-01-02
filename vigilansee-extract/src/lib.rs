//! Demo -> tick-level Parquet tables (`ticks`, `events`, `demo`), following `ml/ticks/SCHEMA.md`.
//!
//! A Rust port of `ml/ticks/extract_ticks.py` on demoparser's parser crate. Same request, same
//! transformation, same tables. From the same parse it also writes each player's habits and buy
//! values ([`fingerprint`]). [`extract`] is the whole job for one demo: a path in, four files out, or
//! an [`ExtractError`]. It never panics on a bad demo: demoparser's errors and panics become
//! errors. A stack overflow inside demoparser still aborts the process, so run one extraction per
//! process when the input is untrusted.

pub mod error;
pub mod fingerprint;
pub mod frame;
pub mod ident;
pub mod parse;
pub mod transform;
pub mod write;

pub use error::ExtractError;
pub use ident::DemoId;

use error::io;
use memmap2::Mmap;
use std::fs::File;
use std::path::Path;

/// The three tables, in write order (`schema.TABLES`).
pub const TABLES: [&str; 3] = ["ticks", "events", "demo"];
/// The habits and buy vectors, written next to the tables (`fingerprint`).
pub const FINGERPRINT: &str = "fingerprint";

/// What one extraction produced.
#[derive(Debug, Clone, PartialEq)]
pub struct Summary {
    pub ident: DemoId,
    pub tick_rows: usize,
    pub event_rows: usize,
    pub player_rows: usize,
    /// Buttons with no source in this demo (stored as all false), comma-separated.
    pub missing_buttons: Option<String>,
}

/// Parse, transform, validate and write the three tables of one demo under `out`
/// (`<out>/<match>/<map_game>/{ticks,events,demo}[-pN].parquet`), and its habits and buy
/// vectors next to them (`fingerprint[-pN].parquet`), from the same parse.
///
/// The files are written in a staging folder first and moved in place at the end, so a folder
/// `.writing-<part>` left behind marks an interrupted extraction, as in the Python version.
pub fn extract(demo: &Path, out: &Path) -> Result<Summary, ExtractError> {
    ident::check_not_held_out(demo)?;
    let id = DemoId::of(demo)?;
    let played_on = ident::played_on(demo)?;
    let file = File::open(demo).map_err(io(demo))?;
    // SAFETY: the map is only read. The demo must not be truncated while it is parsed (a shrinking
    // file would raise SIGBUS); the Python binding maps the file the same way.
    let bytes = unsafe { Mmap::map(&file) }.map_err(io(demo))?;
    let parsed = parse::parse(&bytes)?;
    drop(bytes);
    let tables = transform::transform(&parsed, id.clone(), Some(played_on))?;
    let fingerprint = fingerprint::fingerprint(&parsed.ticks, &parsed.pickups)?;
    drop(parsed);
    let summary = Summary {
        ident: id.clone(),
        tick_rows: tables.ticks.len(),
        event_rows: tables.events.len(),
        player_rows: tables.demo.players.len(),
        missing_buttons: tables.demo.missing_buttons.clone(),
    };
    // Validate every table before the first write.
    let mut batches = write::batches(&tables)?;
    drop(tables);
    batches.push((FINGERPRINT, write::fingerprint_batch(&fingerprint)?));
    let staging = id.staging_dir(out);
    std::fs::create_dir_all(&staging).map_err(io(&staging))?;
    for (name, batch) in &batches {
        write::write_parquet(batch, name, &staging.join(format!("{name}.tmp")))?;
    }
    for (name, _) in &batches {
        let (from, to) = (
            staging.join(format!("{name}.tmp")),
            id.output_path(out, name),
        );
        std::fs::rename(&from, &to).map_err(io(&to))?;
    }
    std::fs::remove_dir(&staging).map_err(io(&staging))?;
    Ok(summary)
}

/// True when the three tables and the fingerprint of this demo exist and no staging folder marks
/// them incomplete.
pub fn is_complete(id: &DemoId, out: &Path) -> bool {
    !id.staging_dir(out).exists()
        && TABLES
            .iter()
            .chain(&[FINGERPRINT])
            .all(|t| id.output_path(out, t).is_file())
}
