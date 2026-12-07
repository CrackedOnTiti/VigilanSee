---
title: CI workflows
status: current
last_reviewed: 2026-12-08
---

# CI workflows

Source of truth: `.github/workflows/`. This page describes what they do, not how they are written.

Both workflows run on:
- pushes to `dev`
- pull requests into `dev` or `main`

A new push to the same branch cancels the previous run (`concurrency` group per ref).

## `ci.yml`: job `check`

| Step   | Command                                                              | Fails when                                   |
|--------|----------------------------------------------------------------------|----------------------------------------------|
| Format | `cargo fmt --all -- --check`                                         | code is not rustfmt-clean                    |
| Clippy | `cargo clippy --workspace --all-targets --all-features --locked -- -D warnings` | any lint warning                             |
| Build  | `cargo build --workspace --all-targets --locked`                     | compile error, or `Cargo.lock` out of sync   |
| Test   | `cargo test --workspace --all-features --locked`                     | any test fails                               |

Notes:
- Runs on `ubuntu-latest` with the stable toolchain and a cargo cache (`Swatinem/rust-cache`).
- Steps run in order and stop at the first failure, so later steps may not have run yet.
- `--workspace` covers every crate. Without it, only the root `vigilansee` package is checked, because the root is both the workspace and a package.
- Tests that need a database, external credentials or containers are marked `#[ignore]` and skipped here. The container ones run in the `containers` job below.

## `ci.yml`: job `containers`

Runs the tests that start real containers: the demo sandbox and the ClamAV scan of issue #88 ([demo intake](demo-intake.md)).

| Step | Command | Fails when |
|------|---------|------------|
| Podman version | `podman version` | Podman is missing from the runner image |
| Container tests | `cargo test -p vigilansee-sandbox --locked -- --ignored` | any container test fails |

Notes:
- `ubuntu-latest` ships Podman (4.9.3 on the 24.04 image). The tests were written against Podman 5.6.1, so a difference between versions shows up here first.
- The tests pull their pinned images (busybox, ClamAV, about 250 MB) on first use. The ClamAV tests run one at a time and take about a minute each.
- Timeout: 30 minutes.
- **Not a required check** yet. Make it required in the ruleset once it has proven stable.
- Running it locally: [Run the demo intake tests](../how-to/run-the-demo-intake-tests.md).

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

## Dependabot

Config: `.github/dependabot.yml` (not in `workflows/`). Weekly update PRs for `cargo`, `github-actions` and `docker`, targeting `dev`, with at most 5 open Cargo PRs. Dependabot only reads this file from the repository's default branch.

## Required checks

`check` and `build (vigilansee)`. See [repo rules](repo-rules.md).

`build (portal)` runs but is not required yet: it becomes required once it is added to the ruleset (step 3 of [adding a service](#adding-a-service)).

## Not covered (yet)
- Python linting and tests (no Python code yet)
- Postgres-backed tests
- Dependency/licence auditing (`cargo-deny`)
- Release builds and deployment
