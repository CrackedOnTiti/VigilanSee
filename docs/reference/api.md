---
title: HTTP API
status: current
last_reviewed: 2027-01-02
---

# HTTP API

Every route the API serves today. Source of truth: the router in [`vigilansee-api/src/web.rs`](../../vigilansee-api/src/web.rs).

- **Address:** `0.0.0.0:8080`, fixed in the code. With Docker Compose it is published on port 8080 of your machine ([`docker-compose.yml`](../../docker-compose.yml)).
- **Base URL in the examples:** `http://localhost:8080`.
- **CORS:** only the portal's origin, `VIGILANSEE_PORTAL_ORIGIN` ([environment variables](environment-variables.md)). Methods `GET` and `POST`, header `content-type`.
- **Not defined yet:** authentication, versioning and pagination.

The examples of `/` and `/users` were run against `docker compose up` on 2026-12-21. Only the `date` header is left out of the responses.

## Routes

| Method | Path | What it does |
|---|---|---|
| `GET` | `/` | returns a greeting |
| `POST` | `/users` | stub: echoes the username with a fixed id, stores nothing |
| `POST` | `/demos` | takes one demo file and queues it for the scheduler |
| `GET` | `/demos` | lists the demos and their stage |
| `GET` | `/demos/{hash}` | one demo: each player with a score or no score |

Any other path answers `404 Not Found` with an empty body. A known path with another method answers `405 Method Not Allowed` with an empty body and an `allow` header.

## `GET /`

- **Parameters:** none.
- **Response:** `200 OK`, `content-type: text/plain; charset=utf-8`, body `Hello, VigilanSee!`.

```bash
curl -i http://localhost:8080/
```

```http
HTTP/1.1 200 OK
content-type: text/plain; charset=utf-8
content-length: 18

Hello, VigilanSee!
```

## `POST /users`

This route is a stub. It stores nothing, and the database is not touched. The id in the response is always `1337`.

**Request body:** JSON, sent with `Content-Type: application/json`.

| Field | Type | Required | Meaning |
|---|---|---|---|
| `username` | string | yes | echoed back in the response |

Other fields are ignored.

**Response body:** JSON.

| Field | Type | Meaning |
|---|---|---|
| `id` | number | always `1337` |
| `username` | string | the `username` sent |

**Status codes:**

| Status | When | Body |
|---|---|---|
| `201 Created` | the body is JSON with a string `username` | the JSON above |
| `400 Bad Request` | the body is not valid JSON | plain text, starts with `Failed to parse the request body as JSON` |
| `415 Unsupported Media Type` | the `Content-Type: application/json` header is missing | plain text: ``Expected request with `Content-Type: application/json` `` |
| `422 Unprocessable Entity` | valid JSON without a string `username` | plain text, starts with `Failed to deserialize the JSON body into the target type` |
| `405 Method Not Allowed` | any method other than `POST` | empty, with `allow: POST` |

The four error answers come from Axum's `Json` extractor, not from VigilanSee code.

Success:

```bash
curl -i -X POST http://localhost:8080/users -H 'Content-Type: application/json' -d '{"username": "alice"}'
```

```http
HTTP/1.1 201 Created
content-type: application/json
content-length: 30

{"id":1337,"username":"alice"}
```

Missing field:

```bash
curl -i -X POST http://localhost:8080/users -H 'Content-Type: application/json' -d '{"name": "alice"}'
```

```http
HTTP/1.1 422 Unprocessable Entity
content-type: text/plain; charset=utf-8
content-length: 102

Failed to deserialize the JSON body into the target type: missing field `username` at line 1 column 17
```

Invalid JSON:

```bash
curl -i -X POST http://localhost:8080/users -H 'Content-Type: application/json' -d '{"username": '
```

```http
HTTP/1.1 400 Bad Request
content-type: text/plain; charset=utf-8
content-length: 97

Failed to parse the request body as JSON: username: EOF while parsing a value at line 1 column 13
```

No content type:

```bash
curl -i -X POST http://localhost:8080/users -d '{"username": "alice"}'
```

```http
HTTP/1.1 415 Unsupported Media Type
content-type: text/plain; charset=utf-8
content-length: 54

Expected request with `Content-Type: application/json`
```

Wrong method:

```bash
curl -i http://localhost:8080/users
```

```http
HTTP/1.1 405 Method Not Allowed
allow: POST
content-length: 0
```

## Demo routes

For testing the pipeline from the portal ([test a demo from the portal](../how-to/test-a-demo-from-the-portal.md)). The API writes uploads to the scheduler's incoming folder and reads the status record and the store ([local store](local-store.md)). It never opens a demo file. Errors answer JSON `{"error": "..."}`.

### `POST /demos`

**Request:** `multipart/form-data` with one file part whose name ends in `.dem`, at most 1 GiB (`MAX_DEMO_BYTES`). A file name of the held-out set is refused before anything is written (the check is `vigilansee_store::held_out::is_held_out`; the scheduler's admission applies it again). The file is streamed to a hidden file in the incoming folder and hashed on the way, then renamed to `<hash>.dem`. Only after that rename is its status written as `incoming`, and only if it has none: a stage the scheduler wrote is never replaced. The original file name is not kept.

The same bytes sent again are not queued again, with one exception: if the status still says `incoming` but the file is neither in the incoming folder nor in quarantine, an earlier upload never reached the scheduler, and this one is queued (`202`).

| Status | When | Body |
|---|---|---|
| `202 Accepted` | queued | `{"hash": "<sha-256>", "status": "incoming"}` |
| `200 OK` | a demo with this hash was already received: not queued again | `{"hash": "<sha-256>", "status": "<its stage>"}` |
| `400 Bad Request` | no file, a file not named `.dem`, or more than one file | error |
| `413 Payload Too Large` | over 1 GiB | error |
| `422 Unprocessable Entity` | the file name is one of the held-out set | error |

```bash
curl -F "demo=@match-m1.dem" http://localhost:8080/demos
```

### `GET /demos`

A JSON array, most recently updated first. Each item:

| Field | Type | Meaning |
|---|---|---|
| `hash` | string | SHA-256 of the file |
| `status` | string | `incoming`, `admitted`, `parsed`, `stored`, `scored` or `rejected` |
| `reason` | string or null | why it was rejected, or why a stored demo was not scored |
| `updated` | number | seconds since 1970-01-01 UTC |
| `map` | string or null | map name, once stored |

### `GET /demos/{hash}`

The fields of `GET /demos`, plus `players`, in name order (empty until the demo is stored):

| Field | Type | Meaning |
|---|---|---|
| `name` | string or null | in-game name |
| `player` | string | keyed hash of the player's SteamID |
| `score` | number or null | `1 - typicality`; null without enough earlier maps |
| `shown` | string | the score with 3 decimals, or `no score yet` |
| `typicality` | number or null | the typicality |
| `flagged` | boolean or null | typicality above the reference's cut-off |
| `earlier_maps` | number or null | without a score: this player's maps stored before this one |

| Status | When |
|---|---|
| `200 OK` | the demo has a status |
| `400 Bad Request` | `{hash}` is not 64 lowercase hex digits |
| `404 Not Found` | no such demo |
