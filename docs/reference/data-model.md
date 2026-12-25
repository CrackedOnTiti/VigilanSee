---
title: Data model
status: draft
last_reviewed: 2026-12-23
---

# Data model

What VigilanSee stores, how it is linked, and where it lives. This is the target for the beta. The system around it is described in [Target architecture](https://github.com/CrackedOnTiti/VigilanSee/blob/dev/docs/explanation/architecture-target.md).

The colors are the same as on the architecture page: each piece of data takes the color of the block it comes from.

| Color | Block |
|---|---|
| Blue | Portal |
| Green | Intake |
| Purple | Core |
| Pink | Data |

## 1. From a demo to a score

A demo is large, and we only need a small part of it. Each step keeps less.

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    demo(["<b>Demo file</b><br/>up to 3 GB"]) --> match[("<b>Match data</b><br/>19 to 37 MB per map<br/>(14 maps measured)")]
    match --> profile[("<b>Player profiles</b><br/>a few rows<br/>per player")]
    match --> score["<b>Score</b><br/>one number per player<br/>and per demo"]
    profile --> score
    classDef outside fill:#f1f5f9,stroke:#64748b,color:#1f2937,stroke-width:2px
    classDef intake fill:#15803d,stroke:#14532d,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef data fill:#be185d,stroke:#fbcfe8,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef core fill:#7c3aed,stroke:#4c1d95,color:#ffffff,stroke-width:2px,rx:8,ry:8
    class demo outside
    class match intake
    class profile data
    class score core
    linkStyle 0 stroke:#15803d,stroke-width:3px
    linkStyle 1 stroke:#be185d,stroke-width:3px
    linkStyle 2,3 stroke:#7c3aed,stroke-width:3px
```

- **Match data:** what each player did at every moment of the match: position, aim, keys pressed, weapon. On the 14 maps we measured, one map gives 1.4 to 2.5 million rows.
- **Player profiles:** a summary of how the player usually plays, built from all their demos.
- **Score:** from 0 to 1, how sure we are that it is the player we know.

Each demo is parsed once. After that, we work from the match data and never need to open the demo again.

## 2. Demos and scores

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    sender["<b>SENDER</b><br/>who sent it"] -- "sends many" --> demo["<b>DEMO</b><br/>one per file"]
    demo -- "10 players" --> dp["<b>DEMO_PLAYER</b><br/>one player in one demo,<br/>with their score"]
    dp -- "is about" --> player["<b>PLAYER</b><br/>hashed identity"]
    demo -. "if refused" .-> rej["<b>REJECTION</b><br/>the reason"]
    classDef portal fill:#2563eb,stroke:#1e3a8a,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef intake fill:#15803d,stroke:#14532d,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef core fill:#7c3aed,stroke:#4c1d95,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef data fill:#be185d,stroke:#fbcfe8,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef refused fill:#fef2f2,stroke:#dc2626,color:#991b1b,stroke-width:2px,rx:8,ry:8
    class sender portal
    class demo intake
    class dp core
    class player data
    class rej refused
    linkStyle 0 stroke:#15803d,stroke-width:3px
    linkStyle 1 stroke:#7c3aed,stroke-width:3px
    linkStyle 2 stroke:#be185d,stroke-width:3px
    linkStyle 3 stroke:#dc2626,stroke-width:3px
```

| Table | What it holds | Main columns |
|---|---|---|
| SENDER | Who sent demos: a beta tester, or the team | id, daily limit |
| DEMO | One row per demo file | file hash, sender, date received, map, size, status |
| DEMO_PLAYER | One player in one demo | demo, player, score, date scored |
| REJECTION | Why a file was refused | file hash, reason, date |

- **The file hash is the demo's identity.** It is calculated from the content, so the same demo sent twice is recognised.
- **Every score is kept,** not only the latest. The dashboard can then show how a player changes over time.
- **The original file name is not stored,** because it can contain a player's name or Steam ID.

## 3. Players and profiles

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    player["<b>PLAYER</b><br/>hashed identity"] -- "has one" --> g["<b>PLAYER_PROFILE</b><br/>how they usually play,<br/>all maps together"]
    player -- "has several" --> ms["<b>MAP_SIDE_PROFILE</b><br/>one map, one side"]
    held[("<b>HELD_UPDATE</b><br/>new data, waiting")] -. "until the<br/>player is free" .-> player
    classDef data fill:#be185d,stroke:#fbcfe8,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef open fill:#fff7ed,stroke:#ea580c,color:#1f2937,stroke-width:3px,stroke-dasharray:6 4
    class player,g,ms data
    class held open
    linkStyle 0,1 stroke:#be185d,stroke-width:3px
    linkStyle 2 stroke:#ea580c,stroke-width:3px,stroke-dasharray:6 4
```

| Table | What it holds | Main columns |
|---|---|---|
| PLAYER | One row per player | hashed identity |
| PLAYER_PROFILE | Their usual way of playing, all maps together | player, habits, number of maps |
| MAP_SIDE_PROFILE | The same, for one map and one side | player, map, side, habits, number of maps |
| HELD_UPDATE | New data waiting because the player is being used | player, demo, data, date |

- **Why two levels of profile:** a player does not play the same way on every map, or when attacking and defending. The detailed profiles capture that. When there are few games on a map, they lean on the general profile.
- **Size:** each player has one general profile, plus at most two per map played.
- **RiskFactor:** it is not stored in the beta. It will be added to PLAYER when cheat detection starts.

## 4. Where the data lives

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"17px","lineColor":"#64748b","textColor":"#1f2937","primaryTextColor":"#1f2937","edgeLabelBackground":"#ffffff"},"flowchart":{"nodeSpacing":35,"rankSpacing":50}}}%%
flowchart LR
    demo(["<b>Demo files</b>"]) --> q["<b>Quarantine folder</b><br/>on our machine"]
    match(["<b>Match data</b>"]) -.-> files[("<b>Parquet files</b><br/>on our machine")]
    tables(["<b>Demos, players,<br/>profiles, scores</b>"]) --> pg[("<b>Postgres</b><br/>on our machine")]
    files --> hf[("<b>Hugging Face</b><br/>shared with the team")]
    pg --> hf
    classDef intakeLight fill:#dcfce7,stroke:#15803d,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef dataLight fill:#fce7f3,stroke:#be185d,color:#1f2937,stroke-width:2px,rx:8,ry:8
    classDef intake fill:#15803d,stroke:#14532d,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef data fill:#be185d,stroke:#fbcfe8,color:#ffffff,stroke-width:2px,rx:8,ry:8
    classDef open fill:#fff7ed,stroke:#ea580c,color:#1f2937,stroke-width:3px,stroke-dasharray:6 4
    class demo,match intakeLight
    class tables dataLight
    class q intake
    class pg,hf data
    class files open
    linkStyle 0 stroke:#15803d,stroke-width:3px
    linkStyle 1 stroke:#ea580c,stroke-width:3px,stroke-dasharray:6 4
    linkStyle 2,3,4 stroke:#be185d,stroke-width:3px
```

- **Demo files** stay in quarantine and are never sent to Hugging Face.
- **Postgres** holds the tables of sections 2 and 3.
- **Match data** is too large and too rarely read to belong in the database. The proposal is to keep it in Parquet, a compact file format made for this kind of data.
- **Hugging Face** receives the match data and the tables, so the whole team works from the same data.

## 5. Privacy

- **No Steam ID and no player name is stored.** Each identity is replaced by a keyed hash: always the same for the same player, and impossible to link back without the key.
- **The key is never stored with the data.**
- **Everything can be traced and removed.** Each row leads back to its demo and its sender, so all the data from one demo or one tester can be deleted.
- **How long demos are kept:** demos from professional matches are kept for research. Demos from testers will be kept for about a month. Nothing is deleted automatically during the current test phase.

## Open points

| Question | Where |
|---|---|
| Is match data kept in Parquet files, outside the database? | Where the data lives |
| Is HELD_UPDATE a Postgres table or a separate SQLite file? | Players and profiles |
| When a demo is deleted, how do we correct the profiles it was used for? | Privacy |
| How long exactly do we keep testers' demos? | Privacy |
