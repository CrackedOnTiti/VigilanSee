---
title: Workspace crates
status: current
last_reviewed: 2026-12-21
---

# Workspace crates

Checked against the code on 2026-12-21. Source of truth: the root `Cargo.toml` (`members`) and each crate's `src/`. For API-level detail, run `cargo doc --open` rather than extending this page. The Python research code is not part of the workspace (see the ML research suite page on the ML branches).

| Crate / path          | Role                                                         |
|-----------------------|--------------------------------------------------------------|
| `src/main.rs` (root)  | Entry point (`tokio`). Reads `DATABASE_URL`, connects to Postgres, runs `init_db`, then serves the API. Panics with `DATABASE_URL must be set` if the variable is missing. |
| `vigilansee-api`      | HTTP API built with Axum (`web.rs`). |
| `vigilansee-db`       | Postgres access with `sqlx`: `connect` and `init_db`. |
| `vigilansee-parser`   | Lists and downloads CS2 demo (`.dem`) files from Cloudflare R2. Not used by any binary. |
| `vigilansee-core`     | The scheduler: takes demos from the incoming directory through admission, parsing, storage and scoring. Its own binary runs it with stand-in stages only ([run the scheduler](../how-to/run-the-scheduler.md)). |

All crates use Rust edition 2024.

## `vigilansee-api`
- `serve()` binds `0.0.0.0:8080` (hardcoded) and starts a `tracing` subscriber.
- `GET /` returns `Hello, VigilanSee!`.
- `POST /users` takes `{"username": "..."}` and answers `201` with `{"id": 1337, "username": "..."}`. The id is a fixed placeholder and nothing is stored: it's a stub, not domain logic.

## `vigilansee-db`
- `connect` opens a pool of at most 5 connections and panics if Postgres is unreachable.
- `init_db` runs `CREATE TABLE IF NOT EXISTS players` with `id SERIAL PRIMARY KEY`, `steam_id VARCHAR(20) NOT NULL UNIQUE`, `risk_factor FLOAT NOT NULL DEFAULT 0.0`, then prints `DB initialized.`. There are no migration files: the schema lives in this one statement.
- Tests touching it would need a database service in CI (not set up).

## `vigilansee-parser`
- `DemFile`: metadata for a demo in the bucket (name, size, last modified, e-tag).
- `R2Client` wraps the bucket. `list_bucket` lists the files; `download_dem` and `download_all_dem` write them to `dem/`, relative to the current directory. No other crate depends on `vigilansee-parser`, so nothing calls `R2Client` yet.
- Storage is Cloudflare R2, chosen over Backblaze B2 because R2 has no egress fees. The bucket is `VigilanSee-Dem`, region `auto`, reached through the account's R2 endpoint.
- Bucket name and endpoint are hardcoded in `R2Client::new`. They would be better as configuration.
- Client: `rust-s3` 0.39.0 with default features off and `tokio-rustls-tls`, so it needs no system OpenSSL.
- Credentials: `R2Client::new` loads a local `.env` (`dotenvy`), then calls `Credentials::default()` (`aws-creds` 0.40.0). That reads `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` from the environment, then falls back to an AWS profile file and instance metadata. It panics if none is found ([environment variables](environment-variables.md)).
- Tests: three `tokio` tests. All need R2 credentials, and two call the bucket over the network. `test_download_all_dem` downloads every demo in the bucket into `dem/`. Run them only on purpose, with credentials set.

## `vigilansee-core`
- `scheduler`: the `Scheduler`, its `Config` and the four stage traits (`Admit`, `Parse`, `Store`, `Score`). It scans the incoming directory, runs a parse pool sized at startup from free memory and cores, gives up on a parse after `parse_timeout`, queues the demos left pending at startup, scores stored demos alongside, and logs each job by hash. `run` returns an error when no parse worker is left.
- `settings`: reads the `VIGILANSEE_*` variables ([environment variables](environment-variables.md#scheduler-vigilansee-core-binary)).
- `dry_run`: the stand-in stages. Admission lists the files and leaves them; parse, store and score log a line and succeed.
- `shutdown`: waits for Ctrl-C (SIGINT) or SIGTERM.
- The binary (`src/main.rs`) wires these together: [run the scheduler](../how-to/run-the-scheduler.md).
- Tests: unit tests in `scheduler`, `settings` and `dry_run`, and `tests/scheduler.rs`, which runs the scheduler on fake stages and temporary folders.

## Tests in CI
`ci.yml` runs `cargo test --workspace --all-features --locked`, so every member crate's tests run in CI. The 3 parser tests are marked `#[ignore]` because they need R2 credentials; run them with `cargo test -p vigilansee-parser -- --ignored`, credentials set.
