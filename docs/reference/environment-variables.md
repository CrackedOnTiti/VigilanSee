---
title: Environment variables
status: current
last_reviewed: 2027-01-02
---

# Environment variables

Every variable the code reads today, built from the code. Library versions come from [`Cargo.lock`](../../Cargo.lock).

Never commit real values. `.env` files must stay in [`.gitignore`](../../.gitignore). [`.env.example`](../../.env.example) lists the variables you set by hand, with placeholder values.

## API (root binary)

| Variable | Type | Default | Read by | Purpose |
|---|---|---|---|---|
| `DATABASE_URL` | Postgres connection string | none: the binary panics with `DATABASE_URL must be set` | [`src/main.rs`](../../src/main.rs) | the database the API connects to. [`docker-compose.yml`](../../docker-compose.yml) sets it to `postgresql://vigilansee:vigilansee@db:5432/vigilansee`. |
| `VIGILANSEE_INCOMING` | directory path | none: the binary exits with code 1 | [`vigilansee-api/src/web.rs`](../../vigilansee-api/src/web.rs) | the scheduler's incoming folder, where uploads go. Compose: `/data/incoming`. |
| `VIGILANSEE_DATA_DIR` | directory path | none: the binary exits with code 1 | [`vigilansee-api/src/web.rs`](../../vigilansee-api/src/web.rs) | the scheduler's data folder, read for the status record and the store. Compose: `/data/core`. |
| `VIGILANSEE_PORTAL_ORIGIN` | origin, such as `http://localhost:3000` | none: the binary exits with code 1 | [`vigilansee-api/src/web.rs`](../../vigilansee-api/src/web.rs) | the only origin CORS allows |

The listening address `0.0.0.0:8080` is not a variable: it is fixed in [`vigilansee-api/src/web.rs`](../../vigilansee-api/src/web.rs).

## Scheduler (`vigilansee-core` binary)

Read by [`vigilansee-core/src/settings.rs`](../../vigilansee-core/src/settings.rs). Every one is required (the last three only with `VIGILANSEE_STAGES=local`) and none has a default: the binary stops at startup with exit code 1 if one is missing or invalid. The binary does not load a `.env` file: export them ([run the scheduler](../how-to/run-the-scheduler.md)).

| Variable | Type | Purpose |
|---|---|---|
| `VIGILANSEE_STAGES` | text, `dry-run` or `local` | stages to run with. `dry-run`: stand-in stages that read, move and store nothing. `local`: the local stages, which admit, parse, store and score on this machine, without a sandbox ([run the scheduler](../how-to/run-the-scheduler.md#local-stages)). |
| `VIGILANSEE_INCOMING` | directory path, not empty | where demos are dropped |
| `VIGILANSEE_SCAN_INTERVAL_SECS` | whole number of seconds | time between two listings of the incoming directory |
| `VIGILANSEE_MEMORY_PER_JOB_MIB` | whole number of MiB, above 0 | memory one parse needs; divides the free memory to size the parse pool |
| `VIGILANSEE_CPUS_PER_JOB` | whole number, above 0 | cores one parse needs; divides the cores to size the parse pool |
| `VIGILANSEE_PARSE_TIMEOUT_SECS` | whole number of seconds, above `VIGILANSEE_SANDBOX_TIMEOUT_SECS` | how long the scheduler waits for one parse before rejecting the demo as timed out |
| `VIGILANSEE_SANDBOX_TIMEOUT_SECS` | whole number of seconds | the sandbox time limit for one parse; only used to check `VIGILANSEE_PARSE_TIMEOUT_SECS`. The local stages have no sandbox. |
| `VIGILANSEE_DATA_DIR` | directory path, not empty | local stages: quarantine, rejected demos, pending record and the store ([local store](local-store.md)) |
| `VIGILANSEE_REFERENCE` | file path, not empty | local stages: the scoring reference file, `vigilansee-core/reference/reference-v2.json`. The binary stops at startup if it is missing or invalid. |
| `VIGILANSEE_ID_KEY` | text, at least 32 bytes | local stages: the key of the player hash. Read by [`vigilansee-store/src/id.rs`](../../vigilansee-store/src/id.rs). Keep it out of the repo and out of the data folder. Changing it gives every player a new id. |

## R2 client (`vigilansee-parser`)

No binary uses this crate. `R2Client::new` in [`vigilansee-parser/src/lib.rs`](../../vigilansee-parser/src/lib.rs) first loads a local `.env` file through `dotenvy` if one exists, then calls `Credentials::default()` from `aws-creds` 0.40.0.

| Variable | Type | Default | Read by | Purpose |
|---|---|---|---|---|
| `AWS_ACCESS_KEY_ID` | text | none | `aws-creds` | R2 access key |
| `AWS_SECRET_ACCESS_KEY` | text | none | `aws-creds` | R2 secret key |

If these two are not set, `aws-creds` looks for credentials elsewhere, starting with an AWS profile file. `R2Client::new` panics if it finds none.

## Logging

| Variable | Type | Default | Read by | Purpose |
|---|---|---|---|---|
| `NO_COLOR` | any non-empty value | unset: colours on | `tracing-subscriber` 0.3.23, started in [`vigilansee-api/src/web.rs`](../../vigilansee-api/src/web.rs) and [`vigilansee-core/src/main.rs`](../../vigilansee-core/src/main.rs) | turns off colours in the log |

`RUST_LOG` is not read: the `env-filter` feature of `tracing-subscriber` is not enabled. The log level is fixed at INFO.

## Set by Docker Compose for Postgres

[`docker-compose.yml`](../../docker-compose.yml) sets these for the `db` service. The `postgres:16` image reads them when it creates the database on an empty volume.

| Variable | Value |
|---|---|
| `POSTGRES_USER` | `vigilansee` |
| `POSTGRES_PASSWORD` | `vigilansee` |
| `POSTGRES_DB` | `vigilansee` |

## In CI

[`ci.yml`](../../.github/workflows/ci.yml) sets only `CARGO_TERM_COLOR=always`. Neither it nor [`docker.yml`](../../.github/workflows/docker.yml) gets a secret, so a test that needs the database or the bucket cannot run there.

Repository secrets used by other workflows:

| Secret | Used by | Purpose |
|--------|---------|---------|
| `RELEASE_TOKEN` | `release.yml` | personal access token that pushes `release/<version>` and opens the promotion PR (see [CI workflows](ci-workflows.md#releaseyml-job-release-pr)) |
| `SSH_KEY` | `mirror.yml` | private SSH key that pushes the repository to the Epitech school mirror |

## Adding a variable

1. Add it to this page in the same PR.
2. Add a placeholder to `.env.example` if people set it by hand.
3. If CI needs it, add it as a GitHub secret and reference it in the workflow.
