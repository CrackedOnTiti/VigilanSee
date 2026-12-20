---
title: Run the scheduler
status: current
last_reviewed: 2026-12-20
---

# Run the scheduler

Runs the `vigilansee-core` binary on your machine. Source of truth: `vigilansee-core/src/main.rs` and `vigilansee-core/src/settings.rs`.

The real intake and database are not built yet, so the binary only runs with stand-in stages (`VIGILANSEE_STAGES=dry-run`):
- admission lists the files in the incoming directory and leaves them there,
- parse, store and score only log a line and succeed.

Nothing is read, moved or written. Each file is processed once per run, and again at the next run.

## Before you start
- Linux: the binary reads free memory from `/proc/meminfo`.
- A directory to use as the incoming directory.

## Steps
1. Set every variable. None has a default, and the binary stops at startup if one is missing.
   ```bash
   export VIGILANSEE_STAGES=dry-run
   export VIGILANSEE_INCOMING=<path to the incoming directory>
   export VIGILANSEE_SCAN_INTERVAL_SECS=<seconds between two listings>
   export VIGILANSEE_MEMORY_PER_JOB_MIB=<MiB one parse needs>
   export VIGILANSEE_CPUS_PER_JOB=<cores one parse needs>
   export VIGILANSEE_SANDBOX_TIMEOUT_SECS=<the sandbox time limit for one parse>
   export VIGILANSEE_PARSE_TIMEOUT_SECS=<above the sandbox time limit>
   ```
   What each one does: [environment variables](../reference/environment-variables.md).
2. From the repo root, start it:
   ```bash
   cargo run -p vigilansee-core
   ```
   The first lines give the pool size (how many parses run at once) and the free memory and cores it was computed from.
3. Drop a file in the incoming directory. Within one scan interval the log shows `job started`, then `job finished` with the result. Jobs are logged by an id, never by file name.
4. Stop it with Ctrl-C, or SIGTERM as a container runtime sends. It starts no new parse, waits for the running ones to finish or time out, then exits.

## If it stops at startup
- **"... is not set" or "... must be ...":** a variable is missing or not a whole number. `VIGILANSEE_STAGES` only accepts `dry-run`.
- **"parse_timeout (...) must be above the sandbox time limit (...)":** set `VIGILANSEE_PARSE_TIMEOUT_SECS` higher than `VIGILANSEE_SANDBOX_TIMEOUT_SECS`. The scheduler cannot stop a parse; it only stops waiting for it. It must give up after the sandbox has stopped the parse, or more parses than the pool size would run at once.
- **"cannot read free memory and cores":** `/proc/meminfo` is missing, usually because the system is not Linux.

## If it stops on its own
- **"no parse worker is left":** every parse worker died, for example after a panic in a stage. The scheduler stops scanning, so no new demo is admitted that nothing could parse, and exits with a non-zero code. Demos already admitted stay in quarantine. Run it under a restart policy (a supervisor, or Docker's `restart`): at the next start it picks up every pending demo. A parse that panics does not count: it only ends its own demo.

## Known limits
- A demo stored but not yet scored when the process dies is not scored again after a restart. This will be handled with the data consistency work.
