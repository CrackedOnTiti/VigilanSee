---
title: Workspace crates
status: current
last_reviewed: 2027-01-02
---

# Workspace crates

Checked against the code on 2027-01-02. Source of truth: the root `Cargo.toml` (`members`) and each crate's `src/`. For API-level detail, run `cargo doc --open` rather than extending this page. The Python research code is not part of the workspace (see the ML research suite page on the ML branches).

| Crate / path          | Role                                                         |
|-----------------------|--------------------------------------------------------------|
| `src/main.rs` (root)  | Entry point (`tokio`). Reads `DATABASE_URL` and the API settings, connects to Postgres, runs `init_db`, then serves the API. Panics with `DATABASE_URL must be set` if the variable is missing. |
| `vigilansee-api`      | HTTP API built with Axum (`web.rs`). |
| `vigilansee-db`       | Postgres access with `sqlx`: `connect` and `init_db`. |
| `vigilansee-parser`   | Lists and downloads CS2 demo (`.dem`) files from Cloudflare R2. Not used by any binary. |
| `vigilansee-core`     | The scheduler: takes demos from the incoming directory through admission, parsing, storage and scoring. Its own binary runs it with stand-in stages only ([run the scheduler](../how-to/run-the-scheduler.md)). |
| `vigilansee-extract`  | Turns a demo into the three tick-level Parquet tables of `ml/ticks/SCHEMA.md`, on demoparser's parser crate, and writes each player's habits and buy values from the same parse. Library and binary ([run the extractor](../how-to/run-the-extractor.md)). Not called by any other crate. |
| `vigilansee-features` | Reads what `vigilansee-extract` writes for one map and gives each player's feature vectors, and the raw group distances between two players, for habits,buy, jump, movement and inspect. Library, plus a check binary for the comparison with Python. Used by `vigilansee-core`'s scoring engine. |
| `vigilansee-store`    | Storage of each player's vectors per map and of the scores, keyed by demo hash and keyed player hash. One SQLite file for now ([local store](local-store.md)). Used by `vigilansee-core`'s scoring engine. Also holds the status record and the held-out name check that the API and the scheduler share. |

All crates use Rust edition 2024.

## `vigilansee-api`
- `serve(config)` binds `0.0.0.0:8080` (hardcoded) and starts a `tracing` subscriber. `ApiConfig::from_env` reads the incoming folder, the data folder and the portal origin.
- `GET /` returns `Hello, VigilanSee!`.
- `POST /users` takes `{"username": "..."}` and answers `201` with `{"id": 1337, "username": "..."}`. The id is a fixed placeholder and nothing is stored: it's a stub, not domain logic.
- `POST /demos`, `GET /demos`, `GET /demos/{hash}`: upload a demo into the scheduler's incoming folder, list the demos, read one demo's players and scores ([HTTP API](api.md#demo-routes)). CORS allows the portal's origin only.
- Tests: `tests/demos.rs`, on temporary folders and a small store.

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
- `local`: the local stages. `LocalAdmit` (temporary stand-in for the intake: SHA-256 id, size, header and held-out checks, quarantine, pending record), `LocalParse` (the extractor, in process, no sandbox), `LocalStore` (vectors through `vigilansee-store`, then the tables are removed), `LocalScore` (the engine).
- `shutdown`: waits for Ctrl-C (SIGINT) or SIGTERM.
- `score`: the typicality score: group scales, set distance, profile distance, typicality against a sorted reference.
- `engine`: `ScoringReference::load` reads the reference file and refuses an invalid one; `score_demo` scores every player of a stored demo against their 2 most recent earlier maps, or gives `no_history`; `score_and_store` also writes the scores ([local store](local-store.md#scoring)). `score_unscored` scores the stored demos that have no score.
- The binary (`src/main.rs`) wires these together: [run the scheduler](../how-to/run-the-scheduler.md).
- Tests: unit tests in `scheduler`, `settings` and `dry_run`, `tests/scheduler.rs`, which runs the scheduler on fake stages and temporary folders, `tests/typicality_golden.rs` and `tests/engine.rs` (against the research code), and `tests/score_properties.rs` (seeded property tests), and `tests/local_pipeline.rs` (the scheduler with the local stages on synthetic demos).

## `vigilansee-extract`
- `extract(demo, out)` parses one demo, builds the tables and writes
  `<out>/<match>/<map_game>/{ticks,events,demo}[-pN].parquet`, and the habits and buy values as
  `fingerprint[-pN].parquet` next to them. It returns a `Summary` (row counts, missing buttons) or an
  `ExtractError`. demoparser's errors and panics become `Parse` and `Panic` errors. A stack overflow
  inside demoparser still aborts the process.
- `is_complete(id, out)`: all four files exist and no `.writing-<part>` folder is left.
- demoparser is the `parser` crate of `LaihoE/demoparser`, tag `v0.42.2`. Props and events are the
  same as `ml/ticks/extract_ticks.py` requests, plus the `ducking` prop and the `item_pickup` event
  for the fingerprint only; both parses run single-threaded.
- `fingerprint.parquet`: one row per player alive at least once: `player` (SteamID as text), `name`,
  `team`, then 12 `habits.` and 8 `buy.` columns (float64, null where Python has NaN), the columns of
  `experiments/tick_features/fingerprints.py`.
- Paths naming `singapore`, `heldout` or `held_out` (any case) are refused with `HeldOut`.
- Tests: unit tests in `ident`, `frame` and `fingerprint`, `tests/transform.rs` (the transformation
  on a synthetic demo), `tests/fingerprint.rs` (habits and buy on a synthetic demo) and
  `tests/extract.rs` (schemas, Parquet round trip, error paths). No real demo is in the repository,
  so no test parses one.

### Binary options

`vigilansee-extract <demo.dem | folder> [--out <folder>] [--force]`

| Option | Default | Meaning |
|---|---|---|
| `<demo.dem \| folder>` | required | one demo, or a folder searched recursively for `.dem` files |
| `--out <folder>` | `data/ticks` | where the tables are written |
| `--force` | off | redo demos whose four files already exist |
| `-h`, `--help` | | print the usage line and exit with 2 |

Demos run one at a time, in output-folder and part order. Exit codes: 0 when every demo was
extracted, 1 when any failed, 2 for bad arguments, a missing target or duplicate output paths.

## `vigilansee-features`
- `map_vectors(ticks, fingerprint)` reads a map's `ticks[-pN].parquet` and `fingerprint[-pN].parquet`
  and returns `MapVectors`: the fingerprint's players that have rows in the ticks table, each with
  its SteamID text, name, 20 habits,buy values and three count vectors. `inspect` has 21 counts,
  `jump` 17, `movement` 729 (a 27 x 27 matrix). Pitch and routes are not computed: they are not in
  the best set.
- `group_distances(a, b, baseline)` returns the four raw distances in the order of the score
  module's `BEST_SET`: habits,buy (z-scores against a `Baseline`, gaps capped), jump and inspect
  (Jensen-Shannon, base 2), movement (symmetrised transition divergence). `None` where a group is
  undefined (an empty count vector).
- `Baseline`: column names, means, standard deviations and pooled within-player variances of the
  habits,buy columns. `check()` refuses an unknown column, a length mismatch or a value that is not
  finite and positive.
- Every function follows `experiments/tick_features/run.py` and `ml/ticks/features.py`. Comparison
  results: [`vigilansee-features/README.md`](../../vigilansee-features/README.md).
- Files are untrusted input: a missing column, a wrong type or a null where none is allowed is a
  `FeatureError`, not a panic.
- Tests: unit tests in `numpy`, `tick` and `distance`, `tests/golden.rs` (distances against values
  computed with the Python code) and `tests/read.rs` (a synthetic map, bad files).

## `vigilansee-store`
- `Storage`: the contract. `put_map` (idempotent), `map`, `earlier` (a player's maps stored before a demo, most recent first), `put_scores` (replaces a demo's scores), `scores`, `demos`, `purge`.
- `SqliteStore`: `open(data_dir)` creates `vigilansee.sqlite3` in WAL mode; `open_read_only` for a reader. Schema: [local store](local-store.md).
- `status`: the status record, one JSON file per demo under `<data folder>/status/`: `write_status`, `read_status`, `list_statuses`.
- `IdKey::from_env` reads `VIGILANSEE_ID_KEY` and fails if it is missing or shorter than 32 bytes. `IdKey::player` gives the HMAC-SHA256 of a SteamID.
- Tests: the contract on a temporary file, the purge, and a check that no raw SteamID reaches the file.

## Tests in CI
`ci.yml` runs `cargo test --workspace --all-features --locked`, so every member crate's tests run in CI. The 3 parser tests are marked `#[ignore]` because they need R2 credentials; run them with `cargo test -p vigilansee-parser -- --ignored`, credentials set.
