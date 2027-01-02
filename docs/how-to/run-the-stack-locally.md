---
title: Run the stack locally
status: current
last_reviewed: 2027-01-02
---

# Run the stack locally

Starts the API, the core, the portal and Postgres on your machine with Docker Compose. Source of truth: [`docker-compose.yml`](../../docker-compose.yml). Logs, backups and other day-to-day tasks: [operate the stack](operate-the-stack.md).

## Before you start
- Docker with the Compose plugin (`docker compose version` works).
- Ports 8080 and 3000 are free.

## Steps
1. Set the player id key the core needs: copy `.env.example` to `.env` and replace the `VIGILANSEE_ID_KEY` placeholder with a secret of at least 32 bytes ([test a demo from the portal](test-a-demo-from-the-portal.md#steps)). Compose stops with an error if it is not set.
2. From the repo root, build and start everything:
   ```bash
   docker compose up -d --build
   ```
   The first build compiles the API binary and the core in Rust containers ([`Dockerfile`](../../Dockerfile), [`vigilansee-core/Dockerfile`](../../vigilansee-core/Dockerfile)) and builds the portal in a Node container ([`portal/Dockerfile`](../../portal/Dockerfile)). It takes several minutes. Compose starts the API only once Postgres answers its health check.
3. Check the API answers:
   ```bash
   curl http://localhost:8080/
   ```
   It returns `Hello, VigilanSee!`. `docker compose logs vigilansee` shows `DB initialized.` and `VigilanSee API listening on 0.0.0.0:8080`.
4. Open the portal at <http://localhost:3000>, or the test page at <http://localhost:3000/test.html> ([test a demo from the portal](test-a-demo-from-the-portal.md)). The routes the API serves: [HTTP API](../reference/api.md).
5. Stop everything when done:
   ```bash
   docker compose down
   ```
   The database is kept in the `<folder>_postgres_data` volume, and the demos, store and status record in `<folder>_vigilansee_data`, where `<folder>` is the name of your checkout in lower case (`vigilansee_postgres_data` for a folder named `VigilanSee`). `docker compose down -v` deletes both.

## What runs

| Service | Port on your machine | What it is |
|---|---|---|
| `vigilansee` | 8080 | the root binary: connects to Postgres, creates its table, then serves the API (`vigilansee-api`). Shares the `vigilansee_data` volume with `core`. |
| `core` | not exposed | the scheduler with the local stages ([run the scheduler](run-the-scheduler.md#local-stages)), restarted on failure |
| `portal` | 3000 | the static landing page and the test page (`portal/`), built with webpack and served by nginx on port 80 inside the container |
| `db` | not exposed | Postgres 16, user, password and database all `vigilansee`; `vigilansee` waits until it is healthy |

## Running the API outside Docker
To iterate on Rust code without rebuilding the image, run only the database in Docker and the binary with cargo. The `db` service doesn't publish its port, so add one first (for example `ports: ["5432:5432"]` under `db`, without committing it), then:

```bash
docker compose up -d db
DATABASE_URL=postgresql://vigilansee:vigilansee@localhost:5432/vigilansee VIGILANSEE_INCOMING=<incoming folder> VIGILANSEE_DATA_DIR=<core data folder> VIGILANSEE_PORTAL_ORIGIN=http://localhost:3000 cargo run
```

## Demo files from R2
The stack doesn't need them. Code that lists or downloads demos (`vigilansee-parser`) needs R2 credentials: copy `.env.example` to `.env` and fill in the two `AWS_*` values ([environment variables](../reference/environment-variables.md)).

## If something fails
- **`port is already allocated`:** something else uses 8080 or 3000. Stop it, or change the left-hand port in `docker-compose.yml` locally.
- **`vigilansee` exits with `DATABASE_URL must be set`:** you ran the binary outside Compose without `DATABASE_URL`; see "Running the API outside Docker".
