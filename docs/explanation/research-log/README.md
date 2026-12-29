---
title: Research log
status: current
last_reviewed: 2026-12-29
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
| 2026-12-28 | [Demo parsing cost, a parser of our own, and untrusted demos](2026-12-28-demo-parsing.md) | CrackedOnTiti | in progress |
| 2026-12-28 | [Profile size and flag threshold for the beta](2026-12-28-profile-size-threshold.md) | CrackedOnTiti | done |
| 2026-12-26 | [Research V1 rerun after the button-timing fix](2026-12-26-v1-rerun.md) | CrackedOnTiti | done |
| 2026-12-24 | [Identity without settings and key bindings](2026-12-24-identity-without-settings.md) | CrackedOnTiti | done |
| 2026-12-24 | [Learned weights after the prior correction](2026-12-24-learned-weights-corrected.md) | CrackedOnTiti | done |
| 2026-12-24 | [Client frame rate as a hardware fingerprint on LAN demos](2026-12-24-hardware-fingerprint-lan.md) | CrackedOnTiti | done |
| 2026-12-23 | [Mouse sensitivity read from demos as an identity feature](2026-12-23-mouse-sensitivity.md) | CrackedOnTiti | done |
| 2026-12-22 | [Crosshair placement and fire mode by distance](2026-12-22-crosshair-placement.md) | keynepekar | done |
| 2026-12-17 | [Fold leak in the tick features standardisation, fixed and rerun](2026-12-17-tick-features-fold-leak.md) | CrackedOnTiti | done |
| 2026-12-17 | [Runs of matches now require full coverage](2026-12-17-run-coverage.md) | CrackedOnTiti | done |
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
