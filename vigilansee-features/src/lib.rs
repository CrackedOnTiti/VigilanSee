//! Per-player feature vectors of one map, and the raw group distances between two players, for
//! the groups of the best set: habits,buy, jump, movement and inspect.
//!
//! The input is what `vigilansee-extract` writes for one demo: the ticks table (jump, movement,
//! inspect) and the fingerprint file (habits and buy, which need inputs the tables do not keep).
//! Every vector and distance follows `experiments/tick_features/run.py` and
//! `ml/ticks/features.py`; the comparison in `check/` shows how close.
//!
//! The distances come out raw, one per group in the order of the score module's `BEST_SET`. The
//! score module standardises them and turns them into a typicality. It reads no file; this crate
//! is where files are read.

pub mod distance;
pub mod error;
pub mod numpy;
pub mod read;
pub mod tick;

pub use distance::{Baseline, CheckedBaseline};
pub use error::FeatureError;
pub use tick::TickVectors;

use read::Columns;
use serde::{Deserialize, Serialize};
use std::path::Path;
use tick::TickRows;

/// The habits and buy columns of the fingerprint file, in its order (`vigilansee_extract`'s
/// `fingerprint::HABITS` then `BUY`, prefixed as `fingerprints.py` names them).
pub const FINGERPRINT_COLUMNS: [&str; 20] = [
    "habits.reload_per_min",
    "habits.inspect_per_min",
    "habits.use_per_min",
    "habits.jumps_per_min",
    "habits.crouch_per_min",
    "habits.switch_per_min",
    "habits.walk_frac",
    "habits.back_frac",
    "habits.strafe_only_frac",
    "habits.w_plus_strafe_frac",
    "habits.knife_out_frac",
    "habits.clip_at_reload",
    "buy.rank_armor",
    "buy.rank_defuser",
    "buy.rank_fire",
    "buy.rank_flash",
    "buy.rank_he",
    "buy.rank_smoke",
    "buy.first_delay_s",
    "buy.gap_s",
];

/// The columns of the ticks table the vectors read.
const TICK_COLUMNS: [&str; 11] = [
    "steamid",
    "tick",
    "round",
    "phase",
    "alive",
    "vx",
    "vy",
    "yaw",
    "btn_inspect",
    "btn_jump",
    "btn_scroll_jump",
];

/// One player's vectors on one map, without any identity.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Vectors {
    /// Values in `FINGERPRINT_COLUMNS` order, `None` where the research has NaN.
    pub habits_buy: Vec<Option<f64>>,
    pub tick: TickVectors,
}

/// One player of one map.
#[derive(Debug, Clone, PartialEq)]
pub struct PlayerVectors {
    /// SteamID64 as text, as the files hold it. Callers hash it before storing anything.
    pub steamid: String,
    /// In-game name at the player's last roster sample.
    pub name: Option<String>,
    pub vectors: Vectors,
}

/// Every player of one map: the fingerprint's roster players that have rows in the ticks table
/// (`_map_rows` in `run.py`), in roster order.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct MapVectors {
    pub players: Vec<PlayerVectors>,
}

/// The map name of a demo table (`demo[-pN].parquet`, column `map`), if it has one.
pub fn read_map_name(path: &Path) -> Result<Option<String>, FeatureError> {
    let c = Columns::read(path, &["map"])?;
    Ok(c.texts("map")?.into_iter().flatten().next())
}

/// The ticks table's columns for `tick::tick_vectors`.
pub fn read_ticks(path: &Path) -> Result<TickRows, FeatureError> {
    let c = Columns::read(path, &TICK_COLUMNS)?;
    Ok(TickRows {
        steamid: c.required_texts("steamid")?,
        tick: c.ints("tick")?,
        round: c.ints("round")?,
        phase: c.required_texts("phase")?,
        alive: c.bools("alive")?,
        vx: c.floats("vx")?,
        vy: c.floats("vy")?,
        yaw: c.floats("yaw")?,
        btn_inspect: c.bools("btn_inspect")?,
        btn_jump: c.bools("btn_jump")?,
        btn_scroll_jump: c.bools("btn_scroll_jump")?,
    })
}

/// One fingerprint row: SteamID, name, values in `FINGERPRINT_COLUMNS` order.
pub type FingerprintRow = (String, Option<String>, Vec<Option<f64>>);

/// The fingerprint file's rows.
pub fn read_fingerprint(path: &Path) -> Result<Vec<FingerprintRow>, FeatureError> {
    let mut names = vec!["player", "name"];
    names.extend(FINGERPRINT_COLUMNS);
    let c = Columns::read(path, &names)?;
    let players = c.required_texts("player")?;
    let display = c.texts("name")?;
    let mut values = vec![vec![None; FINGERPRINT_COLUMNS.len()]; c.len];
    for (k, column) in FINGERPRINT_COLUMNS.iter().enumerate() {
        for (row, v) in c.floats(column)?.into_iter().enumerate() {
            values[row][k] = (!v.is_nan()).then_some(v);
        }
    }
    Ok(players
        .into_iter()
        .zip(display)
        .zip(values)
        .map(|((p, n), v)| (p, n, v))
        .collect())
}

/// The vectors of one map from its ticks table and fingerprint file.
pub fn map_vectors(ticks: &Path, fingerprint: &Path) -> Result<MapVectors, FeatureError> {
    let mut tick = tick::tick_vectors(&read_ticks(ticks)?);
    let players = read_fingerprint(fingerprint)?
        .into_iter()
        .filter_map(|(steamid, name, habits_buy)| {
            tick.remove(&steamid).map(|tick| PlayerVectors {
                steamid,
                name,
                vectors: Vectors { habits_buy, tick },
            })
        })
        .collect();
    Ok(MapVectors { players })
}

/// Raw distances of the four groups between two players, in the order of the score module's
/// `BEST_SET` (habits,buy, jump, movement, inspect). `None` where a group is undefined.
pub fn group_distances(a: &Vectors, b: &Vectors, baseline: &CheckedBaseline) -> [Option<f64>; 4] {
    [
        Some(baseline.distance(&a.habits_buy, &b.habits_buy)),
        distance::js(&a.tick.jump, &b.tick.jump),
        distance::movement(&a.tick.movement, &b.tick.movement, tick::N_STATES),
        distance::js(&a.tick.inspect, &b.tick.inspect),
    ]
}
