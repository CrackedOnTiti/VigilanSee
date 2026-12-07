//! Runs the real ClamAV image. Ignored by default because it needs Podman. The pinned image
//! (about 250 MB) is pulled on first use. Run them with:
//!
//! ```text
//! cargo test -p vigilansee-sandbox --test clamav -- --ignored
//! ```
//!
//! Each scan loads about 1.5 GB of signatures and takes close to a minute, so the tests run
//! one at a time.

mod common;

use std::io::Write;
use std::sync::Mutex;

use tempfile::NamedTempFile;
use vigilansee_sandbox::scan::{ScanOptions, Scanner, scanner_limits};
use vigilansee_sandbox::{Failure, SandboxError};

const CLAMAV: &str = "docker.io/clamav/clamav@sha256:ca5bf3e02432df21b3896d62117c6fe1458bc40a509bed8ef82c6e308a2144c4";

/// One scan at a time: several would not fit in a small Podman machine.
static ONE_AT_A_TIME: Mutex<()> = Mutex::new(());

fn file_with(bytes: &[u8]) -> NamedTempFile {
    let mut file = NamedTempFile::new().unwrap();
    file.write_all(bytes).unwrap();
    file.flush().unwrap();
    file
}

fn scan(options: ScanOptions, bytes: &[u8]) -> Result<(), SandboxError> {
    let _guard = ONE_AT_A_TIME
        .lock()
        .unwrap_or_else(|poison| poison.into_inner());
    common::ensure_image(CLAMAV);
    let scanner = Scanner::new(CLAMAV, &options, scanner_limits()).unwrap();
    let file = file_with(bytes);
    scanner.scan(file.path())
}

fn failure(result: Result<(), SandboxError>) -> Failure {
    match result {
        Err(SandboxError::Rejected(failure)) => failure,
        other => panic!("expected a rejection, got {other:?}"),
    }
}

#[test]
#[ignore = "needs Podman and the pinned ClamAV image"]
fn clean_demo_passes() {
    scan(ScanOptions::default(), b"PBDEMS2\0 a small clean demo").unwrap();
}

/// Not on Windows: Defender removes the test file before ClamAV sees it.
#[cfg(not(windows))]
#[test]
#[ignore = "needs Podman and the pinned ClamAV image"]
fn eicar_test_file_is_detected() {
    // The standard antivirus test string, stored reversed so this source file is not flagged.
    let reversed = r"*H+H$!ELIF-TSET-SURIVITNA-DRADNATS-RACIE$}7)CC7)^P(45XZP\4[PA@%P!O5X";
    let eicar: String = reversed.chars().rev().collect();
    assert_eq!(
        failure(scan(ScanOptions::default(), eicar.as_bytes())),
        Failure::Infected {
            signature: "Eicar-Test-Signature".into()
        }
    );
}

#[test]
#[ignore = "needs Podman and the pinned ClamAV image"]
fn file_above_the_scanner_limit_is_not_scanned() {
    let options = ScanOptions {
        max_file_size: 1_000_000,
        ..ScanOptions::default()
    };
    let mut bytes = b"PBDEMS2\0".to_vec();
    bytes.extend((0..2_000_000u32).map(|i| (i.wrapping_mul(2_654_435_761) >> 24) as u8));
    assert_eq!(failure(scan(options, &bytes)), Failure::NotScanned);
}

#[test]
#[ignore = "needs Podman and the pinned ClamAV image"]
fn outdated_signatures_mean_not_scanned() {
    // The pinned image is always more than a day old.
    let options = ScanOptions {
        max_database_age_days: Some(1),
        ..ScanOptions::default()
    };
    assert_eq!(
        failure(scan(options, b"PBDEMS2\0 a small clean demo")),
        Failure::NotScanned
    );
}
