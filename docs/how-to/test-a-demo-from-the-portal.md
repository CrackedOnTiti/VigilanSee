---
title: Test a demo from the portal
status: current
last_reviewed: 2027-01-02
---

# Test a demo from the portal

Upload a CS2 demo in the browser and read, for each player in it, the typicality score against their earlier games. Source of truth: [`docker-compose.yml`](../../docker-compose.yml), [`vigilansee-api/src/web.rs`](../../vigilansee-api/src/web.rs), [`vigilansee-core/src/local.rs`](../../vigilansee-core/src/local.rs) and [`portal/src/test.js`](../../portal/src/test.js).

## Before you start
- Docker with the Compose plugin (`docker compose version` works).
- Ports 8080 and 3000 are free.
- Free memory for at least one parse: the compose file reserves 3072 MiB per parse ([`VIGILANSEE_MEMORY_PER_JOB_MIB`](../reference/environment-variables.md)). The core runs one parse even with less.
- CS2 demos (`.dem`, at most 1 GiB each). A player gets a score from their third map on: use three maps with the same players, for example the three maps of one match.

## Steps
1. Set the player id key. From the repo root, copy the example and replace the placeholder with a secret of at least 32 bytes:
   ```bash
   cp .env.example .env
   ```
   ```bash
   head -c 32 /dev/urandom | base64
   ```
   Put the output after `VIGILANSEE_ID_KEY=` in `.env`. `.env` is never committed. Keep the same key between runs: a new key gives every player a new id, and their earlier games no longer count.
2. Build and start everything:
   ```bash
   docker compose up -d --build
   ```
   The first build compiles the API and the core in Rust containers and takes several minutes. Compose stops with an error if `VIGILANSEE_ID_KEY` is not set. `docker compose logs core` shows `stages: local, no sandbox` when the core is ready.
3. Open the test page at <http://localhost:3000/test.html>.
4. Choose a `.dem` file and click **Upload**. The page shows the demo's hash and `incoming`.
5. Click **Refresh** until the demo's status is `scored`. It goes through `incoming`, `admitted`, `parsed`, `stored`, `scored`. The [extractor's README](../../vigilansee-extract/README.md) gives its parse times. A refused demo shows `rejected` and the reason.
6. Click the demo's hash. The table lists each player: in-game name, hashed id, score, flagged.
   - **Score:** `1 - typicality`, with 3 decimals. Near 1, the player plays as in their two most recent earlier maps. It is not a probability.
   - **no score yet:** fewer than two earlier maps of this player are stored. There is no default score.
   - **Flagged:** the typicality is above the cut-off of the [scoring reference](../reference/local-store.md#scoring).
7. Upload the next map of the same players, and so on. Upload them one after the other: "earlier" means stored earlier.
8. Stop everything when done:
   ```bash
   docker compose down
   ```
   The demos, the store and the status record are kept in the `<folder>_vigilansee_data` volume. `docker compose down -v` deletes them, and the database volume too. It is the only way to clear them: see [Nothing is cleared](#nothing-is-cleared).

## What runs

| Service | Port | What it does |
|---|---|---|
| `portal` | 3000 | the landing page, and `test.html`, the test page |
| `vigilansee` | 8080 | the API: takes the upload into the core's incoming folder, reads the status record and the store ([HTTP API](../reference/api.md)) |
| `core` | none | the scheduler with the local stages: admit, parse, store, score |
| `db` | none | Postgres, unchanged; the demo routes do not use it |

The API and the core are two processes. They share the `vigilansee_data` volume: `/data/incoming` and the core's data folder `/data/core`. The API never opens a demo file.

## Nothing is cleared

During the testing phase, nothing is deleted after a demo is scored. Each uploaded demo stays in quarantine, `/data/core/quarantine/` in the volume, with its vectors and scores in the store. So quarantine grows with each upload, by the size of the demo. Check the free disk space when you upload many demos. The store has a purge, but nothing calls it. To start again from nothing, run `docker compose down -v`.

## What is temporary
- **Admission:** the API refuses a held-out file name before it writes anything. `LocalAdmit` checks the size, the CS2 header and the held-out names again, then quarantines the file. The intake replaces it.
- **Store:** one SQLite file and one status file per demo in `/data/core`. Postgres replaces them.
- **Test page:** a page with browser defaults, for testing only.

## What is not built
- No sandbox: the parser runs inside the core's process. A demo that crashes the parser restarts the core; after 2 restarts with the same demo still pending (`MAX_RESUMES` in [`local.rs`](../../vigilansee-core/src/local.rs)), it is refused.
- No virus scan, no account, no limit per tester, no deletion from the portal.
- The score only compares a player with their own earlier maps. It is not cheat detection.
- Scores do not change after the fact: a demo stored later does not rescore earlier ones.

## If something fails
- **`set VIGILANSEE_ID_KEY in .env`:** step 1 is missing.
- **The core restarts in a loop, and its log shows `player id key`:** the key in `.env` is shorter than 32 bytes, for example the placeholder.
- **The page shows "Cannot reach the API":** the `vigilansee` service is not running (`docker compose ps`), or the page is not opened from `http://localhost:3000`: the API answers only that origin.
- **The status stays `incoming`:** the core is not running. `docker compose logs core` gives the reason.
