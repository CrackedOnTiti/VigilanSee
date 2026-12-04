---
title: Server-side service with an api / db / parser workspace (reversal)
status: accepted
date: 2026-11-05
---

# 0005. Server-side service with an api / db / parser workspace (reversal)

- **Author:** CrackedOnTiti (presented in the decision register at the 13 November 2026 mentor meeting)
- **Reverses:** the initial plan of a CLI/TUI client and a core / scorer / ai crate split. That plan was never an ADR; it is described in the deployment guide of the old mdBook, [`documents/mdbook/src/deployment.md` at commit `589f048`](https://github.com/CrackedOnTiti/VigilanSee/blob/589f048/documents/mdbook/src/deployment.md) (2026-03-05).
- **Related:** PR #27 (portal), [ADR 0003](0003-demo-ingestion.md) (demo ingestion)

## Context
The initial plan, in that deployment guide, was a workspace of six crates: `vigilansee-core` (shared types and traits), `-parser`, `-ai` (RAG pipeline with Ollama and Mistral), `-scorer`, `-api` and `-db`. Every library crate depended on `core`. The product was to include a CLI/TUI client.

The client was started on the `feature/cli` branch: a `vigilansee-cli` crate with a fullscreen terminal interface (`ratatui`, `crossterm`), from [`0845f4e`](https://github.com/CrackedOnTiti/VigilanSee/commit/0845f4e) (2026-03-31) to [`4ec4180`](https://github.com/CrackedOnTiti/VigilanSee/commit/4ec4180) (2026-09-01). It was never merged into `dev` or `main`, and the branch was deleted on 2026-11-05.

What VigilanSee became is a server-side service. Demos come in, players are scored, and studios read the reports through an API and a portal. The scoring research moved to Python (`ml/`, outside the runtime), so `scorer` and `ai` were never written.

## Decision
Abandon the CLI/TUI client. Deliver VigilanSee as a server-side service, an API plus a portal: a local site the team develops against, and an exposed port for clients and beta testers. Replace the planned crate split with the workspace that exists: `vigilansee-api`, `vigilansee-db` and `vigilansee-parser` (`Cargo.toml`, `members`).

## Alternatives considered
- **Keep the CLI/TUI client:** a lot of work for little return, and a lot of issues to maintain, especially in Rust. A site served by the service, reachable on a port, is more realistic and much easier to maintain.
- **Keep the six-crate split and fill it in:** `core`, `scorer` and `ai` had no code, and the scoring is being developed in Python first.

## Consequences
- The portal (PR #27) becomes the user-facing entry point, and the upload form of ADR 0003.
- The old docs that describe the split (the mdBook's deployment guide and testing policy, with per-crate rules and coverage targets for `vigilansee-core`, `-scorer`, `-ai`) are dropped with the mdBook, not rewritten. They remain readable at commit `589f048`.
- Where scoring will run inside the service (a new crate, or the parser) is still open.

## Questions for the team
1. Is the Ollama/Mistral component (`vigilansee-ai`) dropped for good, or postponed?
