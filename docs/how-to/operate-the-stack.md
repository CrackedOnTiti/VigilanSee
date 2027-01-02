---
title: Operate the stack
status: current
last_reviewed: 2026-12-21
---

# Operate the stack

Day-to-day tasks on the Docker Compose stack: start and stop, logs, health, database backups. Also what the scheduler's exit codes mean. Source of truth: [`docker-compose.yml`](../../docker-compose.yml). First start: [run the stack locally](run-the-stack-locally.md).

Run every command from the repo root.

## Start and stop

| Command | What it does |
|---|---|
| `docker compose up -d --build` | builds the images and starts the three services |
| `docker compose up -d` | starts them with the images already built |
| `docker compose stop` | stops the containers and keeps them |
| `docker compose start` | starts stopped containers again |
| `docker compose restart vigilansee` | restarts one service (`vigilansee`, `portal` or `db`) |
| `docker compose down` | stops and removes the containers; keeps the database volume |
| `docker compose down -v` | also deletes the database volume and its data |

`docker-compose.yml` sets no restart policy. A container that stops, or a machine that reboots, leaves the service down until you start it again.

## Logs

Each service writes to its standard output. Docker keeps it with its default logging driver: the compose file sets none.

```bash
docker compose logs vigilansee        # the API
docker compose logs -f vigilansee     # follow it
docker compose logs portal            # nginx access and error log
docker compose logs db                # Postgres
```

What the API logs:
- At startup, `DB initialized.` and `VigilanSee API listening on 0.0.0.0:8080`.
- Nothing per request: no request logging is set up in [`vigilansee-api/src/web.rs`](../../vigilansee-api/src/web.rs).

## Health check

| Service | Check |
|---|---|
| `db` | a health check in `docker-compose.yml`: `pg_isready -U vigilansee` every 5 s, 5 s timeout, 5 retries. `docker compose ps` shows `(healthy)`. The API starts only once it passes. |
| `vigilansee` | no health endpoint and no health check are defined yet. `curl -i http://localhost:8080/` answering `200 OK` shows the API is up. |
| `portal` | no health check is defined yet. `curl -I http://localhost:3000/` answering `200 OK` shows nginx is up. |

```bash
docker compose ps
docker compose exec db pg_isready -U vigilansee
```

## The Postgres volume

The database lives in the named volume `postgres_data`. Compose prefixes it with the project name, which is the checkout's folder name in lower case: `vigilansee_postgres_data` for a folder named `vigilansee`.

```bash
docker volume ls
```

It survives `docker compose down` and is deleted by `docker compose down -v`. The user, password and database name are all `vigilansee` ([environment variables](../reference/environment-variables.md#set-by-docker-compose-for-postgres)).

### Back up

With the stack running, dump the database to a folder outside the checkout. Inside the checkout, Git can pick the file up and `COPY . .` sends it to Docker.

The dump goes to a private temporary file in the same folder first. It replaces the previous dump only if `pg_dump` succeeded and wrote the dump to the end. The end is checked on the last non-empty line: it must be the `\unrestrict` command with the same key as the `\restrict` command near the start of the file. A data row cannot fake it: in the dump's data sections every backslash is doubled, so no row starts with a single `\`. If any step fails, the temporary file is removed, the previous dump stays as it was and the block ends with a non-zero status:

```bash
mkdir -p ~/vigilansee-backups
if tmp=$(mktemp ~/vigilansee-backups/.vigilansee.sql.XXXXXX) \
  && docker compose exec -T db pg_dump -U vigilansee -d vigilansee > "$tmp" \
  && key=$(sed -n 's/^\\restrict \([[:alnum:]]*\)$/\1/p' "$tmp" | head -n 1) \
  && test -n "$key" \
  && test "$(grep -v '^[[:space:]]*$' "$tmp" | tail -n 1)" = "\\unrestrict $key" \
  && mv "$tmp" ~/vigilansee-backups/vigilansee.sql; then
  echo "dump OK"
else
  rm -f -- "$tmp"
  echo "dump FAILED, previous dump kept" >&2
  false
fi
```

`mktemp` creates the file readable by you only. In the same folder, `mv` replaces the previous dump in one step, so there is never a half-written `vigilansee.sql`. The last command, `false`, gives a script the failure status; pasted into a terminal, it does not close the shell.

The check needs a `pg_dump` that writes the `\restrict` and `\unrestrict` lines: 13.22, 14.19, 15.14, 16.10, 17.6 or a later minor release, or 18 and later. Checked with the official `postgres` images: 13.22, 14.19, 15.14, 16.10, 17.6 and 18 write them; 13.21, 14.18, 15.13, 16.9 and 17.5 do not. `pg_dump` runs in the `db` container, so it is the version of the `postgres:16` image: see it with `docker compose exec db pg_dump --version`. With an older client the check always fails: pull a newer image with `docker compose pull db` and recreate the container with `docker compose up -d db` (the volume is kept), then dump again.

If it does not print `dump OK`, do not go on to the restore: `docker compose down -v` would delete the only good copy.

Before you remove the original volume, restore the dump into a separate, temporary database and check it, then remove that database:

```bash
docker compose exec -T db createdb -U vigilansee vigilansee_restore_check
docker compose exec -T db psql -v ON_ERROR_STOP=1 -q -U vigilansee -d vigilansee_restore_check < ~/vigilansee-backups/vigilansee.sql
docker compose exec -T db psql -U vigilansee -d vigilansee_restore_check -c 'SELECT count(*) FROM players;'
docker compose exec -T db psql -U vigilansee -d vigilansee -c 'SELECT count(*) FROM players;'
docker compose exec -T db dropdb -U vigilansee vigilansee_restore_check
```

The restore must end without an error, and the two counts must match. If the restore fails, the dump is not usable: keep the volume and find the cause first.

### Restore

The API creates its table at startup, so restore into an empty volume before the API starts:

```bash
docker compose down -v
docker compose up -d --wait db
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U vigilansee -d vigilansee < ~/vigilansee-backups/vigilansee.sql
docker compose up -d
```

`docker compose down -v` deletes the current data: back it up and check the dump first. With `ON_ERROR_STOP=1`, `psql` stops at the first error and exits with a non-zero code. If it does, fix the cause and restore again into an empty volume before you start the API.

## Scheduler exit codes

The scheduler (`vigilansee-core`) is not part of the compose stack: it runs on its own ([run the scheduler](run-the-scheduler.md)). Its exit codes come from [`vigilansee-core/src/main.rs`](../../vigilansee-core/src/main.rs).

| Code | When | What it logs |
|---|---|---|
| `0` | it stopped after Ctrl-C (SIGINT) or SIGTERM. Running jobs finished or timed out first. | `shutdown signal received`, then `stopped` |
| `1` | a variable is missing or invalid | `cannot read the settings` |
| `1` | free memory or cores cannot be read (`/proc/meminfo` is missing) | `cannot read free memory and cores` |
| `1` | the settings are refused, for example `VIGILANSEE_PARSE_TIMEOUT_SECS` not above `VIGILANSEE_SANDBOX_TIMEOUT_SECS` | `invalid scheduler settings` |
| `1` | it cannot listen for shutdown signals | `cannot listen for shutdown signals` |
| `1` | every parse worker has stopped, so it stopped scanning | `stopped on a failure` with `no parse worker is left` |

A supervisor or a restart policy can restart it on code `1`. In dry-run, files stay in `incoming/`, and a restart scans them again, including files already processed. With a persistent intake, the scheduler also asks for pending demos at startup.
