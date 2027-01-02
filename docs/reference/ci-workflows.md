---
title: CI workflows
status: current
last_reviewed: 2026-12-17
---

# CI workflows

Source of truth: `.github/workflows/`. This page describes what they do, not how they are written.

`ci.yml` and `docker.yml` run on:
- pushes to `dev`
- pull requests into `dev` or `main`

A new push to the same branch cancels the previous run (`concurrency` group per ref).

## `ci.yml`: job `check`

| Step   | Command                                                              | Fails when                                   |
|--------|----------------------------------------------------------------------|----------------------------------------------|
| Format | `cargo fmt --all -- --check`                                         | code is not rustfmt-clean                    |
| Clippy | `cargo clippy --workspace --all-targets --all-features --locked -- -D warnings` | any lint warning                  |
| Build  | `cargo build --workspace --all-targets --locked`                     | compile error, or `Cargo.lock` out of sync   |
| Test   | `cargo test --workspace --all-features --locked`                     | any test fails                               |

Notes:
- Runs on `ubuntu-latest` with a cargo cache (`Swatinem/rust-cache`). The job installs the stable toolchain, but cargo then uses the version pinned in [`rust-toolchain.toml`](../../rust-toolchain.toml), with rustfmt and clippy.
- Steps run in order and stop at the first failure, so later steps may not have run yet.
- Tests that need a database or external credentials are not set up in CI yet. The 3 `vigilansee-parser` tests are `#[ignore]`d because they need R2 credentials.

## `ci.yml`: job `portal`

Runs on Ubuntu with Node 22. From [portal/](../../portal/), run `npm ci --ignore-scripts` and the same [scripts](../../portal/package.json) as CI.

| Command | Fails when |
| --- | --- |
| `npm run lint` | [Biome](../../portal/biome.json) finds a warning or an error in the source or Webpack configuration. |
| `npm run format:check` | Biome would reformat those files or `package.json`. |
| `npm run typecheck` | [TypeScript](../../portal/tsconfig.json) finds a type error in the JavaScript with strict checking enabled. |

The portal stays in JavaScript. TypeScript emits no files. The Docker job below still builds the production bundle.

## `docker.yml`: job `build (<name>)`

Builds each image listed in the matrix **without pushing it**, with layer caching. It only proves the Dockerfile builds.

| Matrix entry | Context    | Dockerfile           |
|--------------|------------|----------------------|
| `vigilansee` | `.`        | `./Dockerfile`       |
| `portal`     | `./portal` | `./portal/Dockerfile` |

The job name is pinned to `build (<matrix.name>)` so the required check does not change when paths change. See [how to add a service](#adding-a-service) below.

### Adding a service
1. Add an entry to the matrix in `docker.yml` (`name`, `context`, `file`).
2. Push, and let the run finish once.
3. Add `build (<name>)` to the required checks in the ruleset (see [repo rules](repo-rules.md)).

## `release.yml`: job `release-pr`

Promotes `dev` to `main` as a pull request, without the AI context files. Started by hand (`workflow_dispatch`) with one input, `version`. How to use it: [Release dev to main](../how-to/release-dev-to-main.md).

| Step | What it does | Fails when |
|------|--------------|------------|
| Checkout | checks out `main` with full history, authenticated with `RELEASE_TOKEN` | the token is missing or expired |
| Validate version | checks `version` against `vMAJOR.MINOR.PATCH`, with an optional `-suffix` | the version has another shape |
| Merge dev minus AI files | on a new branch `release/<version>`: merges `origin/dev` without committing, removes `STRIP_PATHS` (`CLAUDE.md .claude`), commits `Release <version>` and pushes the branch | a conflict outside `STRIP_PATHS`, or `release/<version>` already exists |
| Open PR | opens **Release \<version\>** from `release/<version>` into `main` | the token can't open pull requests |

Notes:
- **Personal token:** `RELEASE_TOKEN` is a personal access token, so the pull request triggers `ci.yml` and `docker.yml`. One opened with the workflow's own `GITHUB_TOKEN` would not.
- **No tag or release:** the workflow doesn't tag the version or create a GitHub release.
- **Strip scope:** `STRIP_PATHS` only matches paths at the repository root.

## `mirror.yml`: job `mirror`

Mirrors the repository to the Epitech school repository (`EpitechPGE3-2025/G-EIP-600-TLS-6-1-eip-8`).

| Trigger | What it does |
|---------|--------------|
| push to `main` or `dev` | checks out the full history, loads the `SSH_KEY` secret as the SSH key, and pushes the branch that was pushed to the school repository under the same name |

Notes:
- **Only `main` and `dev`:** feature branches and tags are not mirrored.
- **Plain push, not forced:** if the school repository's branch has commits that ours doesn't, the push fails. Nobody should commit to the school repository directly.
- **Key:** if `SSH_KEY` stops being accepted, every push to `dev` shows a failed run. The key's public half must keep write access to the school repository.

## Dependabot

Config: `.github/dependabot.yml` (not in `workflows/`). Weekly update PRs for `cargo`, `github-actions` and `docker`, targeting `dev`, with at most 5 open Cargo PRs. Dependabot only reads this file from the repository's default branch.

## Required checks

`check`, `build (vigilansee)` and `build (portal)`. See [repo rules](repo-rules.md).

## Not covered (yet)
- Python linting and tests (no Python code yet)
- Postgres-backed tests
- Tests that need R2 credentials (the `vigilansee-parser` tests, ignored)
- Dependency/licence auditing (`cargo-deny`)
- Publishing: no image is pushed, and no workflow creates a tag or GitHub release
