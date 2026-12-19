//! Stand-in stages for running the scheduler before the real intake and database exist.
//!
//! Nothing is moved, read, parsed or stored. Demos stay in `incoming/`, so each one is
//! processed once per run and again at the next run.

use std::ffi::OsStr;
use std::hash::{DefaultHasher, Hash, Hasher};
use std::path::PathBuf;

use tracing::info;

use crate::scheduler::{Admit, Admitted, DemoId, Failure, Outcome, Parse, Parsed, Score, Store};

/// Admission that only lists `incoming/`.
///
/// The id is not the real demo hash, which needs the file's content: it hashes the file's
/// name, size and modification time, so the name never reaches the log.
pub struct DryRunAdmit {
    pub incoming: PathBuf,
}

impl Admit for DryRunAdmit {
    fn admit(&self, name: &OsStr) -> Result<Admitted, Failure> {
        let path = self.incoming.join(name);
        let metadata = std::fs::metadata(&path).map_err(|err| Failure(err.to_string()))?;
        let mut hasher = DefaultHasher::new();
        name.hash(&mut hasher);
        metadata.len().hash(&mut hasher);
        metadata.modified().ok().hash(&mut hasher);
        Ok(Admitted {
            id: DemoId(format!("dry-run-{:016x}", hasher.finish())),
            path,
        })
    }

    /// Nothing is quarantined, so nothing is left pending.
    fn pending(&self) -> Result<Vec<Admitted>, Failure> {
        Ok(Vec::new())
    }

    fn finish(&self, _demo: &Admitted, _outcome: &Outcome) -> Result<(), Failure> {
        Ok(())
    }
}

/// Parse that reads nothing and returns an empty output.
pub struct DryRunParse;

impl Parse for DryRunParse {
    fn parse(&self, demo: &Admitted) -> Result<Vec<u8>, Failure> {
        info!(demo = %demo.id, "dry run: parse skipped");
        Ok(Vec::new())
    }
}

/// Store that writes nothing.
pub struct DryRunStore;

impl Store for DryRunStore {
    async fn store(&self, parsed: Parsed) -> Result<(), Failure> {
        info!(demo = %parsed.id, "dry run: store skipped");
        Ok(())
    }
}

/// Score that computes nothing.
pub struct DryRunScore;

impl Score for DryRunScore {
    async fn score(&self, id: &DemoId) -> Result<(), Failure> {
        info!(demo = %id, "dry run: score skipped");
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_id_does_not_contain_the_name_and_the_file_stays() {
        let dir = std::env::temp_dir().join(format!("vigilansee-dry-run-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let name = OsStr::new("private-name.dem");
        std::fs::write(dir.join(name), b"demo").unwrap();
        let admit = DryRunAdmit {
            incoming: dir.clone(),
        };

        let first = admit.admit(name).unwrap();
        let second = admit.admit(name).unwrap();

        assert_eq!(first.id, second.id);
        assert!(first.id.0.starts_with("dry-run-"));
        assert!(!first.id.0.contains("private"));
        assert!(dir.join(name).exists());
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
