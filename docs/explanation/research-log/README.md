---
title: Research log
status: current
last_reviewed: 2027-01-03
---

# Research log

One dated entry per research finding, newest first. An entry is a short record of what we asked, how we measured it, what came out and what it changed. The full write-up stays next to the code (an experiment `SUMMARY.md`); the entry links to it.

Rules:
- Every number comes from a file in the repo (a `SUMMARY.md`, a results CSV) or a PR description, and the entry links to it.
- Experiments often live on branches not merged into `dev`: link them with full GitHub URLs to the branch file.
- Entries are not rewritten when a later finding overturns them. Set `status: superseded`, say by which entry, and add the new entry.

## Index

| Date | Title | Author | Status |
|---|---|---|---|
| 2026-12-29 | [Static sight lines on Dust II](2026-12-29-static-sight-lines.md) | keynepekar | in progress |
| 2026-12-04 | [Tick features vs habits,buy on 14 maps](2026-12-04-tick-features-vs-habits-buy.md) | CrackedOnTiti | done |
| 2026-12-04 | [Motor habits vs opening routes across team transfers, first look](2026-12-04-transfers-first-look.md) | CrackedOnTiti | superseded |
| 2026-12-04 | [Tick extractor verified on 14 real HLTV maps](2026-12-04-tick-extractor-verified.md) | CrackedOnTiti | done |
| 2026-11-06 | [Our method under Zhang's protocol](2026-11-06-zhang-protocol.md) | CrackedOnTiti | done |
| 2026-11-05 | [Per-map shrinkage of player profiles, and map-centring](2026-11-05-per-map-shrinkage.md) | CrackedOnTiti | done |

## Template

File name: `YYYY-MM-DD-short-title.md`. Keep each section to a few lines.

```markdown
---
title: <finding, as a short phrase>
date: YYYY-MM-DD
author: <GitHub handle>
status: done | in progress | superseded
last_reviewed: YYYY-MM-DD
---

# <title>

## Question
What we wanted to know.

## Method
Data and protocol, in one or two sentences.

## Result
The key numbers, with their 95% confidence intervals where they exist.

## What it changed
The decision or next step it led to.

## Caveats
Sample size and limits.

## Links
- Branch: `<branch>`, PR #<n>
- Full write-up: <https://github.com/CrackedOnTiti/VigilanSee/blob/<branch>/<path>>
```
