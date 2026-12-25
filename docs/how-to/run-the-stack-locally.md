---
title: Run the stack locally
status: current
last_reviewed: 2026-12-21
---

# Run the stack locally

Starts the API, the portal and Postgres on your machine with Docker Compose. Source of truth: [`docker-compose.yml`](../../docker-compose.yml). Logs, backups and other day-to-day tasks: [operate the stack](operate-the-stack.md).

## Before you start
- Docker with the Compose plugin (`docker compose version` works).
- Ports 8080 and 3000 are free.

## Steps
1. From the repo root, build and start everything:
   ```bash
   docker compose up -d --build
   ```
   The first build compiles the API binary in a Rust container ([`Dockerfile`](../../Dockerfile)) and builds the portal in a Node container ([`portal/Dockerfile`](../../portal/Dockerfile)). It takes a few minutes. Compose starts the API only once Postgres answers its health check.
2. Check the API answers:
   ```bash
   curl http://localhost:8080/
   ```
   It returns `Hello, VigilanSee!`. `docker compose logs vigilansee` shows `DB initialized.` and `VigilanSee API listening on 0.0.0.0:8080`.
3. Open the portal at <http://localhost:3000>. The routes the API serves: [HTTP API](../reference/api.md).
4. Stop everything when done:
   ```bash
   docker compose down
   ```
   The database is kept in the `<folder>_postgres_data` volume, where `<folder>` is the name of your checkout in lower case (`vigilansee_postgres_data` for a folder named `VigilanSee`). `docker compose down -v` deletes it too.

## What runs

| Service | Port on your machine | What it is |
|---|---|---|
| `vigilansee` | 8080 | the root binary: connects to Postgres, creates its table, then serves the API (`vigilansee-api`) |
| `portal` | 3000 | the static landing page (`portal/`), built with webpack and served by nginx on port 80 inside the container |
| `db` | not exposed | Postgres 16, user, password and database all `vigilansee`; `vigilansee` waits until it is healthy |

## Running the API outside Docker
To iterate on Rust code without rebuilding the image, run only the database in Docker and the binary with cargo. The `db` service doesn't publish its port, so add one first (for example `ports: ["5432:5432"]` under `db`, without committing it), then:

```bash
docker compose up -d db
DATABASE_URL=postgresql://vigilansee:vigilansee@localhost:5432/vigilansee cargo run
```

## Demo files from R2
The stack doesn't need them. Code that lists or downloads demos (`vigilansee-parser`) needs R2 credentials: copy `.env.example` to `.env` and fill in the two `AWS_*` values ([environment variables](../reference/environment-variables.md)).

## If something fails
- **`port is already allocated`:** something else uses 8080 or 3000. Stop it, or change the left-hand port in `docker-compose.yml` locally.
- **`vigilansee` exits with `DATABASE_URL must be set`:** you ran the binary outside Compose without `DATABASE_URL`; see "Running the API outside Docker".
