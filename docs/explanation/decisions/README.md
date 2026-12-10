---
title: Architecture decision records
status: current
last_reviewed: 2026-12-11
---

# Architecture decision records

One file per structuring decision: technology, how the system is split, the data model, privacy and identity, deployment. Each one starts from the problem, lists the options the team really weighed, and says what was chosen, why, and what it cost. Numbered, never deleted, never rewritten once accepted: when a decision changes, a new ADR explains how the problem changed and marks the old one as superseded.

| ADR | Decision | Status |
|-----|----------|--------|
| [0001](0001-shared-team-memory.md) | Shared team memory via `CLAUDE.md` | accepted |
| [0002](0002-ci-and-branch-protection.md) | CI checks and branch protection | accepted |
| [0003](0003-server-side-behavioural-analysis.md) | Detect cheating from recorded matches on our servers, not on the player's machine | accepted |
| [0004](0004-rust-service-python-research.md) | Rust for the service, Python for the ML research | accepted |
| [0005](0005-tiered-detection-risk-factor.md) | Three levels of investigation, driven by a risk factor | accepted |
| [0006](0006-shared-demo-storage-backblaze-b2.md) | One shared demo bucket on Backblaze B2 | superseded by 0007 |
| [0007](0007-move-demo-storage-to-cloudflare-r2.md) | Move the demo bucket to Cloudflare R2 | superseded by 0008 |
| 0008 | Local quarantine intake | to be written |
| [0009](0009-web-portal-instead-of-cli.md) | Drop the terminal client for one web portal | accepted |
| 0010 | Two-level fingerprints | to be written |
| [0011](0011-tick-tables-parsed-once.md) | Parse each demo once into tick-level tables, with demoparser | accepted |
| [0012](0012-pipeline-concurrency.md) | Parse and score in parallel with a fixed worker pool | proposed |
| [0013](0013-data-consistency-during-scoring.md) | Keep player data consistent while parsing and scoring run together | proposed (open) |

## Template

```markdown
# NNNN. <decision>

Date: YYYY-MM-DD · Status: proposed | accepted | superseded by NNNN · Deciders: <names>

## Context and problem
What forced a decision. Constraints. Why now.

## Summary
We had <problem>; we weighed <A> and <B>; we chose <X> because <reason>.

## Options considered
At least two real options the team weighed, each with its pros and cons.

## Decision and why
The option kept and the reason it beat the others.

## Consequences accepted
What gets easier, what gets harder, what we gave up or postponed.
```
