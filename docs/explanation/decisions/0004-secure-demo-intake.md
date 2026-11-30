---
title: Secure demo intake
status: proposed
date: 2026-11-24
---

# 0004. Secure demo intake

Issue: #88. Reasons are in the [threat model](../threat-model-demo-intake.md); this record only holds the choices. Number 0003 is used by the demo ingestion ADR proposed in PR #47.

## Context
Beta testers will send us demos. They are untrusted files, read by a third-party parser, containing personal data, and they feed models that learn from their own output. The current `vigilansee-parser` downloads straight into `dem/`, with no quarantine, limits or isolation.

## Decision
1. **One entry point.** Every demo, ours included, goes through `incoming/`, then quarantine. No bypass.
2. **Quarantine** is a `noexec` volume inside the Linux host or VM, not a Windows folder, and is not mounted in the API or portal containers. Files are named by SHA-256; the original name is only data.
3. **CS2 only, uncompressed only** for v1 (`PBDEMS2\0`). Other formats are rejected.
4. **Scan with a local ClamAV.** "Not scanned" counts as a rejection. No file goes to an online scanner.
5. **One throwaway rootless Podman container per demo**, started by a launcher on the host:
   `--rm --network=none --read-only --read-only-tmpfs=false --cap-drop=all --security-opt=no-new-privileges --user=65534:65534 --pids-limit --memory --memory-swap (same value) --cpus --timeout --ulimit=core=0 --log-driver=none`, default seccomp profile kept, the demo as the only mount, read-only.
   No container receives the Podman socket. No secret enters the sandbox.
6. **The result comes back on standard output**, in a small versioned format, with a size cap enforced by the launcher. The launcher treats it as untrusted.
7. **Parser: the Rust crate of `demoparser`, pinned to a Git revision**, so research and production share one library and the sandbox needs no Python. It is not on crates.io, so updates are a deliberate change.
8. **Pseudonymise in the launcher**, in memory, before any write: HMAC-SHA-256 of the Steam ID with a key stored outside the repository and database. Names are dropped. We call the result pseudonymised, not anonymous.
9. **Provenance on every row** (demo hash, submitter, pipeline version). Purging recomputes the aggregates.
10. **Untrusted data does not train models by default**, and a per-tester cap applies to baselines.
11. **Hugging Face gets derived data only**, in a private dataset, one file per demo, unless #44 decides otherwise.

### Proposed limits (to tune on real demos)
| Limit | Value |
|---|---|
| File size | 500 MB (same as PR #47) |
| Files per tester per day | 20 |
| Quarantine volume | 50 GB |
| Sandbox | 4 GB memory, 2 CPUs, 64 processes, 10 minutes |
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
- **Harder:** the launcher runs outside `docker-compose.yml` and needs its own setup. Container start-up is added to each demo. Losing the key makes new data impossible to link to old data; leaking it exposes every player.
- **CI** must use `--workspace`, otherwise the tests of a new crate never run.
- **Existing schema:** `players.steam_id` holds a raw Steam ID and must be replaced by a new migration. `vigilansee-db/migrations`, mentioned in #88, is on none of the branches on GitHub.
- **Postponed:** compressed demos, Source 1 demos, proof that a tester owns a Steam ID.

## Open questions
1. Which fields do we extract? (CrackedOnTiti, M3RICK; PR #91 proposes a tick schema.)
2. Which wins where PR #47 differs: quarantine location, raw demo retention, beta demos on Hugging Face?
3. PR #47 checks a declared Steam ID against the demo. Is it acceptable to compare keyed hashes instead, so that the raw ID is not stored?
4. Who holds the key, where, and what happens on loss or leak?
5. Who reviews rejected and flagged demos?
6. Where does this run in production? The sandbox assumes Linux with rootless Podman.
7. Does `vigilansee-exchange` feed `incoming/`, or is it replaced by the portal?
8. What is the legal basis for players who did not consent? Needs someone qualified.
