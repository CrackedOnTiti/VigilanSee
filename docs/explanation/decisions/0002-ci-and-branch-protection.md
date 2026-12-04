---
title: CI checks and branch protection
status: accepted
date: 2026-10-13
---

# 0002. CI checks and branch protection

> Amended: 2026-12-04 (release workflow added; branch protection not enforced yet)

## Context
Several people push to `dev`, and nothing verified that the code built, was formatted, or that the Dockerfile still worked. Problems were found after merging.

## Decision
- A Rust workflow (`ci.yml`) runs format check, Clippy with warnings as errors, build and tests, all with `--locked`.
- A Docker workflow (`docker.yml`) builds each image without pushing it, using a matrix so new services can be added by one entry. The job name is pinned to `build (<name>)` so required checks stay stable when paths change.
- Dependabot opens weekly update PRs for Cargo, GitHub Actions and Docker, targeting `dev`.
- A release workflow (`release.yml`), started by hand with a version, promotes `dev` to `main` as a pull request and strips the AI context files on the way ([ADR 0001](0001-shared-team-memory.md); [how-to](../../how-to/release-dev-to-main.md)).
- Rulesets protect `dev` and `main`: PRs only, one approval, required checks, no force pushes or deletions. Not enforced yet, on purpose: `protect-dev` exists with enforcement disabled and `protect-main` isn't created, until the pull request fixing CI is merged ([repo rules](../../reference/repo-rules.md)).

## Alternatives considered
- **GitHub's one-click "Rust" starter workflow.** Only builds and tests, no format or lint, so we wrote our own.
- **Classic branch protection.** Rulesets are the newer replacement and can be exported and imported between branches.
- **`cargo-deny` and `cargo audit`.** Worthwhile given the security focus, postponed to keep the first pipeline small.

## Consequences
- Warnings fail the build, so contributors run `cargo fmt --all` and fix Clippy output before pushing.
- Renaming a job or removing a matrix entry requires updating the ruleset, or PRs block on a check that never reports.
- Postponed on purpose: Python checks (the ML code in `ml/` isn't on `dev` yet), Postgres-backed tests, dependency auditing, and publishing (no image is pushed, and no tag or GitHub release is created).
- Until the rulesets are enforced, PRs, approvals and green checks rely on discipline: nothing stops a direct push to `dev` or `main`.
