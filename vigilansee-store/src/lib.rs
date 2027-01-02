//! Storage of what the pipeline keeps about a demo: each player's feature vectors on that map, and
//! each player's score. Everything is keyed by the demo hash and the player's keyed hash, so all of
//! one demo can be found and removed ([`Storage::purge`]).
//!
//! [`Storage`] is the contract; [`SqliteStore`] is the first implementation, one file in a data
//! folder. It is a temporary stand-in: a Postgres implementation is meant to replace it behind the
//! same trait. No raw SteamID goes in: callers hash it with [`IdKey`] first.

pub mod held_out;
pub mod id;
pub mod sqlite;
pub mod status;

pub use id::{DemoHash, IdKey, PlayerId};
pub use sqlite::SqliteStore;
pub use vigilansee_features::Vectors;

use std::fmt;

/// One stored map: its demo and the map name from the demo header.
#[derive(Debug, Clone, PartialEq)]
pub struct MapRecord {
    pub demo: DemoHash,
    /// `de_dust2` and so on, as the demo table has it.
    pub map: Option<String>,
}

/// One player of one stored map.
#[derive(Debug, Clone, PartialEq)]
pub struct StoredPlayer {
    pub player: PlayerId,
    /// In-game name, for display only. It is not an identity.
    pub name: Option<String>,
    pub vectors: Vectors,
}

/// The result for one player of one demo.
#[derive(Debug, Clone, PartialEq)]
pub enum Outcome {
    /// Scored against a profile of earlier maps.
    Scored {
        /// The demos of the profile's maps, most recent first.
        profile: Vec<DemoHash>,
        /// Mean standardised distance from this map to the profile's maps.
        distance: f64,
        /// Share of the reference's genuine profile distances strictly smaller than `distance`.
        typicality: f64,
        /// What the product shows: `1 - typicality`.
        score: f64,
        /// `typicality` above the reference's cut-off.
        flagged: bool,
    },
    /// Not enough earlier maps for a profile. No score is given, never a default one.
    NoHistory { earlier_maps: usize },
}

/// One player's result for one demo, with the reference version it was computed with.
#[derive(Debug, Clone, PartialEq)]
pub struct ScoreRecord {
    pub demo: DemoHash,
    pub player: PlayerId,
    pub reference: String,
    pub outcome: Outcome,
}

/// What [`Storage::purge`] removed.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct PurgeReport {
    /// 1 when the demo was stored, 0 otherwise.
    pub demos: usize,
    pub players: usize,
    /// Scores of the purged demo.
    pub scores: usize,
    /// Rows of other demos that were computed with the purged demo in their history: scores
    /// whose profile used one of its maps, and later `no_history` rows of its players, whose
    /// `earlier_maps` counted it. They are removed too: the caller scores those demos again,
    /// which computes the count again from the history that is left.
    pub dependent_scores: usize,
    /// The demos of `dependent_scores`, in storage order.
    pub to_rescore: Vec<DemoHash>,
}

/// The storage contract.
///
/// - `put_map` is idempotent: storing a demo that is already stored changes nothing.
/// - Demos are kept in storage order; "earlier" means stored before.
/// - `put_scores` replaces every score of that demo in one transaction.
/// - `purge` removes everything that comes from one demo, including rows computed with it in
///   their history.
///
/// Implementations are safe to share between threads.
pub trait Storage: Send + Sync {
    /// Store a map's players. Returns false when the demo was already stored (nothing changes).
    fn put_map(&self, map: &MapRecord, players: &[StoredPlayer]) -> Result<bool, StoreError>;
    /// A stored map and its players, in player id order.
    fn map(&self, demo: &DemoHash) -> Result<Option<(MapRecord, Vec<StoredPlayer>)>, StoreError>;
    /// At most `limit` maps of `player` stored before `demo`, most recent first, with its vectors.
    fn earlier(
        &self,
        player: &PlayerId,
        demo: &DemoHash,
        limit: usize,
    ) -> Result<Vec<(DemoHash, Vectors)>, StoreError>;
    /// How many maps of `player` were stored before `demo`.
    fn earlier_count(&self, player: &PlayerId, demo: &DemoHash) -> Result<usize, StoreError>;
    /// Replace every score of `demo` with `scores`. Each record must be for `demo`.
    fn put_scores(&self, demo: &DemoHash, scores: &[ScoreRecord]) -> Result<(), StoreError>;
    /// The scores of a demo, in player id order.
    fn scores(&self, demo: &DemoHash) -> Result<Vec<ScoreRecord>, StoreError>;
    /// Every stored map, in storage order.
    fn demos(&self) -> Result<Vec<MapRecord>, StoreError>;
    /// Remove everything that comes from one demo.
    fn purge(&self, demo: &DemoHash) -> Result<PurgeReport, StoreError>;
}

/// Why a storage call failed.
#[derive(Debug)]
pub enum StoreError {
    /// The data folder or the database file could not be created or opened.
    Io {
        path: std::path::PathBuf,
        source: std::io::Error,
    },
    /// SQLite refused a statement.
    Sqlite(String),
    /// The database holds a value it must not (bad id, unreadable vectors, unknown schema).
    Corrupt(String),
    /// A call that breaks the contract (a score for another demo, a score before its map).
    Invalid(String),
    /// Not 64 lowercase hex digits.
    BadHash(String),
    /// The player-hash key is missing or unusable.
    IdKey(String),
}

impl fmt::Display for StoreError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io { path, source } => write!(f, "{}: {source}", path.display()),
            Self::Sqlite(m) => write!(f, "sqlite: {m}"),
            Self::Corrupt(m) => write!(f, "corrupt store: {m}"),
            Self::Invalid(m) => write!(f, "invalid call: {m}"),
            Self::BadHash(h) => write!(f, "not a hash: {h:?}"),
            Self::IdKey(m) => write!(f, "player id key: {m}"),
        }
    }
}

impl std::error::Error for StoreError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Io { source, .. } => Some(source),
            _ => None,
        }
    }
}

impl From<rusqlite::Error> for StoreError {
    fn from(e: rusqlite::Error) -> Self {
        Self::Sqlite(e.to_string())
    }
}
