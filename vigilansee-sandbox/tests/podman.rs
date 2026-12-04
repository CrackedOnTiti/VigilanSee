//! Runs real containers, with busybox standing in for a misbehaving parser.
//!
//! Ignored by default because they need Podman and the image below:
//!
//! ```text
//! podman pull docker.io/library/busybox@sha256:66a6306db78bf2dbf3487f293aa8d6990d8e506fdffab9cc43fe422becf886e4
//! cargo test -p vigilansee-sandbox -- --ignored
//! ```

use std::io::Write;
use std::process::Command;
use std::time::{Duration, Instant};

use tempfile::NamedTempFile;
use vigilansee_sandbox::{CONTAINER_PREFIX, DEMO_PATH, Failure, Limits, Sandbox, SandboxError};

const BUSYBOX: &str = "docker.io/library/busybox@sha256:66a6306db78bf2dbf3487f293aa8d6990d8e506fdffab9cc43fe422becf886e4";

fn small_limits() -> Limits {
    Limits {
        memory_bytes: 64 * 1024 * 1024,
        cpus: 1.0,
        pids: 16,
        // Generous: the limit includes container start-up, slow when tests run in parallel.
        timeout: Duration::from_secs(60),
        max_output: 1024 * 1024,
    }
}

fn demo() -> NamedTempFile {
    let mut file = NamedTempFile::new().unwrap();
    file.write_all(b"PBDEMS2\0 fake demo body").unwrap();
    file.flush().unwrap();
    file
}

/// Runs `script` with `sh -c` in the sandbox, on a small fake demo.
fn run_with(limits: Limits, script: &str) -> Result<String, SandboxError> {
    let sandbox = Sandbox::new(
        BUSYBOX,
        vec!["sh".into(), "-c".into(), script.into()],
        limits,
    )
    .unwrap();
    let demo = demo();
    sandbox
        .run(demo.path())
        .map(|out| String::from_utf8(out).unwrap())
}

fn run(script: &str) -> Result<String, SandboxError> {
    run_with(small_limits(), script)
}

fn rejected(result: Result<String, SandboxError>) -> Failure {
    match result {
        Err(SandboxError::Rejected(failure)) => failure,
        other => panic!("expected a rejection, got {other:?}"),
    }
}

/// Sandbox containers still present whose command contains `marker`. Tests run in parallel,
/// so each test looks only for its own container.
fn leftover_containers(marker: &str) -> String {
    let output = Command::new("podman")
        .args([
            "ps",
            "--all",
            "--no-trunc",
            "--format={{.Names}} {{.Command}}",
        ])
        .output()
        .unwrap();
    String::from_utf8(output.stdout)
        .unwrap()
        .lines()
        .filter(|line| line.starts_with(CONTAINER_PREFIX) && line.contains(marker))
        .collect::<Vec<_>>()
        .join(",")
}

#[test]
#[ignore = "needs Podman and the pinned busybox image"]
fn returns_standard_output_and_discards_standard_error() {
    let output = run("echo result; echo 76561198000000000 >&2").unwrap();
    assert_eq!(output, "result\n");
}

#[test]
#[ignore = "needs Podman and the pinned busybox image"]
fn container_is_locked_down() {
    let output = run(
        "id -u; id -g; grep -E '^(CapEff|NoNewPrivs|Seccomp):' /proc/self/status; ulimit -c; \
         cat /sys/fs/cgroup/memory.max /sys/fs/cgroup/memory.swap.max /sys/fs/cgroup/pids.max; \
         env | grep -v -E '^(PATH|HOME|HOSTNAME|TERM|container|PWD|SHLVL)=' | sort",
    )
    .unwrap();
    let lines: Vec<&str> = output.lines().collect();
    assert_eq!(lines[0], "65534", "uid");
    assert_eq!(lines[1], "65534", "gid");
    assert_eq!(lines[2], "CapEff:\t0000000000000000");
    assert_eq!(lines[3], "NoNewPrivs:\t1");
    assert_eq!(lines[4], "Seccomp:\t2", "seccomp filter active");
    assert_eq!(lines[5], "0", "core dumps disabled");
    assert_eq!(lines[6], "67108864", "memory limit");
    assert_eq!(lines[7], "0", "no swap");
    assert_eq!(lines[8], "16", "process limit");
    assert_eq!(
        lines.len(),
        9,
        "unexpected environment variables: {:?}",
        &lines[9..]
    );
}

#[test]
#[ignore = "needs Podman and the pinned busybox image"]
fn demo_is_readable_but_nothing_is_writable() {
    let output = run(&format!(
        "head -c 7 {DEMO_PATH}; echo; \
         (echo x >> {DEMO_PATH}) 2>/dev/null && echo demo-writable; \
         touch /x 2>/dev/null && echo root-writable; \
         touch /tmp/x 2>/dev/null && echo tmp-writable; \
         touch /input/x 2>/dev/null && echo input-writable; \
         echo done"
    ))
    .unwrap();
    assert_eq!(output, "PBDEMS2\ndone\n");
}

#[test]
#[ignore = "needs Podman and the pinned busybox image"]
fn no_network() {
    let output = run(
        "wget -q -T 2 -O- http://1.1.1.1 >/dev/null 2>&1 && echo reached-ip; \
         nslookup example.com >/dev/null 2>&1 && echo resolved; \
         ls /sys/class/net; echo done",
    )
    .unwrap();
    assert_eq!(output, "lo\ndone\n", "only loopback, nothing reachable");
}

#[test]
#[ignore = "needs Podman and the pinned busybox image"]
fn crash_is_rejected_with_its_code() {
    assert_eq!(rejected(run("exit 3")), Failure::Exited(3));
}

#[test]
#[ignore = "needs Podman and the pinned busybox image"]
fn segfault_is_rejected() {
    // PID 1 ignores signals it has no handler for, so the crash happens in a child.
    assert_eq!(
        rejected(run("sh -c 'kill -SEGV $$'; exit $?")),
        Failure::Signalled(11)
    );
}

#[test]
#[ignore = "needs Podman and the pinned busybox image"]
fn memory_limit_kills_the_parser() {
    // `tail` keeps everything since the last newline, and /dev/zero has none.
    assert_eq!(
        rejected(run("head -c 500m /dev/zero | tail")),
        Failure::Killed
    );
}

#[test]
#[ignore = "needs Podman and the pinned busybox image"]
fn process_limit_stops_a_fork_bomb() {
    // Without the limit this loop runs until the timeout. With it, busybox sh fails to fork
    // and exits with code 2.
    let started = Instant::now();
    assert_eq!(
        rejected(run("while true; do sleep 30 & done")),
        Failure::Exited(2)
    );
    assert!(
        started.elapsed() < Duration::from_secs(30),
        "{:?}",
        started.elapsed()
    );
}

#[test]
#[ignore = "needs Podman and the pinned busybox image"]
fn hang_times_out_and_the_container_is_removed() {
    let limits = Limits {
        timeout: Duration::from_secs(5),
        ..small_limits()
    };
    let started = Instant::now();
    assert_eq!(rejected(run_with(limits, "sleep 601")), Failure::TimedOut);
    assert!(
        started.elapsed() < Duration::from_secs(30),
        "{:?}",
        started.elapsed()
    );
    assert_eq!(leftover_containers("sleep 601"), "");
}

#[test]
#[ignore = "needs Podman and the pinned busybox image"]
fn endless_output_is_cut_off_and_the_container_is_removed() {
    assert_eq!(
        rejected(run("yes endless-output")),
        Failure::OutputTooLarge { limit: 1024 * 1024 }
    );
    assert_eq!(leftover_containers("endless-output"), "");
}

#[test]
#[ignore = "needs Podman and the pinned busybox image"]
fn output_at_the_limit_is_accepted() {
    let limits = Limits {
        max_output: 1000,
        ..small_limits()
    };
    assert_eq!(
        run_with(limits.clone(), "head -c 1000 /dev/zero")
            .unwrap()
            .len(),
        1000
    );
    assert_eq!(
        rejected(run_with(limits, "head -c 1001 /dev/zero")),
        Failure::OutputTooLarge { limit: 1000 }
    );
}

#[test]
#[ignore = "needs Podman and the pinned busybox image"]
fn missing_image_is_a_podman_error_not_a_rejection() {
    let missing = "docker.io/library/busybox@sha256:0000000000000000000000000000000000000000000000000000000000000000";
    let sandbox = Sandbox::new(missing, vec!["true".into()], small_limits()).unwrap();
    let demo = demo();
    assert!(matches!(
        sandbox.run(demo.path()),
        Err(SandboxError::Podman { code: Some(125) })
    ));
}
