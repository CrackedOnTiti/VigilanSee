<div align="center">

# VigilanSee

<img src="docs/assets/vigilanSee_logo.png" alt="VigilanSee Logo" width="150"/>

**No bloat. No client. No compromise: security the way it should be.**

</div>

---

## What is VigilanSee?

A server-side behavioural anti-cheat for Counter-Strike 2. It analyses recorded matches (demo files) and scores how players behave. Nothing runs on the player's machine and VigilanSee never bans: it reports to the game studio. It is an Epitech EIP project.

---

## Prerequisites

- To run the stack: Docker with the Compose plugin (`docker compose version` works), and ports 8080 and 3000 free.
- To build and test the code: Rust stable with `rustfmt` and `clippy` (the crates use edition 2024), and Node.js 22 for the portal checks ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

## Install

```bash
git clone https://github.com/CrackedOnTiti/vigilansee.git
cd vigilansee
```

## Quick start

```bash
docker compose up -d --build
curl http://localhost:8080/
docker compose down
```

The `curl` call returns `Hello, VigilanSee!`. The portal is at <http://localhost:3000>. [`docker-compose.yml`](docker-compose.yml) starts three services:
- `vigilansee`: the API, on port 8080.
- `portal`: the static web page, on port 3000.
- `db`: Postgres 16, internal only, with its data in a named volume.

Step by step: [run the stack locally](docs/how-to/run-the-stack-locally.md).

## Configuration

Configuration is read from environment variables. Docker Compose sets `DATABASE_URL` for the API. Every variable, its type, default and the file that reads it: [environment variables](docs/reference/environment-variables.md). [`.env.example`](.env.example) lists the ones you set by hand.

## Main commands

| Command | What it does |
|---|---|
| `docker compose up -d --build` | builds and starts the API, the portal and Postgres |
| `docker compose logs vigilansee` | shows the API's log |
| `docker compose down` | stops the stack and keeps the database volume |
| `cargo run` | runs the API outside Docker; needs `DATABASE_URL` |
| `cargo run -p vigilansee-core` | runs the scheduler with dry-run stages; needs the `VIGILANSEE_*` variables ([run the scheduler](docs/how-to/run-the-scheduler.md)) |

## Folder structure

| Path | Contents |
|---|---|
| `src/` | the root binary: connects to Postgres, then serves the API |
| `vigilansee-api/` | the HTTP API (Axum) |
| `vigilansee-db/` | Postgres access (sqlx) |
| `vigilansee-core/` | the scheduler and its binary |
| `vigilansee-parser/` | a Cloudflare R2 client for demo files, not used by any binary |
| `portal/` | the static web page (webpack, served by nginx) |
| `docs/` | the documentation |
| `.github/` | the CI and release workflows |
| `Cargo.toml`, `Cargo.lock` | the Rust workspace |
| `Dockerfile`, `docker-compose.yml` | the API image and the local stack |

What each crate does: [workspace crates](docs/reference/crates.md).

## Running the tests

The four checks CI runs on the Rust workspace, from the repo root:

```bash
cargo fmt --all -- --check
cargo clippy --workspace --all-targets --all-features --locked -- -D warnings
cargo build --workspace --all-targets --locked
cargo test --workspace --all-features --locked
```

The 3 tests of `vigilansee-parser` are ignored: they need R2 credentials. CI also checks the portal:

```bash
cd portal
npm ci --ignore-scripts
npm run lint
npm run format:check
npm run typecheck
```

If a check fails: [fix a failing CI check](docs/how-to/fix-a-failing-ci-check.md).

## Documentation

- [Documentation index](docs/README.md)
- [HTTP API reference](docs/reference/api.md)
- [Environment variables](docs/reference/environment-variables.md)
- [Run the stack locally](docs/how-to/run-the-stack-locally.md)
- [Operate the stack](docs/how-to/operate-the-stack.md)
- [Run the scheduler](docs/how-to/run-the-scheduler.md)
- [Contributing](CONTRIBUTING.md)

---

## Team

- **M3RICK**
- **Alaidine**
- **Essilem :)**
- **CrackedOnTiti**

## Contributors

- **Keyne PEKAR** (`keynepekar`)
