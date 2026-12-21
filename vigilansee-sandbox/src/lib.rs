//! Sandbox launcher: runs one quarantined demo through the parser in a throwaway container.
//!
//! See `docs/explanation/threat-model-demo-intake.md`.
//! The launcher runs on the host and calls the `podman` command line. It never gives a
//! container the Podman socket, never passes secrets or environment variables, and never
//! parses demo bytes itself.
//!
//! Each demo gets its own container: no network, read-only root filesystem, no capabilities,
//! `nobody` user, no new privileges, default seccomp profile, memory, CPU and process limits,
//! no core dumps, no container logs. The demo is the only mount, read-only, at [`DEMO_PATH`].
//!
//! The result is the container's standard output, capped at [`Limits::max_output`]. It is
//! **untrusted**: a compromised parser can print anything. Checking it is the caller's job.
//! Parser standard error is discarded. Scanner diagnostics are bounded and checked in memory.
//!
//! Exit codes 125 to 127 normally come from Podman itself and are reported as
//! [`SandboxError::Podman`], not as a fault of the demo. A malicious parser can fake them, so
//! a caller retrying on `Podman` errors must cap the number of retries.
//!
//! The [`scan`] module runs ClamAV in the same kind of container (threat model T10).

pub mod scan;

use std::ffi::OsString;
use std::fmt;
use std::io::{self, Read};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

/// Where the demo appears inside the container.
pub const DEMO_PATH: &str = "/input/demo";
/// Prefix of every container name, to find leftovers with `podman ps -a`.
pub const CONTAINER_PREFIX: &str = "vigilansee-sandbox-";

/// Extra time given to Podman's own `--timeout`, which only backs up the launcher's timer.
const PODMAN_TIMEOUT_GRACE: Duration = Duration::from_secs(10);
const POLL_INTERVAL: Duration = Duration::from_millis(25);
// Rootless Podman can contend for storage locks when several containers exit at once.
const CLEANUP_TIMEOUT: Duration = Duration::from_secs(10);

/// Resource limits for one container. Tune the defaults on representative demos.
#[derive(Debug, Clone, PartialEq)]
pub struct Limits {
    /// Memory limit. Swap is set to the same value, so the container cannot swap.
    pub memory_bytes: u64,
    pub cpus: f64,
    pub pids: u32,
    pub timeout: Duration,
    /// Largest accepted standard output, in bytes.
    pub max_output: usize,
}

impl Default for Limits {
    fn default() -> Self {
        Limits {
            memory_bytes: 4 * 1024 * 1024 * 1024,
            cpus: 2.0,
            pids: 64,
            timeout: Duration::from_secs(10 * 60),
            max_output: 200 * 1024 * 1024,
        }
    }
}

/// Why the run counts against the demo.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Failure {
    /// The program in the container exited with this non-zero code.
    Exited(i32),
    /// Exit code 137: killed by SIGKILL, in practice the memory limit.
    Killed,
    /// Ended by this signal (exit code 128 + signal), for example 11 for a segmentation fault.
    Signalled(i32),
    TimedOut,
    OutputTooLarge {
        limit: usize,
    },
    /// The malware scanner matched this signature (sanitised, at most 128 characters).
    Infected {
        signature: String,
    },
    /// The scanner could not vouch for the file: over its size limits, outdated signatures,
    /// or an unexpected answer. Keep the demo in quarantine for a retry.
    NotScanned,
}

impl fmt::Display for Failure {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Failure::Exited(code) => write!(f, "exited with code {code}"),
            Failure::Killed => write!(f, "killed (memory limit)"),
            Failure::Signalled(signal) => write!(f, "ended by signal {signal}"),
            Failure::TimedOut => write!(f, "timed out"),
            Failure::OutputTooLarge { limit } => write!(f, "output larger than {limit} bytes"),
            Failure::Infected { signature } => write!(f, "malware signature {signature}"),
            Failure::NotScanned => write!(f, "could not be scanned"),
        }
    }
}

#[derive(Debug)]
pub enum SandboxError {
    /// The demo made the parser or the scanner fail. Reject the demo.
    Rejected(Failure),
    /// Podman failed (missing image, bad configuration...). Not the demo's fault.
    /// `code` is `None` when the `podman` process itself was killed by a signal.
    Podman { code: Option<i32> },
    /// The launcher could not start `podman`, or the configuration is invalid.
    Io(io::Error),
}

impl fmt::Display for SandboxError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            SandboxError::Rejected(failure) => write!(f, "rejected: {failure}"),
            SandboxError::Podman { code: Some(code) } => {
                write!(f, "podman failed with code {code}")
            }
            SandboxError::Podman { code: None } => write!(f, "podman was killed"),
            SandboxError::Io(err) => write!(f, "sandbox I/O error: {err}"),
        }
    }
}

impl std::error::Error for SandboxError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            SandboxError::Io(err) => Some(err),
            _ => None,
        }
    }
}

impl From<io::Error> for SandboxError {
    fn from(err: io::Error) -> Self {
        SandboxError::Io(err)
    }
}

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, message)
}

/// A parser image, its command, and the limits. Build once, call [`Sandbox::run`] per demo.
#[derive(Debug, Clone)]
pub struct Sandbox {
    podman: PathBuf,
    image: String,
    entrypoint: Option<String>,
    scan_workspace: bool,
    command: Vec<String>,
    limits: Limits,
}

/// A container that ran to completion: its raw exit code and capped standard output.
pub(crate) struct Finished {
    pub(crate) code: Option<i32>,
    pub(crate) stdout: Vec<u8>,
    pub(crate) diagnostics: Vec<u8>,
    pub(crate) elapsed: Duration,
}

impl Sandbox {
    /// `image` must be pinned by digest (`name@sha256:...`), so that a re-tagged image cannot
    /// replace the parser. The image must already be present: the launcher never pulls.
    /// `command` runs inside the container and should read the demo from [`DEMO_PATH`].
    pub fn new(image: impl Into<String>, command: Vec<String>, limits: Limits) -> io::Result<Self> {
        let image = image.into();
        let pinned = image.split_once("@sha256:").is_some_and(|(name, digest)| {
            !name.is_empty() && digest.len() == 64 && digest.bytes().all(|b| b.is_ascii_hexdigit())
        });
        if !pinned {
            return Err(invalid("parser image must be pinned by sha256 digest"));
        }
        if command.is_empty() {
            return Err(invalid("parser command must not be empty"));
        }
        if limits.memory_bytes == 0
            || !limits.cpus.is_finite()
            || limits.cpus <= 0.0
            || limits.pids == 0
            || limits.timeout.is_zero()
        {
            return Err(invalid("sandbox limits must be positive"));
        }
        Ok(Sandbox {
            podman: PathBuf::from("podman"),
            image,
            entrypoint: None,
            scan_workspace: false,
            command,
            limits,
        })
    }

    /// Replace the image's entrypoint, for images that start with a setup script.
    pub fn with_entrypoint(mut self, entrypoint: impl Into<String>) -> Self {
        self.entrypoint = Some(entrypoint.into());
        self
    }

    /// Use another `podman` executable than the one on `PATH`.
    pub fn with_podman(mut self, podman: impl Into<PathBuf>) -> Self {
        self.podman = podman.into();
        self
    }

    fn with_scan_workspace(mut self) -> Self {
        self.scan_workspace = true;
        self
    }

    pub fn limits(&self) -> &Limits {
        &self.limits
    }

    /// The arguments given to `podman` for one run. Public so that a failing run can be
    /// reproduced by hand, on a public demo.
    pub fn podman_args(&self, container_name: &str, demo: &Path) -> io::Result<Vec<OsString>> {
        let demo = std::path::absolute(demo)?;
        let demo = demo
            .to_str()
            .ok_or_else(|| invalid("demo path must be valid UTF-8"))?;
        // `--mount` is a comma-separated list: a comma in the path would add options.
        if demo.contains(',') {
            return Err(invalid("demo path must not contain a comma"));
        }
        let limits = &self.limits;
        let podman_timeout = limits
            .timeout
            .saturating_add(PODMAN_TIMEOUT_GRACE)
            .as_secs()
            .max(1);
        let mut args: Vec<OsString> = [
            "run".to_string(),
            "--rm".to_string(),
            format!("--name={container_name}"),
            "--pull=never".to_string(),
            "--network=none".to_string(),
            "--http-proxy=false".to_string(),
            "--read-only".to_string(),
            "--read-only-tmpfs=false".to_string(),
            "--image-volume=ignore".to_string(),
            "--cap-drop=all".to_string(),
            "--security-opt=no-new-privileges".to_string(),
            // Map the service user to nobody inside the rootless container, so a private
            // owner-read-only quarantine file can be read through the single bind mount.
            "--userns=keep-id:uid=65534,gid=65534".to_string(),
            "--user=65534:65534".to_string(),
            format!("--memory={}", limits.memory_bytes),
            format!("--memory-swap={}", limits.memory_bytes),
            format!("--cpus={}", limits.cpus),
            format!("--pids-limit={}", limits.pids),
            "--ulimit=core=0".to_string(),
            "--log-driver=none".to_string(),
            format!("--timeout={podman_timeout}"),
            format!("--mount=type=bind,src={demo},dst={DEMO_PATH},ro=true"),
        ]
        .into_iter()
        .map(OsString::from)
        .collect();
        if self.scan_workspace {
            args.push("--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777".into());
        }
        if let Some(entrypoint) = &self.entrypoint {
            args.push(format!("--entrypoint={entrypoint}").into());
        }
        args.push(OsString::from(&self.image));
        args.extend(self.command.iter().map(OsString::from));
        Ok(args)
    }

    /// Runs the parser on one demo and returns its standard output, which is untrusted.
    ///
    /// On a timeout or an output overflow the container is removed by name, because
    /// stopping the `podman` client alone leaves it running.
    pub fn run(&self, demo: &Path) -> Result<Vec<u8>, SandboxError> {
        let finished = self.execute(demo)?;
        classify(finished.code, finished.elapsed, self.limits.timeout).map(|()| finished.stdout)
    }

    /// Runs the container and returns its exit code and output without judging them.
    /// Timeouts and oversized output are still errors, and the container is removed.
    pub(crate) fn execute(&self, demo: &Path) -> Result<Finished, SandboxError> {
        let name = unique_container_name();
        let args = self.podman_args(&name, demo)?;
        let mut child = Command::new(&self.podman)
            .args(&args)
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(if self.scan_workspace {
                Stdio::piped()
            } else {
                Stdio::null()
            })
            .spawn()?;

        let stdout = child.stdout.take().expect("stdout is piped");
        let overflow = Arc::new(AtomicBool::new(false));
        let reader = spawn_capped_reader(stdout, self.limits.max_output, Arc::clone(&overflow));
        let diagnostics = child.stderr.take().map(|stderr| {
            spawn_capped_reader(stderr, self.limits.max_output, Arc::clone(&overflow))
        });

        let started = Instant::now();
        let mut status = None;
        let status = loop {
            if overflow.load(Ordering::SeqCst) {
                self.stop(child, &name);
                return Err(SandboxError::Rejected(Failure::OutputTooLarge {
                    limit: self.limits.max_output,
                }));
            }
            if status.is_none() {
                status = match child.try_wait() {
                    Ok(status) => status,
                    Err(error) => {
                        self.stop(child, &name);
                        return Err(error.into());
                    }
                };
            }
            let finished = status.filter(|_| {
                reader.is_finished()
                    && diagnostics
                        .as_ref()
                        .is_none_or(|reader| reader.is_finished())
            });
            let remaining = self.limits.timeout.saturating_sub(started.elapsed());
            if remaining.is_zero() {
                self.stop(child, &name);
                return Err(SandboxError::Rejected(Failure::TimedOut));
            }
            if let Some(status) = finished {
                break status;
            }
            thread::sleep(poll_delay(remaining));
        };

        let output = finish_reader(reader)?;
        let diagnostics = diagnostics
            .map(finish_reader)
            .transpose()?
            .unwrap_or_default();
        if overflow.load(Ordering::SeqCst) {
            self.stop(child, &name);
            return Err(SandboxError::Rejected(Failure::OutputTooLarge {
                limit: self.limits.max_output,
            }));
        }
        Ok(Finished {
            code: status.code(),
            stdout: output,
            diagnostics,
            elapsed: started.elapsed(),
        })
    }

    /// Stops the client, then removes the container. If removal fails, Podman's own
    /// `--timeout` still ends the container later.
    fn stop(&self, mut child: Child, name: &str) {
        let deadline = Instant::now() + CLEANUP_TIMEOUT;
        let _ = child.kill();
        reap_before(child, deadline);
        let cleanup = Command::new(&self.podman)
            .args(["rm", "--force", "--ignore", "--time=0", name])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn();
        if let Ok(cleanup) = cleanup {
            reap_before(cleanup, deadline);
        }
    }
}

// Leave time to observe completion before the deadline. A late poll cannot
// tell whether the client and both readers actually finished in time.
fn poll_delay(remaining: Duration) -> Duration {
    let half = (remaining / 2).clamp(Duration::from_millis(1), POLL_INTERVAL);
    remaining.min(half)
}

fn reap_before(mut child: Child, deadline: Instant) {
    loop {
        match child.try_wait() {
            Ok(Some(_)) => return,
            Ok(None) if Instant::now() < deadline => thread::sleep(POLL_INTERVAL),
            _ => break,
        }
    }

    let _ = child.kill();
    // A slow runtime must not block the caller or leave a child unreaped.
    thread::spawn(move || {
        let _ = child.wait();
    });
}

fn finish_reader(reader: thread::JoinHandle<io::Result<Vec<u8>>>) -> io::Result<Vec<u8>> {
    reader
        .join()
        .map_err(|_| io::Error::other("output reader panicked"))?
}

/// Reads at most `limit + 1` bytes, then raises `overflow` and stops reading.
fn spawn_capped_reader(
    source: impl Read + Send + 'static,
    limit: usize,
    overflow: Arc<AtomicBool>,
) -> thread::JoinHandle<io::Result<Vec<u8>>> {
    thread::spawn(move || {
        let mut output = Vec::new();
        let read = source
            .take((limit as u64).saturating_add(1))
            .read_to_end(&mut output);
        if output.len() > limit {
            overflow.store(true, Ordering::SeqCst);
            output.clear();
        }
        read.map(|_| output)
    })
}

/// Turns Podman's exit code into a result. `elapsed` separates Podman's own timeout (which
/// exits with 127) from a missing command (also 127).
pub(crate) fn classify(
    code: Option<i32>,
    elapsed: Duration,
    timeout: Duration,
) -> Result<(), SandboxError> {
    let failure = match code {
        Some(0) => return Ok(()),
        Some(126 | 127) if elapsed >= timeout => Failure::TimedOut,
        Some(code @ (125..=127 | i32::MIN..0)) => {
            return Err(SandboxError::Podman { code: Some(code) });
        }
        None => return Err(SandboxError::Podman { code: None }),
        Some(137) => Failure::Killed,
        Some(code @ 129..=192) => Failure::Signalled(code - 128),
        Some(code) => Failure::Exited(code),
    };
    Err(SandboxError::Rejected(failure))
}

fn unique_container_name() -> String {
    static COUNTER: AtomicU64 = AtomicU64::new(0);
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let count = COUNTER.fetch_add(1, Ordering::Relaxed);
    format!("{CONTAINER_PREFIX}{}-{nanos}-{count}", std::process::id())
}

#[cfg(test)]
mod tests {
    use super::*;

    const IMAGE: &str = "docker.io/library/busybox@sha256:66a6306db78bf2dbf3487f293aa8d6990d8e506fdffab9cc43fe422becf886e4";

    fn sandbox() -> Sandbox {
        Sandbox::new(
            IMAGE,
            vec!["parse".into(), DEMO_PATH.into()],
            Limits::default(),
        )
        .unwrap()
    }

    fn args(sandbox: &Sandbox, demo: &str) -> Vec<String> {
        sandbox
            .podman_args("box", Path::new(demo))
            .unwrap()
            .into_iter()
            .map(|arg| arg.into_string().unwrap())
            .collect()
    }

    #[test]
    fn defaults_are_the_adr_proposals() {
        let limits = Limits::default();
        assert_eq!(limits.memory_bytes, 4 << 30);
        assert_eq!(limits.cpus, 2.0);
        assert_eq!(limits.pids, 64);
        assert_eq!(limits.timeout, Duration::from_secs(600));
        assert_eq!(limits.max_output, 200 << 20);
    }

    #[test]
    fn every_hardening_flag_is_passed() {
        let args = args(&sandbox(), "quarantine/abc");
        for flag in [
            "--rm",
            "--name=box",
            "--pull=never",
            "--network=none",
            "--http-proxy=false",
            "--read-only",
            "--read-only-tmpfs=false",
            "--image-volume=ignore",
            "--cap-drop=all",
            "--security-opt=no-new-privileges",
            "--userns=keep-id:uid=65534,gid=65534",
            "--user=65534:65534",
            "--memory=4294967296",
            "--memory-swap=4294967296",
            "--cpus=2",
            "--pids-limit=64",
            "--ulimit=core=0",
            "--log-driver=none",
            "--timeout=610",
        ] {
            assert!(args.iter().any(|arg| arg == flag), "missing {flag}");
        }
        let mount = args.iter().find(|arg| arg.starts_with("--mount=")).unwrap();
        assert!(mount.ends_with(",dst=/input/demo,ro=true"), "{mount}");
        assert_eq!(
            args.iter()
                .filter(|arg| arg.starts_with("--mount") || *arg == "-v")
                .count(),
            1,
            "the demo is the only mount"
        );
    }

    #[test]
    fn nothing_from_the_host_leaks_in() {
        let args = args(&sandbox(), "quarantine/abc");
        for forbidden in [
            "--env",
            "-e",
            "--env-host",
            "--privileged",
            "--network=host",
        ] {
            assert!(
                !args.iter().any(|arg| arg.starts_with(forbidden)),
                "{forbidden}"
            );
        }
        assert!(!args.iter().any(|arg| arg.contains("podman.sock")));
    }

    #[test]
    fn image_and_command_come_last() {
        let args = args(&sandbox(), "quarantine/abc");
        assert_eq!(&args[args.len() - 3..], [IMAGE, "parse", DEMO_PATH]);
    }

    #[test]
    fn image_must_be_pinned_by_digest() {
        for image in [
            "docker.io/library/busybox:1.37",
            "busybox",
            "@sha256:66a6306db78bf2dbf3487f293aa8d6990d8e506fdffab9cc43fe422becf886e4",
            "busybox@sha256:short",
            "busybox@sha256:zz6306db78bf2dbf3487f293aa8d6990d8e506fdffab9cc43fe422becf886e4",
        ] {
            assert!(
                Sandbox::new(image, vec!["x".into()], Limits::default()).is_err(),
                "{image}"
            );
        }
    }

    #[test]
    fn rejects_empty_command_and_zero_limits() {
        assert!(Sandbox::new(IMAGE, vec![], Limits::default()).is_err());
        let zero_memory = Limits {
            memory_bytes: 0,
            ..Limits::default()
        };
        assert!(Sandbox::new(IMAGE, vec!["x".into()], zero_memory).is_err());
        let nan_cpus = Limits {
            cpus: f64::NAN,
            ..Limits::default()
        };
        assert!(Sandbox::new(IMAGE, vec!["x".into()], nan_cpus).is_err());
    }

    #[test]
    fn a_comma_in_the_path_cannot_add_mount_options() {
        let result = sandbox().podman_args("box", Path::new("quarantine/x,ro=false,dst=/etc"));
        assert!(result.is_err());
    }

    #[test]
    fn exit_codes_are_classified() {
        let timeout = Duration::from_secs(10);
        let early = Duration::from_secs(1);
        let late = Duration::from_secs(11);
        let rejected = |code, elapsed| match classify(code, elapsed, timeout) {
            Err(SandboxError::Rejected(failure)) => Some(failure),
            _ => None,
        };
        assert!(classify(Some(0), early, timeout).is_ok());
        assert_eq!(rejected(Some(3), early), Some(Failure::Exited(3)));
        assert_eq!(rejected(Some(137), early), Some(Failure::Killed));
        assert_eq!(rejected(Some(139), early), Some(Failure::Signalled(11)));
        assert_eq!(rejected(Some(127), late), Some(Failure::TimedOut));
        for code in [Some(125), Some(126), Some(127), Some(-1), None] {
            assert!(
                matches!(
                    classify(code, early, timeout),
                    Err(SandboxError::Podman { .. })
                ),
                "{code:?}"
            );
        }
    }

    #[test]
    fn polls_again_before_the_deadline() {
        // Simulate the clock so scheduler delays cannot affect this test.
        let timeout = Duration::from_millis(117);
        let finished = Duration::from_millis(106);
        let mut elapsed = Duration::ZERO;
        while elapsed < finished {
            let delay = poll_delay(timeout - elapsed);
            assert!(!delay.is_zero() && delay <= POLL_INTERVAL);
            elapsed += delay;
        }
        assert!(elapsed < timeout);
        assert_eq!(poll_delay(Duration::from_secs(1)), POLL_INTERVAL);
        let last = Duration::from_micros(300);
        assert_eq!(poll_delay(last), last);
    }

    #[cfg(unix)]
    #[test]
    fn client_exit_does_not_finish_the_job_while_stdout_is_still_open() {
        use std::{fs, os::unix::fs::PermissionsExt};

        let test_dir = tempfile::tempdir().unwrap();
        let runtime = test_dir.path().join("runtime");
        fs::write(
            &runtime,
            "#!/bin/sh\nif [ \"$1\" = run ]; then sleep 0.5 & fi\n",
        )
        .unwrap();
        fs::set_permissions(&runtime, fs::Permissions::from_mode(0o700)).unwrap();
        let launcher = Sandbox::new(
            IMAGE,
            vec!["parse".into()],
            Limits {
                timeout: Duration::from_millis(100),
                ..Limits::default()
            },
        )
        .unwrap()
        .with_podman(runtime);
        assert!(matches!(
            launcher.run(&test_dir.path().join("demo")),
            Err(SandboxError::Rejected(Failure::TimedOut))
        ));
    }

    #[test]
    fn capped_reader_flags_overflow() {
        let overflow = Arc::new(AtomicBool::new(false));
        let reader = spawn_capped_reader(io::repeat(b'x'), 100, Arc::clone(&overflow));
        let output = reader.join().unwrap().unwrap();
        assert!(overflow.load(Ordering::SeqCst));
        assert!(output.is_empty(), "overflowing output is not returned");

        let overflow = Arc::new(AtomicBool::new(false));
        let reader = spawn_capped_reader(&b"exactly ten"[..10], 10, Arc::clone(&overflow));
        assert_eq!(reader.join().unwrap().unwrap(), b"exactly te");
        assert!(!overflow.load(Ordering::SeqCst));
    }

    #[test]
    fn container_names_are_unique_and_prefixed() {
        let first = unique_container_name();
        let second = unique_container_name();
        assert_ne!(first, second);
        assert!(first.starts_with(CONTAINER_PREFIX));
    }
}
