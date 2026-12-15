//! Malware scan with ClamAV in a separate throwaway container.
//!
//! See threat model T10. `clamscan` runs once per demo with the same
//! restrictions as the parser (no network, read-only, `nobody`, limits). Its signatures come
//! from the image, so pinning the image by digest also pins the signatures: refreshing them
//! means moving to a newer digest, on purpose.
//!
//! On `NotScanned`, keep the demo in quarantine for a retry. ClamAV skips files above `--max-filesize` and reports them
//! as clean unless `--alert-exceeds-max` is on; this module always turns it on.
//!
//! `clamscan` exit codes, checked on ClamAV 1.5.5:
//! - 0: `/input/demo: OK`
//! - 1: `/input/demo: <signature> FOUND`
//! - 2: an error, including a file above the limits (`Heuristics.Limits.Exceeded...`) and
//!   signatures older than `--fail-if-cvd-older-than`.

use std::io;
use std::path::Path;
use std::time::Duration;

use crate::{DEMO_PATH, Failure, Limits, Sandbox, SandboxError, classify};

/// ClamAV cannot scan files of 2 GB or more (threat model T10).
pub const MAX_SCANNABLE: u64 = 2_000_000_000;
const MAX_SIGNATURE_LEN: usize = 128;

/// What `clamscan` is allowed to scan.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ScanOptions {
    /// Largest file scanned, in bytes. Must be at least the intake size limit, otherwise
    /// every large demo is rejected as not scanned.
    pub max_file_size: u64,
    /// Refuse to scan with signatures older than this many days. `None` accepts any age.
    pub max_database_age_days: Option<u32>,
}

impl Default for ScanOptions {
    /// Allow up to 600 MB. Use [`ScanOptions::max_database_age_days`] to limit
    /// the age of the signatures bundled with the pinned image.
    fn default() -> Self {
        ScanOptions {
            max_file_size: 600_000_000,
            max_database_age_days: None,
        }
    }
}

/// Limits suited to `clamscan`: loading the signatures takes about 1.5 GB and most of the
/// 50 seconds a scan took on our test machine.
pub fn scanner_limits() -> Limits {
    Limits {
        memory_bytes: 2 * 1024 * 1024 * 1024,
        cpus: 2.0,
        pids: 64,
        timeout: Duration::from_secs(5 * 60),
        max_output: 64 * 1024,
    }
}

/// A pinned ClamAV image and its options. Build once, call [`Scanner::scan`] per demo.
#[derive(Debug, Clone)]
pub struct Scanner {
    sandbox: Sandbox,
}

impl Scanner {
    /// `image` must be pinned by digest and contain its signature database, like the
    /// official `clamav/clamav` images (not the `_base` ones).
    pub fn new(
        image: impl Into<String>,
        options: &ScanOptions,
        limits: Limits,
    ) -> io::Result<Self> {
        let size = options.max_file_size;
        if size == 0 || size >= MAX_SCANNABLE {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "scanner size limit must be between 1 byte and 2 GB",
            ));
        }
        let mut command = vec![
            "--no-summary".to_string(),
            "--stdout".to_string(),
            format!("--max-filesize={size}"),
            format!("--max-scansize={size}"),
            "--alert-exceeds-max=yes".to_string(),
        ];
        if let Some(days) = options.max_database_age_days {
            command.push(format!("--fail-if-cvd-older-than={days}"));
        }
        command.push(DEMO_PATH.to_string());
        let sandbox = Sandbox::new(image, command, limits)?
            .with_entrypoint("clamscan")
            .with_scan_workspace();
        Ok(Scanner { sandbox })
    }

    /// Use another `podman` executable than the one on `PATH`.
    pub fn with_podman(mut self, podman: impl Into<std::path::PathBuf>) -> Self {
        self.sandbox = self.sandbox.with_podman(podman);
        self
    }

    /// The underlying sandbox, to see the exact `podman` arguments.
    pub fn sandbox(&self) -> &Sandbox {
        &self.sandbox
    }

    /// `Ok(())` only when ClamAV positively reports the file as clean.
    pub fn scan(&self, demo: &Path) -> Result<(), SandboxError> {
        let finished = self.sandbox.execute(demo)?;
        interpret(
            finished.code,
            &finished.stdout,
            &finished.diagnostics,
            finished.elapsed,
            self.sandbox.limits().timeout,
        )
    }
}

/// Reads `clamscan`'s answer. Anything unexpected fails closed.
fn interpret(
    code: Option<i32>,
    stdout: &[u8],
    diagnostics: &[u8],
    elapsed: Duration,
    timeout: Duration,
) -> Result<(), SandboxError> {
    let rejected = |failure| Err(SandboxError::Rejected(failure));
    match code {
        Some(0 | 1) => {
            // Only a single, unambiguous verdict can allow parsing or end retries.
            let Ok(output) = std::str::from_utf8(stdout) else {
                return rejected(Failure::NotScanned);
            };
            let mut lines = output.lines().filter(|line| !line.trim().is_empty());
            let Some(line) = lines.next() else {
                return rejected(Failure::NotScanned);
            };
            if lines.next().is_some() || !diagnostics_allow_verdict(diagnostics) {
                return rejected(Failure::NotScanned);
            }
            if code == Some(0) && line == format!("{DEMO_PATH}: OK") {
                return Ok(());
            }
            if code == Some(1)
                && let Some(signature) = found_signature(line)
                && !signature.starts_with("Heuristics.Limits.Exceeded")
            {
                return rejected(Failure::Infected { signature });
            }
            rejected(Failure::NotScanned)
        }
        Some(2) => rejected(Failure::NotScanned),
        // Memory limit, signals, Podman errors and Podman's own timeout.
        other => classify(other, elapsed, timeout).and_then(|()| rejected(Failure::NotScanned)),
    }
}

// The age banner is advisory unless ScanOptions configures a hard age limit.
fn diagnostics_allow_verdict(diagnostics: &[u8]) -> bool {
    String::from_utf8_lossy(diagnostics)
        .lines()
        .map(str::trim)
        .all(|line| {
            matches!(
                line,
                "" | "LibClamAV Warning: **************************************************"
                    | "LibClamAV Warning: ***  The virus database is older than 7 days!  ***"
                    | "LibClamAV Warning: ***   Please update it as soon as possible.    ***"
            )
        })
}

/// The signature in `/input/demo: <signature> FOUND`, keeping only safe characters.
fn found_signature(line: &str) -> Option<String> {
    let prefix = format!("{DEMO_PATH}: ");
    let name = line.strip_prefix(&prefix)?.strip_suffix(" FOUND")?;
    let clean: String = name
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '-' | '_'))
        .take(MAX_SIGNATURE_LEN)
        .collect();
    (!clean.is_empty()).then_some(clean)
}

#[cfg(test)]
mod tests {
    use super::*;

    const IMAGE: &str = "docker.io/clamav/clamav@sha256:ca5bf3e02432df21b3896d62117c6fe1458bc40a509bed8ef82c6e308a2144c4";
    const EARLY: Duration = Duration::from_secs(50);
    const TIMEOUT: Duration = Duration::from_secs(300);

    fn verdict(code: i32, stdout: &str) -> Result<(), SandboxError> {
        interpret(Some(code), stdout.as_bytes(), b"", EARLY, TIMEOUT)
    }

    fn failure(result: Result<(), SandboxError>) -> Failure {
        match result {
            Err(SandboxError::Rejected(failure)) => failure,
            other => panic!("expected a rejection, got {other:?}"),
        }
    }

    // Outputs below were recorded from clamscan 1.5.5 in the pinned image.

    #[test]
    fn clean_file() {
        assert!(verdict(0, "/input/demo: OK\n").is_ok());
    }

    #[test]
    fn infected_file_gives_the_signature() {
        assert_eq!(
            failure(verdict(1, "/input/demo: Eicar-Test-Signature FOUND\n")),
            Failure::Infected {
                signature: "Eicar-Test-Signature".into()
            }
        );
    }

    #[test]
    fn file_above_the_limit_is_not_scanned() {
        let output = "/input/demo: Heuristics.Limits.Exceeded.MaxFileSize FOUND\n\
                      /input/demo: Virus(es) detected ERROR\n";
        assert_eq!(failure(verdict(2, output)), Failure::NotScanned);
    }

    #[test]
    fn outdated_signatures_mean_not_scanned() {
        assert_eq!(failure(verdict(2, "")), Failure::NotScanned);
    }

    #[test]
    fn exit_zero_without_the_exact_ok_line_fails_closed() {
        for output in [
            "",
            "/input/demo: OK\n/input/demo: OK\n",
            "/input/other: OK\n",
            "/input/demo: Something FOUND\n",
            "/input/demo: OK extra\n",
        ] {
            assert_eq!(
                failure(verdict(0, output)),
                Failure::NotScanned,
                "{output:?}"
            );
        }
    }

    #[test]
    fn ambiguous_detections_are_not_terminal() {
        let cases: &[(&[u8], &[u8])] = &[
            (b"", b""),
            (b"garbage", b""),
            (b"/input/demo: OK\n", b""),
            (b"/input/demo: Bad\xffName FOUND\n", b""),
            (b"/input/demo: OK\n/input/demo: Test FOUND\n", b""),
            (b"/input/demo: Test FOUND\n/input/demo: read ERROR\n", b""),
            (
                b"/input/demo: Test FOUND\n",
                b"LibClamAV Error: read failed\n",
            ),
        ];
        for &(output, diagnostics) in cases {
            assert_eq!(
                failure(interpret(Some(1), output, diagnostics, EARLY, TIMEOUT)),
                Failure::NotScanned,
                "{output:?} {diagnostics:?}"
            );
        }
    }

    #[test]
    fn signature_names_are_sanitised_and_capped() {
        let long = format!("/input/demo: {} FOUND", "A".repeat(500));
        assert_eq!(found_signature(&long).unwrap().len(), MAX_SIGNATURE_LEN);
        assert_eq!(
            found_signature("/input/demo: Bad\u{1b}[31mName;rm -rf FOUND").unwrap(),
            "Bad31mNamerm-rf"
        );
        assert_eq!(found_signature("/input/demo:  FOUND"), None);
    }

    #[test]
    fn sandbox_failures_keep_their_meaning() {
        assert_eq!(
            failure(interpret(Some(137), b"", b"", EARLY, TIMEOUT)),
            Failure::Killed
        );
        assert!(matches!(
            interpret(Some(125), b"", b"", EARLY, TIMEOUT),
            Err(SandboxError::Podman { code: Some(125) })
        ));
        assert_eq!(
            failure(interpret(Some(127), b"", b"", TIMEOUT, TIMEOUT)),
            Failure::TimedOut
        );
        assert_eq!(
            failure(interpret(Some(3), b"", b"", EARLY, TIMEOUT)),
            Failure::Exited(3)
        );
    }

    #[test]
    fn clean_line_with_scanner_io_error_is_not_a_clean_scan() {
        assert_eq!(
            failure(interpret(
                Some(0),
                b"/input/demo: OK\n",
                b"LibClamAV Error: could not create scan workspace\n",
                EARLY,
                TIMEOUT,
            )),
            Failure::NotScanned
        );
    }

    #[test]
    fn limit_alert_is_not_a_malware_signature() {
        assert_eq!(
            failure(interpret(
                Some(1),
                b"/input/demo: Heuristics.Limits.Exceeded.MaxFileSize FOUND\n",
                b"",
                EARLY,
                TIMEOUT,
            )),
            Failure::NotScanned
        );
    }

    #[test]
    fn command_always_alerts_on_oversized_files() {
        let options = ScanOptions {
            max_file_size: 1_000_000,
            max_database_age_days: Some(7),
        };
        let scanner = Scanner::new(IMAGE, &options, scanner_limits()).unwrap();
        let args: Vec<String> = scanner
            .sandbox()
            .podman_args("box", Path::new("quarantine/abc"))
            .unwrap()
            .into_iter()
            .map(|arg| arg.into_string().unwrap())
            .collect();
        let image_at = args.iter().position(|arg| arg == IMAGE).unwrap();
        assert_eq!(args[image_at - 1], "--entrypoint=clamscan");
        assert_eq!(
            &args[image_at + 1..],
            [
                "--no-summary",
                "--stdout",
                "--max-filesize=1000000",
                "--max-scansize=1000000",
                "--alert-exceeds-max=yes",
                "--fail-if-cvd-older-than=7",
                DEMO_PATH,
            ]
        );
        assert!(args.contains(&"--network=none".to_string()));
    }

    #[test]
    fn size_limit_must_fit_clamav() {
        for size in [0, MAX_SCANNABLE, u64::MAX] {
            let options = ScanOptions {
                max_file_size: size,
                ..ScanOptions::default()
            };
            assert!(
                Scanner::new(IMAGE, &options, scanner_limits()).is_err(),
                "{size}"
            );
        }
    }

    #[test]
    fn default_covers_the_intake_limit() {
        assert!(ScanOptions::default().max_file_size > 500_000_000);
    }
}
