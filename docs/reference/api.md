---
title: HTTP API
status: current
last_reviewed: 2026-12-21
---

# HTTP API

Every route the API serves today. Source of truth: the router in [`vigilansee-api/src/web.rs`](../../vigilansee-api/src/web.rs).

- **Address:** `0.0.0.0:8080`, fixed in the code. With Docker Compose it is published on port 8080 of your machine ([`docker-compose.yml`](../../docker-compose.yml)).
- **Base URL in the examples:** `http://localhost:8080`.
- **Not defined yet:** authentication, versioning, CORS headers and pagination.

The examples were run against `docker compose up` on 2026-12-21. Only the `date` header is left out of the responses.

## Routes

| Method | Path | What it does |
|---|---|---|
| `GET` | `/` | returns a greeting |
| `POST` | `/users` | stub: echoes the username with a fixed id, stores nothing |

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
