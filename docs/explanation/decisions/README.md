---
title: Architecture decision records
status: current
last_reviewed: 2026-12-04
---

# Architecture decision records

One short file per decision that would be expensive to rediscover. Numbered, never deleted: if a decision changes, add a new ADR and mark the old one as superseded.

| ADR  | Title                                | Status   |
|------|--------------------------------------|----------|
| [0001](0001-shared-team-memory.md) | Shared team memory via `CLAUDE.md` | accepted (amended) |
| [0002](0002-ci-and-branch-protection.md) | CI checks and branch protection | accepted (amended) |
| [0003](0003-demo-ingestion.md) | Demo ingestion for the beta phase | proposed |
| [0004](0004-two-level-fingerprints.md) | Two-level fingerprints now, population level later | accepted (amendment proposed) |
| [0005](0005-server-side-service-workspace.md) | Server-side service with an api / db / parser workspace (reversal) | accepted |
| [0006](0006-benchmark-before-ml-review.md) | A full benchmark run before every ML review | proposed |
| [0007](0007-tick-tables-with-demoparser2.md) | Tick-level tables extracted once with demoparser2 (pinned) | proposed |

## Template

```markdown
---
title: <short decision>
status: proposed | accepted | superseded by NNNN
date: YYYY-MM-DD
---

# NNNN. <title>

## Context
What problem or constraint forced a decision?

## Decision
What we chose, in one or two sentences.

## Alternatives considered
What else was on the table and why it lost.

## Consequences
What gets easier, what gets harder, what we postponed.
```
