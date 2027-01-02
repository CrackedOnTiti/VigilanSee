//! [`Storage`] on one SQLite file: `<data folder>/vigilansee.sqlite3`.
//!
//! Temporary: the intended database is Postgres, behind the same trait. The schema is in
//! `docs/reference/local-store.md`. The file is opened in WAL mode so that another process (the API)
//! can read while the scheduler writes.

use crate::{
    DemoHash, MapRecord, Outcome, PlayerId, PurgeReport, ScoreRecord, Storage, StoreError,
    StoredPlayer, Vectors,
};
use rusqlite::{Connection, OptionalExtension, Transaction, params};
use std::path::{Path, PathBuf};
use std::sync::{Mutex, MutexGuard};
use std::time::Duration;

/// File name inside the data folder.
pub const FILE_NAME: &str = "vigilansee.sqlite3";
/// Version of the schema below. A file with another version is refused.
pub const SCHEMA_VERSION: i64 = 1;

const SCHEMA: &str = "
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS demos (
    seq  INTEGER PRIMARY KEY AUTOINCREMENT,
    hash TEXT NOT NULL UNIQUE,
    map  TEXT
);
CREATE TABLE IF NOT EXISTS players (
    demo    TEXT NOT NULL REFERENCES demos(hash),
    player  TEXT NOT NULL,
    name    TEXT,
    vectors TEXT NOT NULL,
    PRIMARY KEY (demo, player)
);
CREATE INDEX IF NOT EXISTS players_by_player ON players(player);
CREATE TABLE IF NOT EXISTS scores (
    demo         TEXT NOT NULL REFERENCES demos(hash),
    player       TEXT NOT NULL,
    reference    TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('scored', 'no_history')),
    earlier_maps INTEGER,
    distance     REAL,
    typicality   REAL,
    score        REAL,
    flagged      INTEGER,
    PRIMARY KEY (demo, player)
);
CREATE TABLE IF NOT EXISTS score_profile (
    demo         TEXT NOT NULL,
    player       TEXT NOT NULL,
    profile_demo TEXT NOT NULL REFERENCES demos(hash),
    position     INTEGER NOT NULL,
    PRIMARY KEY (demo, player, profile_demo),
    FOREIGN KEY (demo, player) REFERENCES scores(demo, player)
);
CREATE INDEX IF NOT EXISTS score_profile_by_source ON score_profile(profile_demo);
";

/// The SQLite store. One connection behind a mutex: calls from several threads run one at a time.
pub struct SqliteStore {
    path: PathBuf,
    conn: Mutex<Connection>,
}

impl SqliteStore {
    /// Open or create `<data_dir>/vigilansee.sqlite3`, creating the folder if needed.
    pub fn open(data_dir: &Path) -> Result<Self, StoreError> {
        std::fs::create_dir_all(data_dir).map_err(|source| StoreError::Io {
            path: data_dir.to_path_buf(),
            source,
        })?;
        let path = data_dir.join(FILE_NAME);
        let conn = Connection::open(&path)?;
        Self::prepare(conn, path)
    }

    /// Open an existing store read-only (the API). Fails if the file does not exist.
    pub fn open_read_only(data_dir: &Path) -> Result<Self, StoreError> {
        let path = data_dir.join(FILE_NAME);
        let flags =
            rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY | rusqlite::OpenFlags::SQLITE_OPEN_NO_MUTEX;
        let conn = Connection::open_with_flags(&path, flags)?;
        conn.busy_timeout(Duration::from_secs(5))?;
        check_version(&conn)?;
        Ok(Self {
            path,
            conn: Mutex::new(conn),
        })
    }

    fn prepare(conn: Connection, path: PathBuf) -> Result<Self, StoreError> {
        conn.busy_timeout(Duration::from_secs(5))?;
        conn.pragma_update(None, "journal_mode", "WAL")?;
        conn.pragma_update(None, "foreign_keys", "ON")?;
        conn.execute_batch(SCHEMA)?;
        conn.execute(
            "INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', ?1)",
            params![SCHEMA_VERSION.to_string()],
        )?;
        check_version(&conn)?;
        Ok(Self {
            path,
            conn: Mutex::new(conn),
        })
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    fn lock(&self) -> Result<MutexGuard<'_, Connection>, StoreError> {
        self.conn.lock().map_err(|_| {
            StoreError::Sqlite("a previous call panicked while holding the store".into())
        })
    }
}

fn check_version(conn: &Connection) -> Result<(), StoreError> {
    let version: Option<String> = conn
        .query_row(
            "SELECT value FROM meta WHERE key = 'schema_version'",
            [],
            |r| r.get(0),
        )
        .optional()?;
    match version {
        Some(v) if v == SCHEMA_VERSION.to_string() => Ok(()),
        other => Err(StoreError::Corrupt(format!(
            "schema version {other:?}, expected {SCHEMA_VERSION}"
        ))),
    }
}

fn vectors_from(text: &str) -> Result<Vectors, StoreError> {
    serde_json::from_str(text).map_err(|e| StoreError::Corrupt(format!("vectors: {e}")))
}

fn vectors_text(v: &Vectors) -> Result<String, StoreError> {
    serde_json::to_string(v).map_err(|e| StoreError::Invalid(format!("vectors: {e}")))
}

fn seq_of(tx: &Connection, demo: &DemoHash) -> Result<Option<i64>, StoreError> {
    Ok(tx
        .query_row(
            "SELECT seq FROM demos WHERE hash = ?1",
            params![demo.as_str()],
            |r| r.get(0),
        )
        .optional()?)
}

fn delete_scores(tx: &Transaction, demo: &str) -> Result<usize, StoreError> {
    tx.execute("DELETE FROM score_profile WHERE demo = ?1", params![demo])?;
    Ok(tx.execute("DELETE FROM scores WHERE demo = ?1", params![demo])?)
}

impl Storage for SqliteStore {
    fn put_map(&self, map: &MapRecord, players: &[StoredPlayer]) -> Result<bool, StoreError> {
        let mut conn = self.lock()?;
        let tx = conn.transaction()?;
        if seq_of(&tx, &map.demo)?.is_some() {
            return Ok(false);
        }
        tx.execute(
            "INSERT INTO demos (hash, map) VALUES (?1, ?2)",
            params![map.demo.as_str(), map.map],
        )?;
        for p in players {
            tx.execute(
                "INSERT INTO players (demo, player, name, vectors) VALUES (?1, ?2, ?3, ?4)",
                params![
                    map.demo.as_str(),
                    p.player.as_str(),
                    p.name,
                    vectors_text(&p.vectors)?
                ],
            )?;
        }
        tx.commit()?;
        Ok(true)
    }

    fn map(&self, demo: &DemoHash) -> Result<Option<(MapRecord, Vec<StoredPlayer>)>, StoreError> {
        let conn = self.lock()?;
        let map: Option<Option<String>> = conn
            .query_row(
                "SELECT map FROM demos WHERE hash = ?1",
                params![demo.as_str()],
                |r| r.get(0),
            )
            .optional()?;
        let Some(map) = map else { return Ok(None) };
        let mut stmt = conn
            .prepare("SELECT player, name, vectors FROM players WHERE demo = ?1 ORDER BY player")?;
        let rows = stmt.query_map(params![demo.as_str()], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, Option<String>>(1)?,
                r.get::<_, String>(2)?,
            ))
        })?;
        let mut players = vec![];
        for row in rows {
            let (player, name, vectors) = row?;
            players.push(StoredPlayer {
                player: PlayerId::parse(&player)?,
                name,
                vectors: vectors_from(&vectors)?,
            });
        }
        Ok(Some((
            MapRecord {
                demo: demo.clone(),
                map,
            },
            players,
        )))
    }

    fn earlier(
        &self,
        player: &PlayerId,
        demo: &DemoHash,
        limit: usize,
    ) -> Result<Vec<(DemoHash, Vectors)>, StoreError> {
        let conn = self.lock()?;
        let Some(seq) = seq_of(&conn, demo)? else {
            return Err(StoreError::Invalid(format!("demo {demo} is not stored")));
        };
        let limit = i64::try_from(limit).unwrap_or(i64::MAX);
        let mut stmt = conn.prepare(
            "SELECT p.demo, p.vectors FROM players p JOIN demos d ON d.hash = p.demo
             WHERE p.player = ?1 AND d.seq < ?2 ORDER BY d.seq DESC LIMIT ?3",
        )?;
        let rows = stmt.query_map(params![player.as_str(), seq, limit], |r| {
            Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?))
        })?;
        let mut out = vec![];
        for row in rows {
            let (hash, vectors) = row?;
            out.push((DemoHash::parse(&hash)?, vectors_from(&vectors)?));
        }
        Ok(out)
    }

    fn earlier_count(&self, player: &PlayerId, demo: &DemoHash) -> Result<usize, StoreError> {
        let conn = self.lock()?;
        let Some(seq) = seq_of(&conn, demo)? else {
            return Err(StoreError::Invalid(format!("demo {demo} is not stored")));
        };
        let n: i64 = conn.query_row(
            "SELECT COUNT(*) FROM players p JOIN demos d ON d.hash = p.demo
             WHERE p.player = ?1 AND d.seq < ?2",
            params![player.as_str(), seq],
            |r| r.get(0),
        )?;
        usize::try_from(n).map_err(|_| StoreError::Corrupt("negative count".into()))
    }

    fn put_scores(&self, demo: &DemoHash, scores: &[ScoreRecord]) -> Result<(), StoreError> {
        if let Some(other) = scores.iter().find(|s| s.demo != *demo) {
            return Err(StoreError::Invalid(format!(
                "a score for {} given for {demo}",
                other.demo
            )));
        }
        let mut conn = self.lock()?;
        let tx = conn.transaction()?;
        if seq_of(&tx, demo)?.is_none() {
            return Err(StoreError::Invalid(format!("demo {demo} is not stored")));
        }
        delete_scores(&tx, demo.as_str())?;
        for s in scores {
            let (status, earlier, distance, typicality, score, flagged, profile) = match &s.outcome
            {
                Outcome::Scored {
                    profile,
                    distance,
                    typicality,
                    score,
                    flagged,
                } => (
                    "scored",
                    None,
                    Some(*distance),
                    Some(*typicality),
                    Some(*score),
                    Some(i64::from(*flagged)),
                    profile.as_slice(),
                ),
                Outcome::NoHistory { earlier_maps } => (
                    "no_history",
                    Some(i64::try_from(*earlier_maps).unwrap_or(i64::MAX)),
                    None,
                    None,
                    None,
                    None,
                    &[][..],
                ),
            };
            tx.execute(
                "INSERT INTO scores (demo, player, reference, status, earlier_maps, distance,
                                     typicality, score, flagged)
                 VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9)",
                params![
                    demo.as_str(),
                    s.player.as_str(),
                    s.reference,
                    status,
                    earlier,
                    distance,
                    typicality,
                    score,
                    flagged
                ],
            )?;
            for (position, source) in profile.iter().enumerate() {
                tx.execute(
                    "INSERT INTO score_profile (demo, player, profile_demo, position)
                     VALUES (?1, ?2, ?3, ?4)",
                    params![
                        demo.as_str(),
                        s.player.as_str(),
                        source.as_str(),
                        i64::try_from(position).unwrap_or(i64::MAX)
                    ],
                )?;
            }
        }
        tx.commit()?;
        Ok(())
    }

    fn scores(&self, demo: &DemoHash) -> Result<Vec<ScoreRecord>, StoreError> {
        let conn = self.lock()?;
        let mut stmt = conn.prepare(
            "SELECT player, reference, status, earlier_maps, distance, typicality, score, flagged
             FROM scores WHERE demo = ?1 ORDER BY player",
        )?;
        type Row = (
            String,
            String,
            String,
            Option<i64>,
            Option<f64>,
            Option<f64>,
            Option<f64>,
            Option<i64>,
        );
        let rows: Vec<Row> = stmt
            .query_map(params![demo.as_str()], |r| {
                Ok((
                    r.get(0)?,
                    r.get(1)?,
                    r.get(2)?,
                    r.get(3)?,
                    r.get(4)?,
                    r.get(5)?,
                    r.get(6)?,
                    r.get(7)?,
                ))
            })?
            .collect::<Result<_, _>>()?;
        let mut profile_stmt = conn.prepare(
            "SELECT profile_demo FROM score_profile WHERE demo = ?1 AND player = ?2
             ORDER BY position",
        )?;
        let mut out = vec![];
        for (player, reference, status, earlier, distance, typicality, score, flagged) in rows {
            let outcome = match (status.as_str(), distance, typicality, score, flagged) {
                ("scored", Some(distance), Some(typicality), Some(score), Some(flagged)) => {
                    let profile = profile_stmt
                        .query_map(params![demo.as_str(), player], |r| r.get::<_, String>(0))?
                        .map(|h| {
                            h.map_err(StoreError::from)
                                .and_then(|h| DemoHash::parse(&h))
                        })
                        .collect::<Result<Vec<_>, _>>()?;
                    Outcome::Scored {
                        profile,
                        distance,
                        typicality,
                        score,
                        flagged: flagged != 0,
                    }
                }
                ("no_history", ..) => Outcome::NoHistory {
                    earlier_maps: earlier
                        .and_then(|n| usize::try_from(n).ok())
                        .ok_or_else(|| StoreError::Corrupt("no_history without a count".into()))?,
                },
                _ => return Err(StoreError::Corrupt(format!("score row {status:?}"))),
            };
            out.push(ScoreRecord {
                demo: demo.clone(),
                player: PlayerId::parse(&player)?,
                reference,
                outcome,
            });
        }
        Ok(out)
    }

    fn demos(&self) -> Result<Vec<MapRecord>, StoreError> {
        let conn = self.lock()?;
        let mut stmt = conn.prepare("SELECT hash, map FROM demos ORDER BY seq")?;
        let rows = stmt.query_map([], |r| {
            Ok((r.get::<_, String>(0)?, r.get::<_, Option<String>>(1)?))
        })?;
        let mut out = vec![];
        for row in rows {
            let (hash, map) = row?;
            out.push(MapRecord {
                demo: DemoHash::parse(&hash)?,
                map,
            });
        }
        Ok(out)
    }

    fn purge(&self, demo: &DemoHash) -> Result<PurgeReport, StoreError> {
        let mut conn = self.lock()?;
        let tx = conn.transaction()?;
        let mut report = PurgeReport::default();
        // A score depends on the maps of its profile. A no_history row depends on the absence of
        // earlier maps: its count covers every earlier map of the player, so a later no_history
        // row of a player of this demo counted this demo and must be computed again.
        let seq = seq_of(&tx, demo)?.unwrap_or(i64::MAX);
        let dependents: Vec<(String, String)> = {
            let mut stmt = tx.prepare(
                "SELECT x.demo, x.player FROM (
                     SELECT sp.demo, sp.player FROM score_profile sp
                     WHERE sp.profile_demo = ?1 AND sp.demo != ?1
                     UNION
                     SELECT s.demo, s.player FROM scores s
                     JOIN players p ON p.demo = ?1 AND p.player = s.player
                     JOIN demos d ON d.hash = s.demo
                     WHERE s.status = 'no_history' AND d.seq > ?2
                 ) x JOIN demos d ON d.hash = x.demo ORDER BY d.seq, x.player",
            )?;
            stmt.query_map(params![demo.as_str(), seq], |r| Ok((r.get(0)?, r.get(1)?)))?
                .collect::<Result<_, _>>()?
        };
        for (other, player) in &dependents {
            tx.execute(
                "DELETE FROM score_profile WHERE demo = ?1 AND player = ?2",
                params![other, player],
            )?;
            report.dependent_scores += tx.execute(
                "DELETE FROM scores WHERE demo = ?1 AND player = ?2",
                params![other, player],
            )?;
            let hash = DemoHash::parse(other)?;
            if !report.to_rescore.contains(&hash) {
                report.to_rescore.push(hash);
            }
        }
        report.scores = delete_scores(&tx, demo.as_str())?;
        report.players = tx.execute(
            "DELETE FROM players WHERE demo = ?1",
            params![demo.as_str()],
        )?;
        report.demos = tx.execute("DELETE FROM demos WHERE hash = ?1", params![demo.as_str()])?;
        tx.commit()?;
        Ok(report)
    }
}
