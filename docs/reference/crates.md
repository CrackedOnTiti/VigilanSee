---
title: Workspace crates
status: current
last_reviewed: 2026-12-14
---

# Workspace crates

Checked against the code on 2026-12-04. Source of truth: the root `Cargo.toml` (`members`) and each crate's `src/`. For API-level detail, run `cargo doc --open` rather than extending this page. The Python research code is not part of the workspace (see the ML research suite page on the ML branches).

| Crate / path          | Role                                                         |
|-----------------------|--------------------------------------------------------------|
| `src/main.rs` (root)  | Entry point (`tokio`). Reads `DATABASE_URL`, connects to Postgres, runs `init_db`, then serves the API. Panics with `DATABASE_URL must be set` if the variable is missing. |
| `vigilansee-api`      | HTTP API built with Axum (`web.rs`). |
| `vigilansee-db`       | Postgres access with `sqlx`: `connect` and `init_db`. |
| `vigilansee-parser`   | Lists and downloads CS2 demo (`.dem`) files from Cloudflare R2. Not used by the binary yet. |
| `vigilansee-intake`   | First step of the secure demo intake: copies an untrusted file from `incoming/` into quarantine. Never parses it. Details: [demo intake](demo-intake.md). |
| `vigilansee-sandbox`  | Runs one quarantined demo through the parser in a throwaway Podman container and returns its standard output, which stays untrusted. Also runs the ClamAV scan (`scan`). Details: [demo intake](demo-intake.md). |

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
- `R2Client` wraps the bucket. `list_bucket` lists the files; `download_dem` and `download_all_dem` write them to `dem/`, relative to the current directory. `R2Client` is private to the crate (no `pub`), so nothing outside it can call it yet.
- Storage is Cloudflare R2, chosen over Backblaze B2 because R2 has no egress fees. The bucket is `VigilanSee-Dem`, region `auto`, reached through the account's R2 endpoint.
- Bucket name and endpoint are hardcoded in `R2Client::new`. They would be better as configuration.
- Client: `rust-s3` 0.37 with default features off and `tokio-rustls-tls`, so it needs no system OpenSSL.
- Credentials: `R2Client::new` loads a local `.env` (`dotenvy`), then calls `Credentials::default()` (`aws-creds` 0.39). That reads `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` from the environment, then falls back to an AWS profile file and instance metadata. It panics if none is found ([environment variables](environment-variables.md)).
- Tests: three `tokio` tests. All need R2 credentials, and two call the bucket over the network. `test_download_all_dem` downloads every demo in the bucket into `dem/`. Run them only on purpose, with credentials set.

## Tests in CI
`ci.yml` runs `cargo test --all-features --locked` at the workspace root. Without `--workspace`, that tests only the root package, which has no tests, so none of the member crates' tests run in CI. Adding `--workspace` would run the parser tests, which fail without R2 credentials and download the whole bucket: they need `#[ignore]` or a credentials check first.
