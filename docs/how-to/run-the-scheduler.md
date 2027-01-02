---
title: Run the scheduler
status: current
last_reviewed: 2027-01-02
---

# Run the scheduler

Runs the `vigilansee-core` binary on your machine. Source of truth: [`vigilansee-core/src/main.rs`](../../vigilansee-core/src/main.rs) and [`vigilansee-core/src/settings.rs`](../../vigilansee-core/src/settings.rs). It is not part of the Docker Compose stack.

The binary runs with one of two sets of stages, chosen by `VIGILANSEE_STAGES`:
- `dry-run`: admission lists the files in the incoming directory and leaves them there; parse, store and score only log a line and succeed. Nothing is read, moved or written. Each file is processed once per run, and again at the next run.
- `local`: the stages really run on this machine: see [local stages](#local-stages).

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
4. Stop it with Ctrl-C, or SIGTERM as a container runtime sends. It starts no new parse, waits for the running ones to finish or time out, then exits with code 0. Every exit code: [operate the stack](operate-the-stack.md#scheduler-exit-codes).

## Local stages

Set `VIGILANSEE_STAGES=local` and three more variables:

```bash
export VIGILANSEE_STAGES=local
export VIGILANSEE_DATA_DIR=<path to the data folder>
export VIGILANSEE_REFERENCE=vigilansee-core/reference/reference-v2.json
export VIGILANSEE_ID_KEY=<a secret of at least 32 bytes, for example: head -c 32 /dev/urandom | base64>
```

Use `cargo run --release -p vigilansee-core`: a debug build parses much more slowly.

What each stage does:
- **Admit** (`LocalAdmit`, a temporary stand-in for the intake): hashes the file (SHA-256), refuses a file over 1 GiB, without the CS2 header or whose name is one of the held-out set, and moves it to `<data>/quarantine/<hash>.dem`. A refused file goes to `<data>/rejected/<hash>.dem` with `<hash>.reason`. `<data>/pending.json` lists the admitted demos whose job has not ended. A copy of a demo that is already stored is removed from `incoming/` and not admitted, so it is not parsed again.
- **Parse:** the extractor, inside this process. There is no sandbox. The scheduler stops waiting after `VIGILANSEE_PARSE_TIMEOUT_SECS`, but the parse keeps running on its thread until it ends.
- **Store:** each player's vectors, under the player's keyed hash, in `<data>/vigilansee.sqlite3`. The tables are then removed, because they hold raw SteamIDs. The demo stays in `<data>/quarantine/`.
- **Score:** each player against their 2 most recent earlier maps, or no score ([local store](../reference/local-store.md#scoring)).

A player's first two maps give no score. Drop three maps of the same players, one after the other, to see a score on the third. The log gives counts only (`players`, `scored`), never names.

Nothing is cleared during the testing phase. Every admitted demo stays in `<data>/quarantine/` after it is stored and scored, so that folder grows with each demo, by the size of the demo. The store has a purge (`Storage::purge`), but nothing calls it. To start again from nothing, stop the scheduler and delete the data folder.

What the local stages do not do: no sandbox, no virus scan, no limit per sender. A demo that crashes the parser crashes the service; after 2 restarts with the same demo still pending, it is refused. Each refusal is saved one demo at a time, with its reason, and its leftover tables are removed. If `rejected/` cannot be written, the demo stays pending with its count, and the next start tries again.

## If it stops at startup
It exits with code 1 and logs the reason.

- **"... is not set" or "... must be ...":** a variable is missing or not a whole number. `VIGILANSEE_STAGES` accepts `dry-run` or `local`.
- **"cannot start the local stages":** `VIGILANSEE_ID_KEY` is missing or shorter than 32 bytes, the reference file is missing or invalid, or the data folder cannot be created.
- **"parse_timeout (...) must be above the sandbox time limit (...)":** set `VIGILANSEE_PARSE_TIMEOUT_SECS` higher than `VIGILANSEE_SANDBOX_TIMEOUT_SECS`. The scheduler cannot stop a parse; it only stops waiting for it. It must give up after the sandbox has stopped the parse, or more parses than the pool size would run at once.
- **"cannot read free memory and cores":** `/proc/meminfo` is missing, usually because the system is not Linux.

## If it stops on its own
- **"no parse worker is left":** every parse worker died, for example after a panic in a stage. The scheduler stops scanning, so no new demo is admitted that nothing could parse, and exits with code 1. Demos already admitted stay in quarantine. Run it under a restart policy (a supervisor, or Docker's `restart`): at the next start it picks up every pending demo. A parse that panics does not count: it only ends its own demo.

## Known limits
- With the dry-run stages, a demo stored but not yet scored when the process dies is not scored again after a restart. The local stages score such demos at startup.
