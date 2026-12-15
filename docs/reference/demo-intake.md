---
title: Demo intake
status: draft
last_reviewed: 2026-12-15
---

# Demo intake

> This draft covers the parts of #88 that are in place. See the [threat model](../explanation/threat-model-demo-intake.md) for the risks. The team is preparing ADR 0008 in [#121](https://github.com/CrackedOnTiti/VigilanSee/issues/121). See the [decision record](../explanation/decisions/README.md) for published decisions. Update this page when you change intake or the sandbox. See [Run the demo intake tests](../how-to/run-the-demo-intake-tests.md).

The intake starts at `incoming/`. The service still needs to call these steps. The first scheduler implementation is under review in PR #124.

## Progress on #88

| Step | What | Where | Status |
|---|---|---|---|
| 0 | Threat model; decision record ADR 0008 | `docs/explanation/` | The team is reviewing the threat model and preparing ADR 0008 (#121). |
| 1 | CI checks and tests every crate | PR #108 | Merged into `dev` |
| 2 | Claim the file, validate it and publish it to quarantine | `vigilansee-intake` | Built |
| 3 | One throwaway container per demo | `vigilansee-sandbox` | Built |
| 3b | Malware scan with ClamAV | `vigilansee-sandbox::scan` | Built |
| 4 | Parser in the sandbox, output checks, pseudonymisation | | Waiting for the extracted fields (PR #91) |
| 5 | Database tables and purge | | Waiting for the schema (data model proposed in PR #104) and a key holder |
| 6 | Hugging Face sync | | Blocked by #44 |
| 7 | Remove the old `vigilansee-parser` | | Last |

## Pipeline

```mermaid
flowchart LR
    incoming["incoming/<name>"] -- "Intake::admit" --> quarantine["quarantine/<sha256><br/>read-only copy"]
    quarantine -- "Scanner::scan" --> scanned{clean?}
    scanned -- yes --> parse["Sandbox::run<br/>parser, step 4"]
    parse -- "stdout, untrusted" --> next["checks, pseudonymisation,<br/>database (steps 4-5)"]
    incoming -. "Rejected(reason)" .-> rejected["rejected/<claim>/"]
    scanned -. "NotScanned" .-> retry["keep in quarantine for retry"]
    scanned -. "Infected" .-> later["scan or parse refusal (caller)"]
    parse -. "Rejected(failure)" .-> later
```

Every step answers in one of two ways, and the caller must treat them differently:

| Answer | Meaning | What the caller does |
|---|---|---|
| `Rejected(...)` | Intake, scan or parse refused the input | Intake records refusals of claimed files. The caller handles refusals from scan and parse. |
| `Io(...)` or `Podman { .. }` | Our side failed (disk, permissions, missing image) | Retry with a limit. Intake can retry an unfinished claim. |

A parser can fake Podman's exit codes 125 to 127 to look like our failure, so retries must be capped.

No step puts the original file name in an error, because names can contain Steam IDs (threat model T7).

## `vigilansee-intake`

Moves a submission out of `incoming/` before validating it. An accepted file goes into quarantine under its SHA-256. A refused file and its reason go into `rejected/`.

```rust
let intake = Intake::new("incoming", "quarantine", "rejected", 500_000_000)?;
let admitted = intake.admit(OsStr::new("match.dem"))?; // admitted.sha256, .size, .path
```

Checks, in order:
1. **Name:** one plain file name. Refused: `..`, `a/b`, absolute paths, drive letters, names starting with `.`.
2. **Claim:** rename the input to `rejected/.pending/<claim>/input`. A second worker can no longer claim that directory entry.
3. **File type:** regular file only. On Unix, open with `O_NOFOLLOW | O_NONBLOCK` and check the device, inode and link count.
4. **Size:** refuse empty files and files over the limit.
5. **Copy:** copy and hash up to limit + 1 bytes. Check the copied header for `PBDEMS2\0` and verify that the source size and modification time did not change.
6. **Store:** make the copy read-only (`0400` on Unix), sync it and publish it at `quarantine/<sha256>` without replacing an existing file.

| `Reason` | When |
|---|---|
| `InvalidName` | step 1 |
| `NotRegularFile` | link, folder, named pipe, socket, device, or hard-linked file |
| `Empty`, `TooLarge { limit }` | step 4, or the file grew during the copy |
| `NotCs2Demo` | does not start with `PBDEMS2\0`, including files shorter than 8 bytes |
| `Source1Demo` | starts with `HL2DEMO\0` (CS:GO) |
| `Compressed(format)` | gzip, bzip2, zstd, xz, zip, 7z or rar signature |
| `ChangedDuringCopy` | step 5, or a different file was opened than inspected |
| `Duplicate { sha256 }` | the same bytes are already in quarantine |

Publish complete uploads by renaming them from a hidden temporary name. `incoming/` and `rejected/` must be on the same filesystem. All three directories must be disjoint. Only the intake service should have write access to `quarantine/` and `rejected/`.

On Unix, [intake](../../vigilansee-intake/src/lib.rs) syncs the claim directory and `incoming/` before processing the claimed file. Recovery repeats both syncs. If either fails, the claim stays in `.pending/`.

Intake also syncs the quarantine directory even when the hash already exists. If that sync fails, the claim stays in `.pending/`. A retry reports a duplicate only after the sync succeeds.

When intake refuses a claimed file, it publishes `input` and `reason.txt` together under `rejected/<claim>/`. On startup, `recover_pending()` can retry claims that remain in `.pending/`. Run it before starting intake workers. Resuming work after publication to quarantine needs a separate record of which demos still need processing.

Deployment notes:
- No per-tester quota: it needs the submitter's identity (`SUBMITTER.daily_limit` in the data model proposed in PR #104).
- `noexec` is a property of the quarantine volume, set where it is mounted.
- Near duplicates (same match, different bytes) need the parsed match: step 4.

## `vigilansee-sandbox`

Runs one program on one quarantined demo, in a container started for that demo and removed after it.

```rust
let sandbox = Sandbox::new(image_pinned_by_digest, command, Limits::default())?;
let stdout: Vec<u8> = sandbox.run(&admitted.path)?; // untrusted
```

The launcher runs on the host and calls the `podman` command line. No container receives the Podman socket, which would mean full control of Podman (threat model T9). `Sandbox::podman_args` returns the exact arguments, to reproduce a run by hand on a public demo.

### Container options

| Option | Effect | Threat |
|---|---|---|
| `--rm`, `--name=vigilansee-sandbox-<pid>-<time>-<n>` | removed after the run; the name lets the launcher remove it if it must stop it | T2 |
| `--pull=never` | the image must already be present; nothing is downloaded at run time | T2 |
| image pinned by `@sha256:` | a re-tagged image cannot replace the program; `Sandbox::new` refuses unpinned images | T2 |
| `--network=none` | only a loopback interface | T2, T7 |
| `--read-only`, `--read-only-tmpfs=false`, `--image-volume=ignore` | read-only root filesystem without writable temporary mounts or image-declared volumes | T2 |
| `--cap-drop=all`, `--security-opt=no-new-privileges` | no capabilities, no way to gain any | T2 |
| `--userns=keep-id:uid=65534,gid=65534`, `--user=65534:65534` | rootless Podman maps the service account to `nobody` so it can read the single owner-only bind mount | T2, T4 |
| `--http-proxy=false` | Podman does not automatically pass host proxy variables into the container | T7 |
| `--memory`, `--memory-swap` (same value) | memory limit, no swap | T2, T3 |
| `--cpus`, `--pids-limit` | CPU and process limits (fork bombs) | T2 |
| `--timeout` | Podman's own time limit, 10 s after the launcher's | T2 |
| `--ulimit=core=0`, `--log-driver=none` | no core dumps, no container logs that could keep Steam IDs | T7 |
| `--mount=type=bind,...,dst=/input/demo,ro=true` | the demo is the only mount, read-only. Paths with a comma are refused, since they would add mount options | T4 |
| default seccomp profile | kept: not overridden | T2 |

Standard input stays empty. The parser drops stderr. The scanner adds a 64 MiB memory-backed workspace at `/tmp` with execution, devices and setuid disabled. Scanner diagnostics are read with the same cap as stdout and checked in memory. Before the deadline, the launcher must confirm that the client has exited and all output readers have finished. It polls more often near the deadline. A late wake-up can still cause a timeout. On timeout or output overflow, it gives the client and container removal a shared cleanup budget of ten seconds. Podman's own container deadline remains the fallback if cleanup fails.

### `Limits`

| Field | Default | Scanner (`scan::scanner_limits`) |
|---|---|---|
| `memory_bytes` | 4 GiB | 2 GiB |
| `cpus` | 2 | 2 |
| `pids` | 64 | 64 |
| `timeout` | 10 min, **including container start-up** | 5 min |
| `max_output` | 200 MiB | 64 KiB |

A full map takes about 2 GB of RAM to parse (architecture page in PR #104), so the 4 GiB default leaves room. To tune on real demos.

### `Failure` (why processing stopped)

| `Failure` | When |
|---|---|
| `Exited(code)` | non-zero exit |
| `Killed` | exit 137, in practice the memory limit |
| `Signalled(signal)` | exit 128 + signal, for example 11 for a segmentation fault |
| `TimedOut` | the launcher deadline expired and cleanup was requested |
| `OutputTooLarge { limit }` | more than `max_output` bytes; the launcher requests container removal |
| `Infected { signature }` | ClamAV matched a signature (name sanitised, at most 128 characters) |
| `NotScanned` | Keep the file in quarantine and retry the scan. |

### Found while testing (rootless Podman, cgroup v2)

The [Podman tests](../../vigilansee-sandbox/tests/podman.rs) check the CPU, memory and process limits inside the container. On Podman 4.9.3, BusyBox and ClamAV both read the same file published by intake with mode `0400`. This check still needs to run on 5.6.1.

#### Earlier observations on Podman 5.6.1

- **Podman's `--timeout` exits with 127**, the same code as "command not found". The launcher therefore keeps its own timer and uses Podman's only as a backup.
- **Stopping the `podman` client does not stop the container.** On a timeout or oversized output the launcher removes the container by name.
- **The time limit includes start-up:** about 2 s for one container, more than 5 s when 12 start at once on a 2 GB Podman machine.
- `busybox sh` exits with code 2 when it cannot fork, which is how the process limit test checks that the limit holds.
- Run the container tests by hand. CI skips them. A host with SELinux enforcing still needs testing and may require mount relabelling.

## `vigilansee-sandbox::scan`

Runs `clamscan` on the demo in the same kind of container, before parsing.

```rust
let scanner = Scanner::new(clamav_image_pinned, &ScanOptions::default(), scanner_limits())?;
scanner.scan(&admitted.path)?; // Ok(()) only if ClamAV reports the file clean
```

Command: `clamscan --no-summary --stdout --max-filesize=N --max-scansize=N --alert-exceeds-max=yes [--fail-if-cvd-older-than=D] /input/demo`.

| `clamscan` answer | Result |
|---|---|
| exit 0, exactly `/input/demo: OK` and no unexpected stderr | clean |
| exit 0 with anything else | `NotScanned` (fail closed) |
| exit 1, only `/input/demo: <signature> FOUND` with a usable signature and no unexpected stderr | `Infected { signature }` |
| exit 1 with a scan limit or any other result | `NotScanned` |
| exit 2: over the size limit, outdated signatures, any error | `NotScanned` |
| killed, timed out, Podman error | as for the parser |

The [scanner](../../vigilansee-sandbox/src/scan.rs) ignores blank lines and the advisory database age warning on stderr. Extra verdicts or unexpected diagnostics make the result inconclusive. On `NotScanned`, the caller must keep the file in quarantine for a retry.

| `ScanOptions` | Default | Note |
|---|---|---|
| `max_file_size` | 600 MB | must be at least the intake limit (500 MB), and under 2 GB, which ClamAV cannot scan |
| `max_database_age_days` | none | see below |

Checked on ClamAV 1.5.5:
- **Without `--alert-exceeds-max`, a file over the size limit is reported `OK` (exit 0).** This is threat T10, confirmed; the scanner always turns the option on.
- A scan takes about 50 s, almost all of it loading 1.5 GB of signatures. Fine at our scale; a long-running `clamd` would be faster but would parse every demo in one process.
- The signatures are inside the image, so pinning the image pins the signatures. **They age:** the pinned image carries signatures of 2026-11-29. `max_database_age_days` makes ClamAV refuse to scan with older signatures, which forces the digest to be updated. It is off by default because it would also fail the tests a few days after each update. Decide before production.

## Pinned images

| Image | Digest | Used by | Pinned on |
|---|---|---|---|
| `docker.io/clamav/clamav` (tag `stable`, ClamAV 1.5.5) | `sha256:ca5bf3e02432df21b3896d62117c6fe1458bc40a509bed8ef82c6e308a2144c4` | `tests/clamav.rs`, `scan.rs` tests | 2026-12-08 (signatures of 2026-11-29) |
| `docker.io/library/busybox` (tag `1.37`) | `sha256:66a6306db78bf2dbf3487f293aa8d6990d8e506fdffab9cc43fe422becf886e4` | `tests/podman.rs`, a stand-in for a misbehaving parser | 2026-12-04 |

The parser image does not exist yet (step 4). Updating a digest: [Run the demo intake tests](../how-to/run-the-demo-intake-tests.md#update-a-pinned-image).

## Coverage of the threat model's required tests

| Required test | Covered by | Status |
|---|---|---|
| Wrong magic, `HL2DEMO`, empty file | `rejects_files_that_are_not_cs2_demos`, `rejects_an_empty_file` | Done |
| Truncated file, random bytes after a valid magic | needs the real parser | Step 4 |
| Compressed upload | `rejects_files_that_are_not_cs2_demos` | Done |
| Frame declaring a huge size | `memory_limit_kills_the_parser` shows the limit holds; with the real parser: step 4 | Partly |
| Oversized file | `size_limit_is_inclusive`, `copy_stops_one_byte_after_the_limit` | Done |
| Quota exceeded | needs submitters | Step 5 |
| `../../x.dem`, symlink, special file | `rejects_names_that_are_not_a_single_plain_name`, `rejects_a_symlink_even_to_a_valid_demo`, `rejects_a_fifo_without_blocking`, `rejects_a_device`, `rejects_a_hard_linked_file`, `rejects_a_directory` | Done (link, pipe and device tests run on Linux only) |
| File changing during copy | code checks it; no test can force the timing | Not tested |
| Fake parser: crash, hang, memory, fork, network | `crash_is_rejected_with_its_code`, `segfault_is_rejected`, `hang_times_out_and_the_container_is_removed`, `memory_limit_kills_the_parser`, `process_limit_refuses_excess_children`, `no_network`, `container_is_locked_down`, `demo_is_readable_but_nothing_is_writable` | Done |
| Fake parser: huge output | `endless_output_is_cut_off_and_the_container_is_removed`, `output_at_the_limit_is_accepted` | Done |
| Fake parser: invalid output | needs the output format | Step 4 |
| File above the scanner limit | `file_above_the_scanner_limit_is_not_scanned` | Done |
| Inconclusive scan | `ambiguous_detections_are_not_terminal` | Done |
| Malware detected | `eicar_test_file_is_detected` (not on Windows), `infected_file_gives_the_signature` | Done |
| Claim recovery after a failed incoming directory sync | `recovery_keeps_the_claim_until_incoming_can_be_synced` | Done on Unix (unprivileged) |
| Exact duplicate and retry after a failed quarantine directory sync | `exact_duplicate_is_reported_once`, `recovery_keeps_the_claim_until_quarantine_can_be_synced` | Done on Unix |
| Near duplicate | needs the parsed match | Step 4 |
| Known Steam ID and name absent from logs | `errors_do_not_contain_the_file_name`, `returns_standard_output_and_discards_standard_error` | Partly; database and dataset: steps 5-6 |
| Purge of a demo and of a tester | | Step 5 |
