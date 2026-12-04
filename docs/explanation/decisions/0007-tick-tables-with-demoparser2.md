---
title: Tick-level tables extracted once with demoparser2 (pinned)
status: proposed
date: 2026-11-20
---

# 0007. Tick-level tables extracted once with demoparser2 (pinned)

- **Author:** CrackedOnTiti
- **Related:** issue #36, PR #91, [ADR 0003](0003-demo-ingestion.md) (step 4, processing), [research log: tick extractor verified](../research-log/2026-12-04-tick-extractor-verified.md)

## Context
The next features (aim #37, motor habits #38, movement matrix #39) need per-tick data: positions, view angles, button states, weapon state and game events. The existing pipeline (`ml/extract.py`) computes per-map summaries straight from the demo, so each new feature means parsing every demo again. We also needed a parser that exposes all of these fields for CS2.

## Decision
- **Parser:** demoparser2, a Python library with a Rust core. It is the actively maintained option that exposes every field we need for CS2. The pure Rust alternatives are undocumented for CS2 or abandoned.
- **Extract once:** each demo is parsed once into three Parquet tables with a fixed schema (`ticks`, `events`, `demo`; `ml/ticks/SCHEMA.md`). Features are computed from those tables and never from the demo.
- **Pin the version:** demoparser2 is pinned (0.42.2) together with pandas, numpy and pyarrow, in the scripts' inline metadata.

## Alternatives considered
- **A pure Rust parser (e.g. `source2-demo`):** it would live in the Rust workspace, but it isn't documented for CS2. Revisit if it reaches a stable 1.0.
- **Keep parsing per feature, as `ml/extract.py` does:** no storage cost, but every new feature means a full re-parse, and each feature's code depends on the parser's output directly.
- **Leave demoparser2 unpinned:** the per-map fingerprints computed with an older, unpinned demoparser2 disagree with the same code on the pinned version, which is how we found out (research log entry above).

## Consequences
- Storage and compute, measured on 14 real maps: 16.6 to 24.4 MB of Parquet per 40 minutes. Extraction takes 29 to 65 s per map, with a peak of about 2.8 GiB of RAM per worker (`ml/ticks/SCHEMA.md`, `ml/ticks/TIMINGS.md`).
- The parser's output is checked: `extract_ticks.py` verifies the columns it gets back, because demoparser2 silently drops a field it doesn't know. Game patches already changed the available fields once.
- Upgrading demoparser2 is a deliberate change: rerun the checks in `ml/ticks/README.md` and regenerate the tables and fingerprints.
- The tick tables are personal data (SteamIDs and behaviour): they stay in `data/`, outside git. For beta testers' demos, ADR 0003's deletion rules cover them as extracted data.
- Parsing stays in Python. Connecting it to the Rust service is part of the intake work (#88).
