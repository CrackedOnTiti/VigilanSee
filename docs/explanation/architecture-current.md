---
title: Current architecture
status: current
last_reviewed: 2027-01-02
---

# Current architecture

What exists on 2 January 2027. The system we are building is described in [Target architecture](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/explanation/architecture-target.md).

VigilanSee is in two halves that are not connected yet. The research code recognises players from real demos, but it is run by hand. The service that will do it automatically has its structure in place, but does not process real demos yet.

## 1. Overview

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    subgraph service["Service, in Rust, on dev"]
        portal["<b>Portal</b><br/>a landing page,<br/>a test page"]
        api["<b>API</b><br/>takes demos,<br/>shows scores"]
        core["<b>Core</b><br/>scheduler with<br/>local stages"]
        pg[("<b>Postgres</b><br/>one empty table")]
        api --> pg
    end
    intake["<b>Intake</b><br/>built in part,<br/>not merged"]
    subgraph research["Research, in Python, on branches"]
        extract["<b>Extraction</b><br/>works on real demos"] --> bench["<b>Benchmark</b><br/>works on real demos"]
    end
    service ~~~ intake ~~~ research
    classDef portalLight fill:#dbeafe,stroke:#2563eb,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef core fill:#7c3aed,stroke:#4c1d95,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef dataLight fill:#fce7f3,stroke:#be185d,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef missing fill:#ffffff,stroke:#94a3b8,color:#475569,stroke-width:2px,stroke-dasharray:6 4
    classDef outside fill:#f1f5f9,stroke:#64748b,color:#1f2937,stroke-width:2px
    classDef zone fill:#f8fafc,stroke:#cbd5e1,color:#1f2937,stroke-width:1px
    class portal,api portalLight
    class core core
    class pg dataLight
    class intake missing
    class extract,bench outside
    class service,research zone
    linkStyle 0 stroke:#be185d,stroke-width:3px
    linkStyle 1 stroke:#64748b,stroke-width:3px
```

| Block | Today | Missing compared with the target |
|---|---|---|
| Portal | A landing page, a test page to upload a demo and read its scores, and an API for it | Import page, dashboard, accounts |
| Intake | File checks, quarantine, virus scan and isolated containers are built, on a branch | Merge into `dev`, the parser itself, hashed identities |
| Core | The scheduler runs real local stages: admission stand-in, parse, store, score | The intake and the sandbox in place of the local admission and parse |
| Data | Vectors and scores in one SQLite file, a stand-in; Postgres runs with one empty table | Postgres tables, data balancer, Hugging Face sync |
| Research | Works on real demos | Merge into `dev`, connection to the service |

## 2. The service

One command, `docker compose up`, starts four containers on a developer's computer.

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    browser(["Browser"]) --> portal["<b>Portal</b><br/>static page<br/>port 3000"]
    browser --> api["<b>API</b><br/>demo routes<br/>port 8080"]
    api -- "creates the table<br/>at startup" --> pg[("<b>Postgres</b><br/>players table,<br/>nothing in it")]
    api -- "uploads, reads<br/>status and scores" --> shared[("<b>Shared folder</b><br/>incoming, SQLite,<br/>status record")]
    core["<b>Core</b><br/>local stages"] -- "admits, parses,<br/>stores, scores" --> shared
    classDef outside fill:#f1f5f9,stroke:#64748b,color:#1f2937,stroke-width:2px
    classDef portal fill:#2563eb,stroke:#1e3a8a,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef portalLight fill:#dbeafe,stroke:#2563eb,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef dataLight fill:#fce7f3,stroke:#be185d,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef core fill:#7c3aed,stroke:#4c1d95,color:#ffffff,stroke-width:2px,rx:8,ry:8
    class browser outside
    class portal portal
    class api portalLight
    class pg,shared dataLight
    class core core
    linkStyle 0,1 stroke:#2563eb,stroke-width:3px
    linkStyle 2,3 stroke:#be185d,stroke-width:3px
    linkStyle 4 stroke:#7c3aed,stroke-width:3px
```

- **Portal:** presents the project. A test page, `test.html`, uploads a demo, lists the demos with their status, and shows each player's score or "no score yet".
- **API:** takes an upload into the core's incoming folder, and reads the status record and the SQLite file. It never opens a demo file. It also keeps its greeting and its stub route.
- **Core:** the scheduler with the local stages, in its own container. It shares a folder with the API.
- **Postgres:** the service creates a `players` table with a Steam ID and a RiskFactor. Nothing writes to it. The target replaces it, because we will not store Steam IDs.

To run it: [Run the stack locally](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/how-to/run-the-stack-locally.md).

## 3. The scheduler

The part of the core that is built. With the local stages it runs in the `core` container; it can also run on its own.

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    watch["<b>Watch</b><br/>incoming/"] --> queue["<b>Queue</b>"]
    queue --> workers["<b>Workers</b><br/>several at once"]
    workers --> parse["<b>Parse</b><br/>stand-in"]
    parse --> store["<b>Store</b><br/>stand-in"]
    store --> score["<b>Score</b><br/>stand-in"]
    classDef core fill:#7c3aed,stroke:#4c1d95,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef missing fill:#ffffff,stroke:#94a3b8,color:#475569,stroke-width:2px,stroke-dasharray:6 4
    class watch,queue,workers core
    class parse,store,score missing
    linkStyle 0,1 stroke:#7c3aed,stroke-width:3px
    linkStyle 2,3,4 stroke:#94a3b8,stroke-width:3px
```

- **Works today:** it finds new files, queues them, and processes several at once. It sets the number of workers from the free memory and processor cores, stops waiting for a parse that takes too long, and shuts down cleanly.
- **Stand-ins:** with the dry-run stages, parse, store and score only write a line in the log. The files are not read or moved.
- **Local stages:** with the local stages, the scheduler admits, parses, stores and scores real demos on one machine, without a sandbox. Admission there is a temporary stand-in for the intake. Details: [run the scheduler](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/how-to/run-the-scheduler.md#local-stages).

This lets us test the scheduler before the other blocks are ready. To run it: [Run the scheduler](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/how-to/run-the-scheduler.md).

## 4. The research code

Separate Python programs, run by hand on a developer's computer.

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    hltv(["Pro demos<br/>from HLTV"]) -- "downloaded<br/>by hand" --> parser["<b>demoparser2</b><br/>reads the demo"]
    parser --> ticks["<b>Match data</b><br/>every moment<br/>of the match"]
    parser --> prints["<b>Player habits</b><br/>one file per map"]
    ticks --> bench["<b>Benchmark</b><br/>do we recognise<br/>the player?"]
    prints --> bench
    classDef outside fill:#f1f5f9,stroke:#64748b,color:#1f2937,stroke-width:2px
    classDef intake fill:#15803d,stroke:#14532d,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef data fill:#be185d,stroke:#fbcfe8,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef core fill:#7c3aed,stroke:#4c1d95,color:#ffffff,stroke-width:2px,rx:8,ry:8
    class hltv outside
    class parser,ticks intake
    class prints data
    class bench core
    linkStyle 0,1 stroke:#15803d,stroke-width:3px
    linkStyle 2 stroke:#be185d,stroke-width:3px
    linkStyle 3,4 stroke:#7c3aed,stroke-width:3px
```

- **Tested on:** 14 maps from 5 professional matches.
- **Speed:** 29 to 65 seconds per map, with about 3 GB of memory for the largest one. Details: [research log](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/explanation/research-log/2026-12-04-tick-extractor-verified.md).
- **Privacy:** the research files still contain real Steam IDs. Hashed identities arrive with the intake.
- **Where it is:** on separate branches, not on `dev` yet.

## 5. Automatic checks

Every pull request into `dev` is checked before it can be merged: code format, common mistakes, build and tests. The two container images are also built. One other person must approve.

## What connects the two halves

Three pieces sit between the research and the service: the real parser in the intake, the storage of its results, and the scoring engine that applies what the research found.

- **Storage and scoring engine:** built, and run by the scheduler's local stages. The store is one SQLite file with hashed player identities, a temporary stand-in for Postgres. The engine scores each player's map against their two most recent earlier maps, and gives no score without them. Details: [local store and scoring reference](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/reference/local-store.md).
- **Parser:** the Rust extractor reads real demos. The local stages call it inside the scheduler's process, without a sandbox. The intake is not merged.
