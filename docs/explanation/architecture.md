---
title: Architecture overview
status: draft
last_reviewed: 2026-12-04
---

# Architecture overview

> Draft. The target architecture is agreed in principle but mostly not built yet. Section 2 says exactly what exists today. Update this page in the same PR as any structural change.

## What VigilanSee is
A server-side behavioural anti-cheat for Counter-Strike 2. Instead of scanning the player's machine, it analyses recorded matches (demo files) and scores how players behave, producing a risk factor per player.

## Why server-side and behavioural
- Nothing runs on the player's computer, so there is no client to tamper with.
- Detection relies on how a player acts (movement, aim, habits) rather than on known cheat signatures.
- The known hard problem: behaviour shifts with context (map, side, team change), which breaks identification. Profiles are therefore built per player, then per map and side, and shrunk toward the player's global profile.

## Product principles
- **No kernel-level software:** nothing is installed on the player's machine.
- **VigilanSee never bans:** it produces reports. What to do with a player is the game studio's decision.
- **Reports fit the studio:** from a full analytical breakdown to a single confidence score, whatever its workflow needs.
- **No data selling,** in any form.
- **Player identities are hashed at intake, before storage:** VigilanSee never stores or sees raw account IDs. (Being implemented in #88; the research datasets still use raw SteamIDs.)

## 1. Target architecture

```mermaid
flowchart TB
    downloads["Downloads<br/>HLTV, R2"]
    testers["Testers, clients"]
    portal["Portal<br/>follow analysis"]

    subgraph intake["Intake (#88)"]
        incoming["incoming/<br/>one drop folder"]
        quarantine["Quarantine + validation<br/>hash, magic bytes, limits"]
        parser["Sandboxed parser<br/>extract, anonymize"]
        incoming --> quarantine --> parser
    end

    subgraph core["Core service (main loop)"]
        api["API<br/>Axum, serves the portal"]
        scheduler["Scheduler<br/>polls incoming/, launches jobs"]
        scoring["Scoring engine<br/>profiles, RiskFactor"]
    end

    subgraph data["Data layer"]
        pg[("Postgres<br/>player, map, side")]
        sync["Sync manager<br/>session start, close"]
        hf[("Hugging Face<br/>shared dataset")]
        pg <--> sync <--> hf
    end

    ml["ML research suite<br/>outside the runtime"]

    downloads --> incoming
    testers --> incoming
    testers --> portal
    portal --> api
    scheduler -- launch --> quarantine
    parser -- done --> scheduler
    parser --> pg
    scoring <--> pg
    core -- sync call --> sync
    pg --> ml
```

The system is split into three groups plus one outside component.

**Intake.** The only way data enters the system. Every demo, whether downloaded by the team or sent by a beta tester, is dropped into `incoming/`. It is treated as hostile: renamed to its SHA-256 hash, moved to a non-executable quarantine, validated by content (CS2 magic bytes, size and decompression limits, malware scan), then parsed in a sandbox with no network and hard CPU, memory and time limits. Steam IDs and names are replaced with a keyed hash before anything is written. Rejected files go to `rejected/` with the reason. Full requirements: issue #88.

**Core service.** The main loop that keeps everything running.
- The **scheduler** checks `incoming/` on a timer. When files are waiting, it launches the intake job and waits. When the parser finishes, it reports back, and the scheduler goes back to checking the folder. Only one intake job runs at a time, so a slow or failing demo cannot pile up work.
- The **scoring engine** reads the extracted data from Postgres, updates player profiles and writes the RiskFactor back.
- The **API** (Axum) serves the portal: upload status, analysis progress, results.

**Data layer.** Postgres is the working database on our side. Hugging Face holds the shared dataset. The **sync manager** keeps the two in step in both directions. The core calls it at the start and end of each session, and can call it at other points. The conflict rule (which side wins when both changed) is not decided yet and will get its own ADR.

**Portal.** What beta testers and clients see: their uploads and how the analysis of their games is progressing. It only talks to the API, never to the database or the intake folders.

**ML research suite** (`ml/`, Python). Benchmarks, evaluation and feature research. It pulls from the local Postgres and is not part of the runtime: nothing in production depends on it, and it never writes back.

## 2. Current state (December 2026)

```mermaid
flowchart LR
    subgraph compose["docker compose, dev branch"]
        portal["portal<br/>static page, :3000"]
        app["vigilansee + api<br/>Axum stub, :8080"]
        pg[("Postgres 16<br/>players table")]
        app --> pg
    end

    parsercrate["vigilansee-parser<br/>crate, not wired in"]
    r2[("Cloudflare R2<br/>bucket, no source yet")]
    parsercrate -.-> r2

    subgraph research["ML research, Python, not on dev"]
        dp["demoparser2"] --> extract["extract.py<br/>fingerprint per map"] --> bench["evaluate / benchmark"]
    end

    hltv["HLTV"] --> aymeric["Manual download<br/>2 at a time, from a list"] --> dp
```

| Part | Status |
|------|--------|
| Portal | Static landing page (PR #27). No form, no API call. |
| API | Axum router with a hello-world route and a stub `create_user`. |
| Postgres | Running in compose. One table: `players (id, steam_id, risk_factor)`, created by `init_db`. No migrations yet. |
| Intake (#88) | Assigned, not started on GitHub. Replaces the old parser. |
| `vigilansee-parser` | Deprecated. R2 client only, bucket and endpoint hardcoded. To be reused then removed by #88. |
| Scheduler, scoring engine, sync manager | Not started. |
| Hugging Face | Being tested (#44). No data on it yet. |
| ML research | Working on real data, but on branches with no shared history with `dev` (`feature/benchmark`, `feature/tick-parser`, `exp/shrinkage-k`). Fingerprint CSVs are passed around by hand. |
| Demo data | Pro demos from HLTV, downloaded by hand. The first dataset was lost and is being re-downloaded. |

The biggest gap is that the working pipeline (Python) and the service (Rust) are not connected yet. The intake, scheduler and sync manager are what connect them.

## 3. Points of failure

| What goes wrong | Effect | Mitigation (planned unless stated) |
|---|---|---|
| A crafted or broken demo crashes the parser | Without isolation, the whole pipeline stops | Sandboxed parse per demo with resource limits; a crash means a rejected file, never a stopped service (#88) |
| The parser hangs or runs forever | Scheduler blocked, nothing else is processed | Hard timeout on the intake job; the scheduler marks the demo rejected and moves on |
| Postgres is down | No scoring, no portal data, parser output has nowhere to go | Files stay in quarantine until the database is back; nothing is lost because the demo is only removed after a successful write |
| Hugging Face unreachable or rate-limited | Sync fails | Local Postgres stays the working copy; the sync manager retries at the next call. The system keeps running |
| Postgres and Hugging Face both changed between syncs | Data silently overwritten | Conflict rule to be decided in an ADR before the sync manager is built |
| Load doubles (twice as many uploads) | `incoming/` grows, analysis takes longer | One job at a time by design, so the queue grows instead of the machine falling over. Disk quota on `incoming/` and per-tester daily limits (#88). A full map takes about 2 GB of RAM to parse, which caps how many can run in parallel |
| HLTV blocks downloads (already happened once) | No new pro data | Download a few at a time; once on Hugging Face, the data no longer depends on HLTV |
| One person holds the only copy of the data (already happened once) | Dataset lost | Hugging Face as the shared copy; re-download list kept in a spreadsheet |
| Poisoned but valid demos | Player baselines and models learn wrong patterns | Sanity checks on parsed values, every row linked to its source demo and submitter so one demo or tester can be purged with one command (#88) |
| Personal data leak | GDPR exposure | IDs hashed at parse time; only derived, anonymised data is pushed to Hugging Face |

## 4. Structural choices

| Choice | Alternative set aside | Why |
|---|---|---|
| One drop folder for every source | Separate paths for downloads and testers | One entry point, no bypass of quarantine |
| Scheduler polling a folder | Event-driven queue (message broker) | Simpler to run and debug at our scale; can be swapped later without touching intake |
| Local Postgres as the working database | Working directly on Hugging Face | Hugging Face is built for versioned datasets, not for live reads and writes |
| ML research outside the runtime | Running research code in production | Research changes daily; the service must stay stable |
| Behavioural analysis of demos, server-side | Client-side anti-cheat | No client to tamper with, no access to players' machines needed |

Decisions are recorded as [ADRs](decisions/README.md). ADR 0003 (demo ingestion through an R2 quarantine, PR #47) is superseded by the local intake design of #88 and needs updating to match.

Data entities and volumes: [data model](../reference/data-model.md). Crates: [workspace crates](../reference/crates.md).

## Open questions
- Conflict rule for the Postgres / Hugging Face sync.
- Whether uploads from testers go through the portal (portal, then API, then `incoming/`) or reach `incoming/` another way. Out of scope for #88.
- Whether the scheduler starts scoring straight after a successful parse, or scoring runs on its own timer.
- When `ml/` joins `dev`, or whether it stays a separate research track.
