---
title: Repository rules
status: current
last_reviewed: 2026-12-21
---

# Repository rules

Configured in GitHub under Settings → Rules → Rulesets. This page records the enforced state; if the ruleset differs, the ruleset wins and this page needs fixing.

## Branches

| Branch | Role                                   | Who pushes                               |
|--------|----------------------------------------|------------------------------------------|
| `main` | production-ready code                  | promotion PRs only: `release/<version>` branches opened by `release.yml` ([how-to](../how-to/release-dev-to-main.md)) |
| `dev`  | integration branch                     | PRs from feature branches                |
| other  | short-lived feature, fix and CI branches | their author                           |

## Current state (checked 2026-12-10)

Both rulesets, `protect-dev` and `protect-main`, are **Active**, with no bypass for anyone.

## Ruleset `protect-dev`

| Rule                                   | Setting                                   |
|----------------------------------------|-------------------------------------------|
| Target                                 | `dev`                                     |
| Restrict deletions                     | on                                        |
| Block force pushes                     | on                                        |
| Require a pull request before merging  | on, **1** approval                        |
| Require status checks to pass          | `check`, `build (vigilansee)`, `build (portal)`, `attribution`, `portal` |
| Require branches to be up to date      | off (avoids constant rebases)             |
| Dismiss stale approvals                | on                                        |
| Allowed merge methods                  | merge, squash, rebase                     |
| Bypass list                            | empty                                     |

## Ruleset `protect-main`

Same as `protect-dev`, targeting `main`, except that the only allowed merge method is **merge commit**.

## Required checks

| Check                 | Produced by                  |
|-----------------------|------------------------------|
| `check`               | [`ci.yml`](../../.github/workflows/ci.yml) |
| `build (vigilansee)`  | [`docker.yml`](../../.github/workflows/docker.yml), matrix entry |
| `build (portal)`      | [`docker.yml`](../../.github/workflows/docker.yml), matrix entry |
| `attribution`         | [`attribution.yml`](../../.github/workflows/attribution.yml) |
| `portal`              | [`ci.yml`](../../.github/workflows/ci.yml) |

Gotchas:
- A required check that never reports blocks every PR forever. If a job is renamed or a matrix entry removed, update the ruleset in the same change.
- A new matrix entry (for example `axum`) produces a new check, `build (axum)`. It only appears in the ruleset's picker after it has run once.
- You cannot approve your own PR, so every PR needs a second person.
- Dependabot PRs follow the same rules (green CI plus one approval).

See also: [CI workflows](ci-workflows.md), [contributing workflow](../explanation/contributing-workflow.md).
