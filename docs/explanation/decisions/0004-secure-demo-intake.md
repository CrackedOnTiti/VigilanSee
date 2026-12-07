---
title: Secure demo intake
status: proposed
date: 2026-11-24
---

# 0004. Secure demo intake

Issue: #88. Reasons are in the [threat model](../threat-model-demo-intake.md); this record only holds the choices. What is built so far: [demo intake](../../reference/demo-intake.md).

Number 0003 is the demo ingestion ADR proposed in PR #47. Once accepted, this record supersedes it, as the architecture page proposed in PR #104 already says.

Updated 2026-12-08 with what was learned while building steps 2 and 3 (points 4, 5 and 12, limits, open questions 9 to 11).

## Context
Beta testers will send us demos. They are untrusted files, read by a third-party parser, containing personal data, and they feed models that learn from their own output. The current `vigilansee-parser` downloads straight into `dem/`, with no quarantine, limits or isolation.

## Decision
1. **One entry point.** Every demo, ours included, goes through `incoming/`, then quarantine. No bypass.
2. **Quarantine** is a `noexec` volume inside the Linux host or VM, not a Windows folder, and is not mounted in the API or portal containers. Files are named by SHA-256; the original name is only data.
3. **CS2 only, uncompressed only** for v1 (`PBDEMS2\0`). Other formats are rejected.
4. **Scan with a local ClamAV**, before parsing. No file goes to an online scanner.
   - `clamscan` runs once per demo in the same kind of throwaway container as the parser (point 5).
   - "Not scanned" counts as a rejection. `--alert-exceeds-max` is always on, because without it ClamAV reports a file over its size limit as clean (checked on ClamAV 1.5.5). The scanner's size limit stays above the intake limit.
   - The signatures come from the official image, pinned by digest. Refreshing them means moving to a newer digest, on purpose.
5. **One throwaway rootless Podman container per demo**, started by a launcher on the host:
   `--rm --network=none --read-only --read-only-tmpfs=false --cap-drop=all --security-opt=no-new-privileges --user=65534:65534 --pids-limit --memory --memory-swap (same value) --cpus --timeout --ulimit=core=0 --log-driver=none`, default seccomp profile kept, the demo as the only mount, read-only.
   No container receives the Podman socket. No secret enters the sandbox.
   - Images are pinned by `@sha256:` digest and never pulled at run time (`--pull=never`).
   - The launcher keeps its own timer. Podman's `--timeout` is only a backup, because it exits with 127, like a missing command.
   - Each container has a unique name, so that the launcher can remove it: stopping the `podman` client leaves the container running.
6. **The result comes back on standard output**, in a small versioned format, with a size cap enforced by the launcher. The launcher treats it as untrusted.
7. **Parser: the Rust crate of `demoparser`, pinned to a Git revision**, so research and production share one library and the sandbox needs no Python. It is not on crates.io, so updates are a deliberate change.
8. **Pseudonymise in the launcher**, in memory, before any write: HMAC-SHA-256 of the Steam ID with a key stored outside the repository and database. Names are dropped. We call the result pseudonymised, not anonymous.
9. **Provenance on every row** (demo hash, submitter, pipeline version). Purging recomputes the aggregates.
10. **Untrusted data does not train models by default**, and a per-tester cap applies to baselines.
11. **Hugging Face gets derived data only**, in a private dataset, one file per demo, unless #44 decides otherwise.
12. **Flow** (architecture page, PR #104): a scheduler runs one intake job at a time. A rejected file goes to `rejected/` with its reason. A demo leaves quarantine only after its data is written. Our own failures (disk, Podman) are retried a limited number of times; a demo's failures are never retried.

### Proposed limits (to tune on real demos)
| Limit | Value |
|---|---|
| File size | 500 MB (same as PR #47) |
| Files per tester per day | 20 |
| Quarantine volume | 50 GB |
| Sandbox | 4 GB memory, 2 CPUs, 64 processes, 10 minutes including container start-up |
| Scanner | 2 GB memory, 5 minutes, files up to 600 MB |
| Sandbox output | 200 MB |
| Rejected files | deleted after 30 days (same as PR #47) |
| Raw demo after successful parsing | deleted after 30 days **(to decide, PR #47 proposes 12 months)** |

## Alternatives considered
- **Parse inside the main service.** No isolation, and a failed allocation aborts the whole process.
- **One long-lived parser container.** Faster, but a compromised parser sees every later demo.
- **Pipeline container driving Podman through its socket.** Easy with compose, but gives that container full control of Podman.
- **Process limits only (rlimits, seccomp, Landlock).** Lighter, Linux only, and easier to get wrong. Could be added inside the container.
- **gVisor or a micro-VM per demo.** Stronger against kernel escapes, heavier to run. Reconsider before accepting demos from the public.
- **`demoparser2` from Python.** Already used by research, but adds an interpreter and its packages to the sandbox.
- **`source2-demo`.** Rust, on crates.io, supports CS2. Not evaluated on our demos; the fallback if `demoparser` is a problem.
- **R2 as quarantine (PR #47).** Compatible later as the transport into `incoming/`; a local volume is simpler to isolate for a first version.

## Consequences
- **Easier:** a broken demo only costs its own container; one demo or tester can be removed; the old parser can be retired.
- **Harder:** the launcher runs outside `docker-compose.yml` and needs its own setup. Each demo costs about 2 seconds of container start-up and about 50 seconds of ClamAV loading its signatures. Losing the key makes new data impossible to link to old data; leaking it exposes every player.
- **CI** must use `--workspace`, otherwise the tests of a new crate never run (PR #108). The container tests run in a separate `containers` job.
- **Existing schema:** `players.steam_id` holds a raw Steam ID and must be replaced. There are no migrations yet: the table is created by `init_db` (`vigilansee-db/migrations`, mentioned in #88, does not exist).
- **Postponed:** compressed demos, Source 1 demos, proof that a tester owns a Steam ID.

## Open questions
1. Which fields do we extract? (CrackedOnTiti, M3RICK; PR #91 proposes a tick schema.)
2. Raw demo retention: 30 days (this record) or 12 months (PR #47)? Quarantine location (local) and Hugging Face contents (derived data only) are settled by the architecture page in PR #104.
3. PR #47 checks a declared Steam ID against the demo. Is it acceptable to compare keyed hashes instead, so that the raw ID is not stored?
4. Who holds the key, where, and what happens on loss or leak?
5. Who reviews rejected and flagged demos?
6. Where does this run in production? The sandbox assumes Linux with rootless Podman.
7. Does `vigilansee-exchange` feed `incoming/`, or is it replaced by the portal?
8. What is the legal basis for players who did not consent? Needs someone qualified.
9. Should the database keep the original file name (`DEMO.original_name` in the PR #104 data model)? Names can contain Steam IDs or player names (T7). Proposal: do not store it.
10. Should the scanner refuse signatures older than N days (`--fail-if-cvd-older-than`)? It forces regular image updates, but stops the pipeline when nobody does them.
11. The architecture page in PR #104 calls the Hugging Face data "anonymised". It is pseudonymised (T7), which matters for deletion rights. Align the wording.
