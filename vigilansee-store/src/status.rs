//! The status record: where each demo is in the pipeline, one small JSON file per demo hash under
//! `<data folder>/status/`. The API writes `incoming`; the scheduler writes the later stages. The
//! API reads it to list the demos, without opening any demo file.
//!
//! Temporary, like the SQLite store: the intended place is the database.

use crate::DemoHash;
use serde::{Deserialize, Serialize};
use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

/// Folder of the record inside the data folder.
pub const STATUS_DIR: &str = "status";

/// Where a demo is.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Stage {
    /// Received by the API, waiting for admission.
    Incoming,
    Admitted,
    Parsed,
    Stored,
    Scored,
    /// Refused, with a reason.
    Rejected,
}

/// One demo's status.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Status {
    pub stage: Stage,
    /// Why it was rejected, or what went wrong at this stage.
    pub reason: Option<String>,
    /// Seconds since 1970-01-01 UTC.
    pub updated: u64,
}

fn dir(data_dir: &Path) -> PathBuf {
    data_dir.join(STATUS_DIR)
}

fn status_bytes(stage: Stage, reason: Option<&str>) -> io::Result<Vec<u8>> {
    let status = Status {
        stage,
        reason: reason.map(str::to_string),
        updated: SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_secs())
            .unwrap_or(0),
    };
    serde_json::to_vec(&status).map_err(io::Error::other)
}

/// Record a demo's stage, replacing the previous one. The file is written through a temporary
/// file and a rename, so a reader never sees half of it.
pub fn write_status(
    data_dir: &Path,
    demo: &DemoHash,
    stage: Stage,
    reason: Option<&str>,
) -> io::Result<()> {
    let dir = dir(data_dir);
    fs::create_dir_all(&dir)?;
    let tmp = dir.join(format!(".{demo}.tmp"));
    fs::write(&tmp, status_bytes(stage, reason)?)?;
    fs::rename(&tmp, dir.join(format!("{demo}.json")))
}

/// Record a demo's stage only if it has no status yet. Returns false, and changes nothing, when
/// it has one: a stage another process wrote is never replaced. The file is complete when it
/// appears (written aside, then linked into place).
pub fn create_status(
    data_dir: &Path,
    demo: &DemoHash,
    stage: Stage,
    reason: Option<&str>,
) -> io::Result<bool> {
    let dir = dir(data_dir);
    fs::create_dir_all(&dir)?;
    let tmp = dir.join(format!(".{demo}.{}.new", std::process::id()));
    fs::write(&tmp, status_bytes(stage, reason)?)?;
    let linked = fs::hard_link(&tmp, dir.join(format!("{demo}.json")));
    let _ = fs::remove_file(&tmp);
    match linked {
        Ok(()) => Ok(true),
        Err(err) if err.kind() == io::ErrorKind::AlreadyExists => Ok(false),
        Err(err) => Err(err),
    }
}

/// A demo's status, if it has one.
pub fn read_status(data_dir: &Path, demo: &DemoHash) -> io::Result<Option<Status>> {
    match fs::read(dir(data_dir).join(format!("{demo}.json"))) {
        Ok(bytes) => serde_json::from_slice(&bytes)
            .map(Some)
            .map_err(io::Error::other),
        Err(err) if err.kind() == io::ErrorKind::NotFound => Ok(None),
        Err(err) => Err(err),
    }
}

/// Every demo's status, most recently updated first (then by hash). Files that are not a status
/// record are skipped.
pub fn list_statuses(data_dir: &Path) -> io::Result<Vec<(DemoHash, Status)>> {
    let entries = match fs::read_dir(dir(data_dir)) {
        Ok(entries) => entries,
        Err(err) if err.kind() == io::ErrorKind::NotFound => return Ok(vec![]),
        Err(err) => return Err(err),
    };
    let mut out = vec![];
    for entry in entries {
        let name = entry?.file_name();
        let Some(hash) = name.to_str().and_then(|n| n.strip_suffix(".json")) else {
            continue;
        };
        let Ok(demo) = DemoHash::parse(hash) else {
            continue;
        };
        if let Ok(Some(status)) = read_status(data_dir, &demo) {
            out.push((demo, status));
        }
    }
    out.sort_by(|a, b| b.1.updated.cmp(&a.1.updated).then_with(|| a.0.cmp(&b.0)));
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn create_status_never_replaces_a_status() {
        let dir =
            std::env::temp_dir().join(format!("vigilansee-status-create-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        let a = DemoHash::of_bytes(b"a");
        assert!(create_status(&dir, &a, Stage::Incoming, None).unwrap_or_else(|e| panic!("{e}")));
        write_status(&dir, &a, Stage::Admitted, None).unwrap_or_else(|e| panic!("{e}"));
        assert!(!create_status(&dir, &a, Stage::Incoming, None).unwrap_or_else(|e| panic!("{e}")));
        let status = read_status(&dir, &a).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(status.map(|s| s.stage), Some(Stage::Admitted));
        let names: Vec<_> = fs::read_dir(dir.join(STATUS_DIR))
            .into_iter()
            .flatten()
            .flatten()
            .map(|e| e.file_name())
            .collect();
        assert_eq!(names.len(), 1, "{names:?}");
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn statuses_are_written_replaced_and_listed() {
        let dir = std::env::temp_dir().join(format!("vigilansee-status-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        let a = DemoHash::of_bytes(b"a");
        let b = DemoHash::of_bytes(b"b");
        assert!(
            list_statuses(&dir)
                .unwrap_or_else(|e| panic!("{e}"))
                .is_empty()
        );
        write_status(&dir, &a, Stage::Incoming, None).unwrap_or_else(|e| panic!("{e}"));
        write_status(&dir, &b, Stage::Rejected, Some("not a CS2 demo"))
            .unwrap_or_else(|e| panic!("{e}"));
        write_status(&dir, &a, Stage::Scored, None).unwrap_or_else(|e| panic!("{e}"));
        fs::write(dir.join(STATUS_DIR).join("junk.json"), b"{}").unwrap_or_else(|e| panic!("{e}"));
        let all = list_statuses(&dir).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(all.len(), 2);
        let get = |h: &DemoHash| all.iter().find(|(d, _)| d == h).map(|(_, s)| s.clone());
        assert_eq!(get(&a).map(|s| s.stage), Some(Stage::Scored));
        let rejected = get(&b).unwrap_or_else(|| panic!("listed"));
        assert_eq!(rejected.reason.as_deref(), Some("not a CS2 demo"));
        assert_eq!(
            read_status(&dir, &DemoHash::of_bytes(b"c")).ok(),
            Some(None)
        );
        let _ = fs::remove_dir_all(&dir);
    }
}
