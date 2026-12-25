---
title: Target architecture
status: draft
last_reviewed: 2026-12-23
---

# Target architecture

VigilanSee analyses recorded Counter-Strike 2 matches, called demos, to learn how each player usually plays. For the beta, it answers one question: is the person playing on this account the player we know? Cheat detection comes later, on the same foundation.

This page describes the system we are building. It starts with the whole system, then opens each block one at a time. What runs today is described in [Current architecture](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/explanation/architecture-current.md).

## 1. The whole system

Demos go in. A score per player comes out.

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    testers(["Beta testers"]) --> portal["<b>PORTAL</b><br/>import page, dashboard"]
    hltv(["Pro demos<br/>from HLTV"]) --> intake
    portal --> intake["<b>INTAKE</b><br/>check and parse"]
    intake --> core["<b>CORE</b><br/>organise and score"]
    core --> data[("<b>DATA</b><br/>player profiles")]
    data --> score(["Score per player<br/>on the dashboard"])
    classDef outside fill:#f1f5f9,stroke:#64748b,color:#1f2937,stroke-width:2px
    classDef portal fill:#2563eb,stroke:#1e3a8a,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef intake fill:#15803d,stroke:#14532d,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef core fill:#7c3aed,stroke:#4c1d95,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef data fill:#be185d,stroke:#fbcfe8,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef portalLight fill:#dbeafe,stroke:#2563eb,color:#1f2937,stroke-width:2px,rx:8,ry:8
    class testers,hltv outside
    class portal portal
    class intake intake
    class core core
    class data data
    class score portalLight
    linkStyle 0,5 stroke:#2563eb,stroke-width:3px
    linkStyle 1,2 stroke:#15803d,stroke-width:3px
    linkStyle 3 stroke:#7c3aed,stroke-width:3px
    linkStyle 4 stroke:#be185d,stroke-width:3px
```

| Block | Color | What it is responsible for | Depends on |
|---|---|---|---|
| **Portal** | Blue | Receiving testers' demos, showing progress and scores | Core, Data |
| **Intake** | Green | Making sure a file is a safe, real demo, then extracting its data | Podman, ClamAV, demoparser |
| **Core** | Purple | Deciding what runs and when, and computing the scores | Intake, Data |
| **Data** | Pink | Keeping player profiles correct, and sharing a copy with the team | Postgres, Hugging Face |

The research code, in Python, is outside this system. It reads the data to test new ideas. Nothing in the service depends on it.

## 2. Portal

One website with two sides. The import page is public. The dashboard stays local, for the team.

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    tester(["Beta tester"]) --> import["<b>Import page</b><br/>public"]
    team(["Team"]) --> dash["<b>Dashboard</b><br/>local"]
    import -- "demo file" --> api["<b>API</b>"]
    dash -- "asks for progress<br/>and scores" --> api
    api -- "writes the file" --> incoming["<b>Intake</b><br/>incoming/ folder"]
    api -- "reads" --> pg[("<b>Data</b><br/>Postgres")]
    core["<b>Core</b><br/>scheduler"] -. "progress" .-> api
    classDef outside fill:#f1f5f9,stroke:#64748b,color:#1f2937,stroke-width:2px
    classDef portal fill:#2563eb,stroke:#1e3a8a,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef intakeLight fill:#dcfce7,stroke:#15803d,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef dataLight fill:#fce7f3,stroke:#be185d,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef coreLight fill:#ede9fe,stroke:#7c3aed,color:#1f2937,stroke-width:2px,rx:8,ry:8
    class tester,team outside
    class import,dash,api portal
    class incoming intakeLight
    class pg dataLight
    class core coreLight
    linkStyle 0,1,2,3 stroke:#2563eb,stroke-width:3px
    linkStyle 4 stroke:#15803d,stroke-width:3px
    linkStyle 5 stroke:#be185d,stroke-width:3px
    linkStyle 6 stroke:#ea580c,stroke-width:3px,stroke-dasharray:6 4
```

- **In:** a demo file from a tester.
- **Out:** the file in the `incoming/` folder, and the progress and scores on the dashboard.
- **Why the API is in the middle:** the two pages never touch the folders or the database. The public side can only do one thing: send a file.

## 3. Intake

The only way data enters the system. Every demo is treated as hostile, including the ones we download ourselves.

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    incoming(["<b>In</b><br/>file in incoming/"]) --> check["<b>Check the file</b><br/>size, type,<br/>CS2 signature"]
    check --> quarantine["<b>Quarantine</b><br/>read-only copy,<br/>named by its hash"]
    quarantine --> scan["<b>Virus scan</b><br/>ClamAV"]
    scan --> parse["<b>Parse</b><br/>extract the<br/>useful data"]
    parse --> hash["<b>Check output,<br/>hide identities</b>"]
    hash --> out(["<b>Out</b><br/>clean data,<br/>to the core"])
    check -. "refused" .-> rejected["<b>rejected/</b><br/>with the reason"]
    scan -. "refused" .-> rejected
    parse -. "refused" .-> rejected
    classDef outside fill:#f1f5f9,stroke:#64748b,color:#1f2937,stroke-width:2px
    classDef intake fill:#15803d,stroke:#14532d,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef coreLight fill:#ede9fe,stroke:#7c3aed,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef refused fill:#fef2f2,stroke:#dc2626,color:#991b1b,stroke-width:2px,rx:8,ry:8
    class incoming outside
    class check,quarantine,scan,parse,hash intake
    class out coreLight
    class rejected refused
    linkStyle 0,1,2,3,4 stroke:#15803d,stroke-width:3px
    linkStyle 5 stroke:#7c3aed,stroke-width:3px
    linkStyle 6,7,8 stroke:#dc2626,stroke-width:3px
```

- **In:** any file dropped in `incoming/`.
- **Out:** the match data with hashed player identities, or a rejected file with its reason.
- **Containers:** the virus scan and the parse each run in a new container, made for that demo and removed afterwards. It has no network, can only read the demo, and has limits on memory, processor and time. A demo that crashes or hangs only loses its own container.
- **Identities:** Steam IDs are replaced by a keyed hash before anything is stored.

## 4. Core

The part that keeps everything moving. It has two jobs: the scheduler and the scoring engine.

### 4.1 Scheduler

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    watch(["<b>In</b><br/>demos in incoming/"]) --> queue["<b>Queue</b>"]
    queue --> w1["Worker 1"]
    queue --> w2["Worker 2"]
    queue --> wn["Worker N"]
    w1 --> store["<b>Data balancer</b><br/>stores the data"]
    w2 --> store
    wn --> store
    store --> score(["<b>Out</b><br/>demo sent<br/>to scoring"])
    classDef intakeLight fill:#dcfce7,stroke:#15803d,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef core fill:#7c3aed,stroke:#4c1d95,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef dataLight fill:#fce7f3,stroke:#be185d,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef coreLight fill:#ede9fe,stroke:#7c3aed,color:#1f2937,stroke-width:2px,rx:8,ry:8
    class watch intakeLight
    class queue,w1,w2,wn core
    class store dataLight
    class score coreLight
    linkStyle 0,1,2,3,7 stroke:#7c3aed,stroke-width:3px
    linkStyle 4,5,6 stroke:#be185d,stroke-width:3px
```

- **In:** the demos waiting in `incoming/`.
- **Out:** each demo stored and sent to scoring, or rejected.
- **Workers:** each worker takes one demo at a time through the parse. Their number is set at startup from the free memory and processor cores. If more demos arrive, the queue grows and the machine does not overload.
- **Scoring does not wait:** one demo can be scored while others are being parsed.
- **After a crash:** demos that were not finished are picked up again at the next start.

### 4.2 Scoring engine

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    demo(["<b>In</b><br/>player's data<br/>in this demo"]) --> compare["<b>Compare</b><br/>how far from<br/>their usual play?"]
    profile[("<b>In</b><br/>player's profile")] --> compare
    compare --> typical["<b>Put in context</b><br/>is that gap normal<br/>from game to game?"]
    typical --> score(["<b>Out</b><br/>score, 0 to 1<br/>how sure we are<br/>it is them"])
    classDef dataLight fill:#fce7f3,stroke:#be185d,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef core fill:#7c3aed,stroke:#4c1d95,color:#ffffff,stroke-width:2px,rx:8,ry:8
    class demo,profile,score dataLight
    class compare,typical core
    linkStyle 0,1,2 stroke:#7c3aed,stroke-width:3px
    linkStyle 3 stroke:#be185d,stroke-width:3px
```

- **In:** what a player did in one demo, and the profile built from their past games.
- **Out:** a score from 0 to 1. A score of 0.5 is an ordinary game for that player. Close to 0 means the game looks unlike them.
- **Not in the beta:** the RiskFactor, a 0 to 100 score that will say how suspicious a player is. It remains the final goal. It needs cheat detection, which the beta does not do.

## 5. Data

### 5.1 Data balancer

Several demos are processed at once, and the same player can be in two of them. The data balancer is the only part allowed to change player data, so two demos can never overwrite each other.

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    new(["<b>In</b><br/>new data<br/>for a player"]) --> used{"Is this player<br/>being used?"}
    used -- "no" --> write["<b>Update</b><br/>the profile"]
    used -- "yes" --> hold[("<b>Held updates</b><br/>temporary table")]
    hold -- "player is free again" --> write
    write --> pg[("<b>Out</b><br/>Postgres")]
    classDef coreLight fill:#ede9fe,stroke:#7c3aed,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef data fill:#be185d,stroke:#fbcfe8,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef dataLight fill:#fce7f3,stroke:#be185d,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef open fill:#fff7ed,stroke:#ea580c,color:#1f2937,stroke-width:3px,stroke-dasharray:6 4
    class new coreLight
    class used,write data
    class pg dataLight
    class hold open
    linkStyle 0,1,4 stroke:#be185d,stroke-width:3px
    linkStyle 2,3 stroke:#ea580c,stroke-width:3px,stroke-dasharray:6 4
```

- **In:** new data from the intake and new scores.
- **Out:** one clean update at a time in Postgres.
- **Example:** demo A is being scored and uses player X. Demo B finishes parsing and also has new data on X. The balancer holds it until A is done, then applies it. The score of A does not change halfway through.
- **Where the updates wait:** in a small temporary table on disk, so a crash does not lose them. Each update is read once, applied, then removed.
- **Why not copy the player's data for each demo:** the copies would take storage space for nothing. Holding the update gives the same protection.

### 5.2 Storage

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    balancer["<b>Data balancer</b>"] --> pg[("<b>Postgres</b><br/>working database")]
    pg <--> sync["<b>Sync manager</b>"]
    sync <--> hf[("<b>Hugging Face</b><br/>shared data")]
    pg --> api["<b>Portal</b><br/>API"]
    pg --> ml["<b>Research code</b><br/>outside the service"]
    classDef data fill:#be185d,stroke:#fbcfe8,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef portalLight fill:#dbeafe,stroke:#2563eb,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef outside fill:#f1f5f9,stroke:#64748b,color:#1f2937,stroke-width:2px
    class balancer,pg,sync,hf data
    class api portalLight
    class ml outside
    linkStyle 0,1,2 stroke:#be185d,stroke-width:3px
    linkStyle 3 stroke:#2563eb,stroke-width:3px
    linkStyle 4 stroke:#64748b,stroke-width:3px
```

- **Postgres** is the database the service works with. It is made for constant small reads and writes.
- **Hugging Face** keeps everyone's database in step. It also means one machine never has the only version: we already lost a dataset that way. It holds extracted data only, never the demos.

### 5.3 Synchronisation

The sync manager runs when the service starts, before any demo is processed, and again when it stops. It compares the local database with Hugging Face and brings the older one up to date.

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    start(["Service starts<br/>or stops"]) --> compare{"Which one is<br/>more recent?"}
    compare -- "same" --> ready(["<b>Both in step</b>"])
    compare -- "Hugging Face" --> pull["<b>Pull</b><br/>into Postgres"]
    compare -- "Postgres" --> push["<b>Push</b><br/>to Hugging Face"]
    compare -. "both changed" .-> merge["<b>Merge</b><br/>not decided"]
    pull --> ready
    push --> ready
    merge -.-> ready
    classDef coreLight fill:#ede9fe,stroke:#7c3aed,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef data fill:#be185d,stroke:#fbcfe8,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef dataLight fill:#fce7f3,stroke:#be185d,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef open fill:#fff7ed,stroke:#ea580c,color:#1f2937,stroke-width:3px,stroke-dasharray:6 4
    class start coreLight
    class compare,pull,push data
    class ready dataLight
    class merge open
    linkStyle 0,1,2,3,5,6 stroke:#be185d,stroke-width:3px
    linkStyle 4,7 stroke:#ea580c,stroke-width:3px,stroke-dasharray:6 4
```

- **In:** the local database and the shared data.
- **Out:** both holding the same data.
- **Pull or push:** the normal case, when only one side has changed.
- **Both changed:** two people can work from the same starting point at the same time. Neither side is simply newer then, and copying one over the other would lose work. How to merge them is not decided.

The tables are described in [Data model](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/reference/data-model.md).

## 6. Deployment

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    internet(["Internet"]) --> portal
    subgraph host["Linux machine, to be chosen"]
        portal["<b>Portal</b><br/>container"] --> api["<b>API</b><br/>container"]
        api --> pg[("<b>Postgres</b><br/>container")]
        core["<b>Core</b><br/>on the machine"] --> pg
        core -- "starts one<br/>per demo" --> sandbox["<b>Intake</b><br/>scan and parse<br/>containers"]
    end
    core --> hf[("<b>Hugging Face</b><br/>online")]
    classDef outside fill:#f1f5f9,stroke:#64748b,color:#1f2937,stroke-width:2px
    classDef portal fill:#2563eb,stroke:#1e3a8a,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef core fill:#7c3aed,stroke:#4c1d95,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef data fill:#be185d,stroke:#fbcfe8,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef intake fill:#15803d,stroke:#14532d,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef open fill:#fff7ed,stroke:#ea580c,color:#1f2937,stroke-width:3px,stroke-dasharray:6 4
    class internet outside
    class portal,api portal
    class core core
    class pg,hf data
    class sandbox intake
    class host open
    linkStyle 0,1 stroke:#2563eb,stroke-width:3px
    linkStyle 2,3,5 stroke:#be185d,stroke-width:3px
    linkStyle 4 stroke:#15803d,stroke-width:3px
```

- **Docker Compose** starts the portal, the API and Postgres together with one command.
- **The core** starts the intake containers itself, with Podman and without administrator rights. This needs Linux.
- **What the machine needs:** parsing a 534 MB demo took about 3 GB of memory, on top of the services. Demos can reach 3 GB, and those have not been measured yet. The memory per demo decides how many can run at once.
- **Choosing the machine:** today everything runs on a developer's computer. A benchmark of the full pipeline will tell us what size of machine the beta needs.

## 7. What can go wrong

| Problem | What happens |
|---|---|
| A demo crashes the parser or never finishes | Its container is stopped, the demo is rejected, the others continue |
| Too many demos arrive | The queue grows, the number of workers does not |
| Postgres is down | Demos stay in quarantine and are processed later |
| Hugging Face is down | The service continues on Postgres, the sync is tried again later |
| Two demos update the same player | The data balancer holds the second update |
| Fake but valid demos distort a profile | Each piece of data is linked to its demo and sender, so it can be removed |

## Open points

| Question | Where |
|---|---|
| Which machine hosts the beta? | Deployment |
| What is the largest demo we accept? | Intake |
| How is a tester identified on the import page, and how many demos can they send per day? | Portal |
| Do testers get a short summary of their games, or nothing? The full results are for the team. | Portal |
| How does the scheduler report its progress to the dashboard? | Portal |
| Is the temporary table in Postgres or in a separate SQLite file? | Data balancer |
| How do we merge when both databases changed since the last sync? | Synchronisation |

## Related decisions

This page can be read without them. They explain why we chose each option.

- [Analyse on the server, from behaviour](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/explanation/decisions/0003-server-side-behavioural-analysis.md)
- [Rust for the service, Python for research](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/explanation/decisions/0004-rust-service-python-research.md)
- [Three levels of investigation](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/explanation/decisions/0005-tiered-detection-risk-factor.md)
- [One web portal](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/explanation/decisions/0009-web-portal-instead-of-cli.md)
- [Parse each demo once](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/explanation/decisions/0011-tick-tables-parsed-once.md)
- [Several demos at the same time](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/explanation/decisions/0012-pipeline-concurrency.md) (proposed)
- [Keep player data consistent](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/explanation/decisions/0013-data-consistency-during-scoring.md) (proposed)
