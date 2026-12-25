# CLAUDE.md

Guidance for AI coding agents working in this repository. Everything here is true as of 2026-12-21. If something you find in the repo contradicts this file, trust the repo and tell the human; don't fill the gap yourself.

## What VigilanSee is

A server-side behavioural anti-cheat for Counter-Strike 2. It analyses recorded matches (demo files) and scores how players behave. Nothing runs on the player's machine and VigilanSee never bans: it reports to the game studio. It is an Epitech EIP project; a jury reads the project's documents, so they must reflect the team's own reasoning.

## What exists today (dev)

- Cargo workspace (edition 2024), members `vigilansee-api`, `vigilansee-db`, `vigilansee-parser`, `vigilansee-core`. The root binary `src/main.rs` connects to the database, then starts the API.
- `vigilansee-api`: Axum on `0.0.0.0:8080`. `GET /` returns a hello string; `POST /users` is a stub: it returns 201 for a valid request and stores nothing.
- `vigilansee-db`: connection pool, creates one table `players (id, steam_id, risk_factor)` at startup with `CREATE TABLE IF NOT EXISTS`. There are no migrations and no sqlx query cache.
- `vigilansee-parser`: only an R2 bucket client, not wired into any binary. Its 3 tests are `#[ignore]` (they need R2 credentials). Being replaced by the local intake pipeline.
- `vigilansee-core`: the scheduler. Scans `incoming/`, runs a fixed parse pool sized at startup from free memory and cores, a hard timeout per parse, restart recovery of pending demos, scoring alongside, a per-job log by hash. The four stages are traits (`Admit`, `Parse`, `Store`, `Score`). Its binary runs only with dry-run stand-in stages (`VIGILANSEE_STAGES=dry-run`), reads `VIGILANSEE_*` variables, stops on Ctrl-C or SIGTERM, and exits 1 when no parse worker is left. It is not in `docker-compose.yml`.
- `portal/`: static page built with webpack (snabbdom, TypeScript checks, Biome), served by nginx. It makes no API calls.
- `docker-compose.yml`: `vigilansee` on 8080, `portal` on 3000, Postgres 16 (internal only, persistent volume).
- ML research is in Python and is NOT on `dev`: `ml/` and `experiments/` live on `ml_levelONE_verification`, `exp/shrinkage-k`, `feature/benchmark`, `feature/tick-parser`, `exp/tick-features`, `exp/heldout-singapore`. Scripts run with `uv run` and inline dependency metadata. Demo data, tick tables and fingerprints live in `data/`, which is never committed. The 6 PGL Major Singapore 2026 matches are the held-out set: never tune anything on them.

Not built, don't describe as existing: the real scheduler stages (intake/quarantine, parse sandbox, storage, scoring engine), sync manager, Hugging Face storage, authentication, encryption at rest, hashed player IDs.

## Branches and merging

`dev` and `main` are protected: changes go through a pull request with one approval from someone other than the author and green checks (`check`, `build (vigilansee)`, `build (portal)`, `attribution`, `portal`). Nobody can bypass this. `main` only receives promotions from `dev` (tag `v0.1.0` was the first).

## Commands that work

```bash
docker compose up -d --build        # API on :8080, portal on :3000
curl http://localhost:8080/         # Hello, VigilanSee!
docker compose down

# What CI runs (.github/workflows/ci.yml); run before pushing
cargo fmt --all -- --check
cargo clippy --workspace --all-targets --all-features --locked -- -D warnings
cargo build --workspace --all-targets --locked
cargo test --workspace --all-features --locked
(cd portal && npm ci --ignore-scripts && npm run lint && npm run format:check && npm run typecheck)

# Scheduler with dry-run stages: export the VIGILANSEE_* variables first (docs/how-to/run-the-scheduler.md)
cargo run -p vigilansee-core
```

## Where things are documented

- `docs/` (Diataxis: `reference/`, `how-to/`, `explanation/`) is the only documentation system.
- This file lives on `dev` only. `release.yml` strips it (and `.claude/`) when `dev` is promoted to `main`.
- ADRs: `docs/explanation/decisions/`. Research log: `docs/explanation/research-log/`.

## Hard rules

1. Never `git commit`, `git push` or merge. Thierry reviews and commits himself. Stage files by name, never `git add .`. Never commit `data/`, `tmp/`, `.env` or anything under `.claude/`. Never add Co-Authored-By, Claude-Session or any other AI trailer to a commit message.
2. Never create, append to or amend an ADR unless a human asks for that specific ADR in this session. Never invent options, reasons or consequences: a human dictates them, you only format them. If a section is missing, say so; don't fill it.
3. ADR format: date, status, deciders; context and problem; a short summary; at least two options the team really weighed; the decision and why; consequences accepted. Start from the problem. A changed decision gets a new ADR that supersedes the old one; never edit an accepted ADR in place. No PR numbers, issue numbers, branch names, benchmark tables or questions to teammates inside an ADR.
4. Target architecture and current architecture are separate documents. Never mix built and planned parts in one page or diagram. No issue numbers in documents written for the jury.
5. Never add documentation changes, workflows, bots or automation on your own initiative, per PR or otherwise. No generated charts, diagrams or summaries nobody asked for.
6. Every number in a document comes from a file in the repo, linked. No number from memory.
7. Writing style: plain, short sentences. No emojis, no em dashes. English in the repo; French for anything addressed to the mentor.
8. When unsure, ask. Don't guess.
9. Nothing you produce credits an AI. No Co-Authored-By, Claude-Session or "Generated with/by" line in commits, pull requests, issues or comments. Never create or edit a pull request, issue or comment through the GitHub API or `gh`: some tools add an AI footer and an app label to anything they post, and editing doesn't remove the label. When a session is allowed to push, it pushes branches only and gives Thierry the title and description to post himself. The `Attribution` check fails any pull request that breaks this.
