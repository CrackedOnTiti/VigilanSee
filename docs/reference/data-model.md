---
title: Data model
status: draft
last_reviewed: 2026-12-02
---

# Data model

> Draft. Only the `players` table exists today. Everything else is the proposal from issue #88 and will change once the extracted fields are agreed. Update this page with every new migration.

## Current schema

Created by `init_db` in `vigilansee-db` (no migrations yet):

| Column | Type | Notes |
|---|---|---|
| `id` | `SERIAL` | primary key |
| `steam_id` | `VARCHAR(20)` | unique, raw Steam ID |
| `risk_factor` | `FLOAT` | default 0.0 |

Storing the raw Steam ID goes against the privacy rule in #88. The proposed schema replaces it with a keyed hash.

## Proposed schema

```mermaid
erDiagram
    SUBMITTER ||--o{ DEMO : sends
    DEMO ||--o{ DEMO_PLAYER : contains
    PLAYER ||--o{ DEMO_PLAYER : "appears in"
    PLAYER ||--|| PLAYER_PROFILE : "has baseline"
    PLAYER ||--o{ MAP_SIDE_PROFILE : "has per map and side"
    DEMO ||--o{ REJECTION : "may produce"

    SUBMITTER {
        text id PK "beta tester ID or 'team'"
        int daily_limit
    }
    DEMO {
        text sha256 PK
        text submitter_id FK
        timestamp received_at
        text original_name
        bigint size_bytes
        text map
        text status "quarantined, accepted, rejected"
    }
    REJECTION {
        text demo_sha256 FK
        text reason
        timestamp rejected_at
    }
    PLAYER {
        text player_hash PK "keyed hash of the Steam ID"
        real risk_factor
    }
    DEMO_PLAYER {
        text demo_sha256 FK
        text player_hash FK
        text first_side
    }
    PLAYER_PROFILE {
        text player_hash FK
        jsonb features "global baseline"
        int n_maps
    }
    MAP_SIDE_PROFILE {
        text player_hash FK
        text map
        text side "T or CT"
        jsonb features "shrunk toward the baseline"
        int n_maps
    }
```

Rules carried over from #88:
- No raw Steam IDs or player names in any table.
- Every derived row can be traced back to a `DEMO` and its `SUBMITTER`, so everything from one demo or one tester can be purged with one command.
- Existing migrations are never modified; changes go in new migrations.

## Volumes

| Item | Size | Source |
|---|---|---|
| Players per demo | 10 | one CS2 match |
| Tick rows per demo | about 1.5 M (10 players x 64 ticks/s x 40 min) | `ml/ticks/SCHEMA.md` |
| Tick-level Parquet per demo | about 60 MB, upper estimate | `ml/ticks/SCHEMA.md`, measured on synthetic data |
| Events per demo | tens of thousands of rows, under 1 MB | `ml/ticks/SCHEMA.md` |
| Current pro dataset | 65 matches, 156 maps | re-download list |
| Raw demos for that set | about 100 GB **(verify)** | Hugging Face hosting estimate (#44) |
| Profile rows | 1 baseline + up to (maps x 2 sides) per player | proposed schema |

Proposed split **(verify)**: tick-level data stays in Parquet files and is not loaded into Postgres; the database holds per-demo metadata, profiles and scores. Measure again on the first real demo, since the Parquet figures come from synthetic data.
