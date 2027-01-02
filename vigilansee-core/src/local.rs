//! Local stages: the first real run of admit, parse, store and score, on one machine.
//!
//! Everything lives under one data folder:
//!
//! ```text
//! <data>/quarantine/<hash>.dem    admitted demos, kept after storing (see below)
//! <data>/rejected/<hash>.dem      refused demos, with <hash>.reason
//! <data>/pending.json             admitted demos whose job has not ended
//! <data>/parsed/                  tables of a demo between parse and store, then removed
//! <data>/vigilansee.sqlite3       vectors and scores (vigilansee-store)
//! <data>/status/<hash>.json       each demo's stage, read by the API
//! ```
//!
//! During the testing phase nothing is cleared: a demo stays in quarantine after it is stored and
//! scored, so quarantine grows with each upload. `Storage::purge` is written but nothing calls it.
//!
//! There is no sandbox: the extractor runs inside this process, on the scheduler's threads. A
//! demo that crashes the parser crashes the service. See [`LocalAdmit::pending`] for how such a
//! demo is stopped from crashing it again at every restart.

use std::collections::BTreeMap;
use std::ffi::OsStr;
use std::fs;
use std::io::{self, Read};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

use tokio::task::spawn_blocking;
use tracing::{info, warn};
use vigilansee_store::status::{Stage, write_status};
use vigilansee_store::{DemoHash, IdKey, MapRecord, Storage, StoredPlayer};

use crate::engine::{ScoringReference, score_and_store};
use crate::scheduler::{Admit, Admitted, DemoId, Failure, Outcome, Parse, Parsed, Score, Store};

/// Largest demo admitted, in bytes (1 GiB).
pub const MAX_DEMO_BYTES: u64 = 1 << 30;
/// First bytes of a CS2 demo (Source 2). CS:GO demos start with `HL2DEMO`.
pub const CS2_MAGIC: &[u8; 8] = b"PBDEMS2\0";
/// Names of the held-out set. A file whose name contains one is refused.
pub const HELD_OUT: [&str; 3] = ["singapore", "heldout", "held_out"];
/// After this many restarts with a demo still pending, it is refused: it may be what stops the
/// service.
pub const MAX_RESUMES: u32 = 2;

/// The folders and files of the data folder.
#[derive(Debug, Clone)]
pub struct Layout {
    pub data: PathBuf,
}

impl Layout {
    pub fn new(data: impl Into<PathBuf>) -> Self {
        Self { data: data.into() }
    }

    pub fn quarantine(&self) -> PathBuf {
        self.data.join("quarantine")
    }

    pub fn rejected(&self) -> PathBuf {
        self.data.join("rejected")
    }

    pub fn parsed(&self) -> PathBuf {
        self.data.join("parsed")
    }

    pub fn pending_file(&self) -> PathBuf {
        self.data.join("pending.json")
    }

    /// The admitted copy of a demo.
    pub fn quarantined(&self, hash: &str) -> PathBuf {
        self.quarantine().join(format!("{hash}.dem"))
    }

    /// The reason a demo was refused.
    pub fn reason(&self, hash: &str) -> PathBuf {
        self.rejected().join(format!("{hash}.reason"))
    }

    /// Where the extractor writes a quarantined demo's tables (`<match>/<map_game>/` of
    /// `quarantine/<hash>.dem`).
    pub fn tables(&self, hash: &str) -> PathBuf {
        self.parsed().join("quarantine").join(hash)
    }

    /// Creates the folders.
    pub fn create(&self) -> io::Result<()> {
        for dir in [self.quarantine(), self.rejected(), self.parsed()] {
            fs::create_dir_all(dir)?;
        }
        Ok(())
    }
}

/// Record a demo's stage in the status record. A failure is logged: the pipeline goes on.
fn note(layout: &Layout, hash: &str, stage: Stage, reason: Option<&str>) {
    let written = DemoHash::parse(hash)
        .map_err(|e| io::Error::other(e.to_string()))
        .and_then(|demo| write_status(&layout.data, &demo, stage, reason));
    if let Err(err) = written {
        warn!(demo = %hash, %err, "cannot write the status record");
    }
}

fn failure(context: &str, err: impl std::fmt::Display) -> Failure {
    Failure(format!("{context}: {err}"))
}

/// Rename, or copy then remove when the two paths are on different file systems.
fn move_file(from: &Path, to: &Path) -> io::Result<()> {
    match fs::rename(from, to) {
        Ok(()) => Ok(()),
        Err(_) if from.exists() => {
            let staging = to.with_extension("moving");
            fs::copy(from, &staging)?;
            fs::rename(&staging, to)?;
            fs::remove_file(from)
        }
        Err(err) => Err(err),
    }
}

/// Write a file through a temporary file and a rename, so a reader never sees half of it.
fn write_atomic(path: &Path, bytes: &[u8]) -> io::Result<()> {
    let tmp = path.with_extension("tmp");
    fs::write(&tmp, bytes)?;
    fs::rename(&tmp, path)
}

/// Why a file is refused before quarantine, or `None` when it may be admitted.
fn refusal(name: &OsStr, path: &Path, max_bytes: u64) -> io::Result<Option<String>> {
    let lower = name.to_string_lossy().to_lowercase();
    if HELD_OUT.iter().any(|h| lower.contains(h)) {
        return Ok(Some("the name is one of the held-out set".into()));
    }
    let size = fs::metadata(path)?.len();
    if size > max_bytes {
        return Ok(Some(format!(
            "larger than {max_bytes} bytes ({size} bytes)"
        )));
    }
    let mut head = [0u8; 8];
    let mut file = fs::File::open(path)?;
    let mut read = 0;
    while read < head.len() {
        let n = file.read(&mut head[read..])?;
        if n == 0 {
            break;
        }
        read += n;
    }
    if read < head.len() || &head != CS2_MAGIC {
        return Ok(Some("not a CS2 demo (no PBDEMS2 header)".into()));
    }
    Ok(None)
}

/// Admission on the local disk. Temporary: the intake (the quarantine crate of the intake work)
/// replaces it behind the same [`Admit`] trait.
///
/// - The demo id is the SHA-256 of the file's content.
/// - Refused: a name of the held-out set, a file over [`MAX_DEMO_BYTES`], a file without the CS2
///   header. The refused file goes to `rejected/<hash>.dem` with `<hash>.reason`.
/// - Admitted: the file moves to `quarantine/<hash>.dem` and its hash is added to
///   `pending.json`. `finish` removes it from there.
/// - No sandbox, no virus scan, no sender limits.
pub struct LocalAdmit {
    incoming: PathBuf,
    layout: Layout,
    max_bytes: u64,
    /// Guards `pending.json`: admit and finish run on several threads.
    record: Mutex<()>,
}

/// `pending.json`: hash to number of restarts seen while pending.
type Record = BTreeMap<String, u32>;

impl LocalAdmit {
    pub fn new(incoming: PathBuf, layout: Layout) -> io::Result<Self> {
        layout.create()?;
        Ok(Self {
            incoming,
            layout,
            max_bytes: MAX_DEMO_BYTES,
            record: Mutex::new(()),
        })
    }

    /// Another size limit than [`MAX_DEMO_BYTES`].
    pub fn with_max_bytes(mut self, max_bytes: u64) -> Self {
        self.max_bytes = max_bytes;
        self
    }

    fn read_record(&self) -> Result<Record, Failure> {
        match fs::read(self.layout.pending_file()) {
            Ok(bytes) => serde_json::from_slice(&bytes).map_err(|e| failure("pending.json", e)),
            Err(err) if err.kind() == io::ErrorKind::NotFound => Ok(Record::new()),
            Err(err) => Err(failure("pending.json", err)),
        }
    }

    fn write_record(&self, record: &Record) -> Result<(), Failure> {
        let bytes = serde_json::to_vec_pretty(record).map_err(|e| failure("pending.json", e))?;
        write_atomic(&self.layout.pending_file(), &bytes).map_err(|e| failure("pending.json", e))
    }

    fn update(&self, change: impl FnOnce(&mut Record)) -> Result<Record, Failure> {
        let _guard = self
            .record
            .lock()
            .map_err(|_| Failure("pending record lock poisoned".into()))?;
        let mut record = self.read_record()?;
        change(&mut record);
        self.write_record(&record)?;
        Ok(record)
    }

    fn reject(&self, from: &Path, hash: &str, reason: &str) -> Result<(), Failure> {
        let to = self.layout.rejected().join(format!("{hash}.dem"));
        move_file(from, &to).map_err(|e| failure("move to rejected", e))?;
        write_atomic(&self.layout.reason(hash), reason.as_bytes())
            .map_err(|e| failure("write the reason", e))?;
        note(&self.layout, hash, Stage::Rejected, Some(reason));
        Ok(())
    }
}

impl Admit for LocalAdmit {
    fn admit(&self, name: &OsStr) -> Result<Admitted, Failure> {
        let path = self.incoming.join(name);
        let hash = DemoHash::of_file(&path).map_err(|e| failure("hash", e))?;
        let hash = hash.as_str();
        if let Some(reason) =
            refusal(name, &path, self.max_bytes).map_err(|e| failure("read", e))?
        {
            self.reject(&path, hash, &reason)?;
            return Err(Failure(reason));
        }
        let quarantined = self.layout.quarantined(hash);
        if quarantined.exists() {
            // A second copy: the first one is in quarantine, and in the record if its job has not
            // ended. The scheduler skips a hash it already has in this session.
            fs::remove_file(&path).map_err(|e| failure("remove a second copy", e))?;
        } else {
            // The record first: a crash between the two steps leaves the file in incoming/,
            // admitted again at the next scan, and a record entry without a file, dropped by
            // `pending`.
            self.update(|r| {
                r.entry(hash.to_string()).or_insert(0);
            })?;
            move_file(&path, &quarantined).map_err(|e| failure("move to quarantine", e))?;
            note(&self.layout, hash, Stage::Admitted, None);
        }
        Ok(Admitted {
            id: DemoId(hash.to_string()),
            path: quarantined,
        })
    }

    /// The demos of `pending.json` that are in quarantine. Each call counts one restart for
    /// each of them. A demo pending for more than [`MAX_RESUMES`] restarts is refused instead:
    /// without a sandbox, a demo that crashes the parser would otherwise crash every restart.
    fn pending(&self) -> Result<Vec<Admitted>, Failure> {
        let mut stuck = vec![];
        let record = self.update(|r| {
            r.retain(|hash, _| self.layout.quarantined(hash).exists());
            for (hash, resumes) in r.iter_mut() {
                *resumes += 1;
                if *resumes > MAX_RESUMES {
                    stuck.push(hash.clone());
                }
            }
            for hash in &stuck {
                r.remove(hash);
            }
        })?;
        for hash in &stuck {
            warn!(demo = %hash, "refused: still pending after {MAX_RESUMES} restarts");
            self.reject(
                &self.layout.quarantined(hash),
                hash,
                &format!(
                    "the service stopped during its job {} times",
                    MAX_RESUMES + 1
                ),
            )?;
        }
        Ok(record
            .keys()
            .map(|hash| Admitted {
                id: DemoId(hash.clone()),
                path: self.layout.quarantined(hash),
            })
            .collect())
    }

    fn finish(&self, demo: &Admitted, outcome: &Outcome) -> Result<(), Failure> {
        let hash = &demo.id.0;
        if let Some(reason) = outcome.reason() {
            let _ = fs::remove_dir_all(self.layout.tables(hash));
            self.reject(&demo.path, hash, &reason)?;
        }
        self.update(|r| {
            r.remove(hash);
        })?;
        Ok(())
    }
}

/// Parse with the extractor, in this process. Writes the tables under `parsed/`; the output is
/// the tables' folder. The scheduler stops waiting after its parse timeout, but it cannot stop
/// the extractor, which runs to its end on its thread.
pub struct LocalParse {
    layout: Layout,
}

impl LocalParse {
    pub fn new(layout: Layout) -> Self {
        Self { layout }
    }
}

impl Parse for LocalParse {
    fn parse(&self, demo: &Admitted) -> Result<Vec<u8>, Failure> {
        let tables = self.layout.tables(&demo.id.0);
        let _ = fs::remove_dir_all(&tables);
        let summary = vigilansee_extract::extract(&demo.path, &self.layout.parsed())
            .map_err(|e| failure("parse", e))?;
        info!(demo = %demo.id, ticks = summary.tick_rows, players = summary.player_rows, "parsed");
        note(&self.layout, &demo.id.0, Stage::Parsed, None);
        Ok(tables.to_string_lossy().into_owned().into_bytes())
    }
}

/// Computes each player's vectors from the tables, writes them with the player's keyed hash,
/// then removes the tables: they hold raw SteamIDs. The demo itself stays in quarantine.
pub struct LocalStore {
    layout: Layout,
    storage: Arc<dyn Storage>,
    key: IdKey,
}

impl LocalStore {
    pub fn new(layout: Layout, storage: Arc<dyn Storage>, key: IdKey) -> Self {
        Self {
            layout,
            storage,
            key,
        }
    }
}

fn store_blocking(
    layout: &Layout,
    storage: &dyn Storage,
    key: &IdKey,
    id: &DemoId,
) -> Result<usize, Failure> {
    let demo = DemoHash::parse(&id.0).map_err(|e| failure("demo id", e))?;
    let tables = layout.tables(&id.0);
    let vectors = vigilansee_features::map_vectors(
        &tables.join("ticks.parquet"),
        &tables.join("fingerprint.parquet"),
    )
    .map_err(|e| failure("features", e))?;
    let map = vigilansee_features::read_map_name(&tables.join("demo.parquet"))
        .map_err(|e| failure("demo table", e))?;
    let players: Vec<StoredPlayer> = vectors
        .players
        .into_iter()
        .map(|p| StoredPlayer {
            player: key.player(&p.steamid),
            name: p.name,
            vectors: p.vectors,
        })
        .collect();
    let count = players.len();
    storage
        .put_map(&MapRecord { demo, map }, &players)
        .map_err(|e| failure("store", e))?;
    fs::remove_dir_all(&tables).map_err(|e| failure("remove the tables", e))?;
    note(layout, &id.0, Stage::Stored, None);
    Ok(count)
}

impl Store for LocalStore {
    async fn store(&self, parsed: Parsed) -> Result<(), Failure> {
        let (layout, storage, key) = (self.layout.clone(), self.storage.clone(), self.key.clone());
        let id = parsed.id.clone();
        let players = spawn_blocking(move || store_blocking(&layout, storage.as_ref(), &key, &id))
            .await
            .map_err(|e| failure("store task", e))??;
        info!(demo = %parsed.id, players, "stored");
        Ok(())
    }
}

/// Runs the scoring engine on a stored demo and writes its scores.
pub struct LocalScore {
    layout: Layout,
    storage: Arc<dyn Storage>,
    reference: Arc<ScoringReference>,
}

impl LocalScore {
    pub fn new(
        layout: Layout,
        storage: Arc<dyn Storage>,
        reference: Arc<ScoringReference>,
    ) -> Self {
        Self {
            layout,
            storage,
            reference,
        }
    }
}

impl Score for LocalScore {
    async fn score(&self, id: &DemoId) -> Result<(), Failure> {
        let (storage, reference) = (self.storage.clone(), self.reference.clone());
        let demo = DemoHash::parse(&id.0).map_err(|e| failure("demo id", e))?;
        let result = spawn_blocking(move || score_and_store(storage.as_ref(), &demo, &reference))
            .await
            .map_err(|e| failure("score task", e))
            .and_then(|r| r.map_err(|e| failure("score", e)));
        let scores = match result {
            Ok(scores) => scores,
            Err(err) => {
                note(
                    &self.layout,
                    &id.0,
                    Stage::Stored,
                    Some(&format!("not scored: {err}")),
                );
                return Err(err);
            }
        };
        note(&self.layout, &id.0, Stage::Scored, None);
        let scored = scores
            .iter()
            .filter(|s| matches!(s.outcome, vigilansee_store::Outcome::Scored { .. }))
            .count();
        info!(demo = %id, players = scores.len(), scored, "scored");
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    struct TempDir(PathBuf);

    impl TempDir {
        fn new(name: &str) -> Self {
            let dir = std::env::temp_dir()
                .join(format!("vigilansee-local-{name}-{}", std::process::id()));
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(dir.join("incoming")).unwrap_or_else(|e| panic!("{e}"));
            Self(dir)
        }

        fn admit(&self) -> LocalAdmit {
            LocalAdmit::new(self.0.join("incoming"), Layout::new(self.0.join("data")))
                .unwrap_or_else(|e| panic!("{e}"))
        }

        fn drop_file(&self, name: &str, bytes: &[u8]) {
            fs::write(self.0.join("incoming").join(name), bytes).unwrap_or_else(|e| panic!("{e}"));
        }
    }

    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn demo_bytes(tail: &[u8]) -> Vec<u8> {
        let mut bytes = CS2_MAGIC.to_vec();
        bytes.extend_from_slice(tail);
        bytes
    }

    #[test]
    fn a_cs2_demo_is_quarantined_under_its_hash_and_pending_until_finished() {
        let dir = TempDir::new("admit");
        let admit = dir.admit();
        let bytes = demo_bytes(b"match");
        dir.drop_file("private-name.dem", &bytes);
        let admitted = admit
            .admit(OsStr::new("private-name.dem"))
            .unwrap_or_else(|e| panic!("{e}"));
        let hash = DemoHash::of_bytes(&bytes);
        assert_eq!(admitted.id.0, hash.as_str());
        assert!(admitted.path.ends_with(format!("{hash}.dem")));
        assert!(!dir.0.join("incoming/private-name.dem").exists());
        assert_eq!(fs::read(&admitted.path).unwrap_or_default(), bytes);
        let pending = admit.pending().unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(pending, vec![admitted.clone()]);
        admit
            .finish(&admitted, &Outcome::Stored)
            .unwrap_or_else(|e| panic!("{e}"));
        assert!(admit.pending().unwrap_or_else(|e| panic!("{e}")).is_empty());
        assert!(admitted.path.exists());
    }

    #[test]
    fn non_cs2_files_and_held_out_names_are_rejected_with_a_reason() {
        let dir = TempDir::new("reject");
        let admit = dir.admit();
        for (name, bytes) in [
            ("csgo.dem", b"HL2DEMO\0rest".to_vec()),
            ("short.dem", b"PB".to_vec()),
            ("pgl-singapore-m1.dem", demo_bytes(b"x")),
        ] {
            dir.drop_file(name, &bytes);
            assert!(admit.admit(OsStr::new(name)).is_err(), "{name}");
            let hash = DemoHash::of_bytes(&bytes);
            let layout = Layout::new(dir.0.join("data"));
            assert!(layout.rejected().join(format!("{hash}.dem")).exists());
            assert!(fs::read_to_string(layout.reason(hash.as_str())).is_ok_and(|r| !r.is_empty()));
            assert!(!dir.0.join("incoming").join(name).exists());
        }
        assert!(admit.pending().unwrap_or_else(|e| panic!("{e}")).is_empty());
    }

    #[test]
    fn a_file_over_the_size_limit_is_rejected() {
        let dir = TempDir::new("size");
        let admit = dir.admit().with_max_bytes(16);
        dir.drop_file("small.dem", &demo_bytes(b"12345678"));
        assert!(admit.admit(OsStr::new("small.dem")).is_ok());
        dir.drop_file("big.dem", &demo_bytes(b"123456789"));
        let err = admit
            .admit(OsStr::new("big.dem"))
            .err()
            .unwrap_or_else(|| panic!("admitted"));
        assert!(err.0.contains("larger than 16 bytes"));
    }

    #[test]
    fn a_rejected_outcome_moves_the_demo_out_of_quarantine() {
        let dir = TempDir::new("finish");
        let admit = dir.admit();
        dir.drop_file("a.dem", &demo_bytes(b"a"));
        let admitted = admit
            .admit(OsStr::new("a.dem"))
            .unwrap_or_else(|e| panic!("{e}"));
        admit
            .finish(&admitted, &Outcome::Rejected(Failure("bad".into())))
            .unwrap_or_else(|e| panic!("{e}"));
        let layout = Layout::new(dir.0.join("data"));
        assert!(!admitted.path.exists());
        assert_eq!(
            fs::read_to_string(layout.reason(&admitted.id.0)).unwrap_or_default(),
            "bad"
        );
    }

    #[test]
    fn a_demo_pending_across_too_many_restarts_is_refused() {
        let dir = TempDir::new("resumes");
        let admit = dir.admit();
        dir.drop_file("a.dem", &demo_bytes(b"a"));
        let admitted = admit
            .admit(OsStr::new("a.dem"))
            .unwrap_or_else(|e| panic!("{e}"));
        for _ in 0..MAX_RESUMES {
            assert_eq!(admit.pending().unwrap_or_else(|e| panic!("{e}")).len(), 1);
        }
        assert!(admit.pending().unwrap_or_else(|e| panic!("{e}")).is_empty());
        assert!(!admitted.path.exists());
        let layout = Layout::new(dir.0.join("data"));
        assert!(layout.reason(&admitted.id.0).exists());
    }

    #[test]
    fn the_same_demo_twice_is_admitted_once_in_quarantine() {
        let dir = TempDir::new("twice");
        let admit = dir.admit();
        let bytes = demo_bytes(b"same");
        dir.drop_file("one.dem", &bytes);
        let first = admit
            .admit(OsStr::new("one.dem"))
            .unwrap_or_else(|e| panic!("{e}"));
        dir.drop_file("two.dem", &bytes);
        let second = admit
            .admit(OsStr::new("two.dem"))
            .unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(first, second);
        assert!(!dir.0.join("incoming/two.dem").exists());
        assert_eq!(admit.pending().unwrap_or_else(|e| panic!("{e}")).len(), 1);
        // After its job ended, a new copy is not pending again.
        admit
            .finish(&first, &Outcome::Stored)
            .unwrap_or_else(|e| panic!("{e}"));
        dir.drop_file("three.dem", &bytes);
        admit
            .admit(OsStr::new("three.dem"))
            .unwrap_or_else(|e| panic!("{e}"));
        assert!(admit.pending().unwrap_or_else(|e| panic!("{e}")).is_empty());
    }
}
