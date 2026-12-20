---
title: Environment variables
status: draft
last_reviewed: 2026-12-19
---

# Environment variables

> Draft. Built from what the code reads. R2 variable names checked against `aws-creds` 0.39.1 in `Cargo.lock` on 2026-12-04.

Never commit real values. `.env` files must stay in `.gitignore`. The parser loads a local `.env` through `dotenvy` if one exists. The `vigilansee-core` binary does not: export its variables ([run the scheduler](../how-to/run-the-scheduler.md)).

| Variable                  | Used by              | Purpose                                   | Required for        |
|---------------------------|----------------------|-------------------------------------------|---------------------|
| `DATABASE_URL`            | root binary, `vigilansee-db` | Postgres connection string        | running the app     |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | `vigilansee-parser` | R2 access key and secret, read by `Credentials::default()` (environment first, then an AWS profile file). Template in `.env.example`. | anything that lists or downloads demos |
| `VIGILANSEE_STAGES`       | `vigilansee-core` binary | Stages to run with. Only `dry-run` exists: stand-in stages that read, move and store nothing. | running the scheduler |
| `VIGILANSEE_INCOMING`     | `vigilansee-core` binary | Directory where demos are dropped. | running the scheduler |
| `VIGILANSEE_SCAN_INTERVAL_SECS` | `vigilansee-core` binary | Seconds between two listings of the incoming directory. | running the scheduler |
| `VIGILANSEE_MEMORY_PER_JOB_MIB` | `vigilansee-core` binary | Memory one parse needs, in MiB. Divides the free memory to size the pool. Must not be 0. | running the scheduler |
| `VIGILANSEE_CPUS_PER_JOB` | `vigilansee-core` binary | Cores one parse needs. Divides the cores to size the pool. Must not be 0. | running the scheduler |
| `VIGILANSEE_PARSE_TIMEOUT_SECS` | `vigilansee-core` binary | Seconds the scheduler waits for one parse before rejecting the demo as timed out. Must be above `VIGILANSEE_SANDBOX_TIMEOUT_SECS`. | running the scheduler |
| `VIGILANSEE_SANDBOX_TIMEOUT_SECS` | `vigilansee-core` binary | The sandbox time limit for one parse, as set in the sandbox. Only used to check `VIGILANSEE_PARSE_TIMEOUT_SECS`. | running the scheduler |

## In CI
The test workflows (`ci.yml`, `docker.yml`) set only `CARGO_TERM_COLOR=always` and get no secrets, so any test that needs the database or the bucket cannot rely on them. Options when that changes: a Postgres `services:` block for the database, and GitHub Actions secrets for R2 (or mark the test `#[ignore]`).

Repository secrets used by other workflows:

| Secret | Used by | Purpose |
|--------|---------|---------|
| `RELEASE_TOKEN` | `release.yml` | personal access token that pushes `release/<version>` and opens the promotion PR (see [CI workflows](ci-workflows.md#releaseyml-job-release-pr)) |
| `SSH_KEY` | `mirror.yml` | private SSH key that pushes the repository to the Epitech school mirror |

## Adding a variable
1. Add it to this table in the same PR.
2. Add a placeholder to `.env.example` if the repo has one.
3. If CI needs it, add it as a GitHub secret and reference it in the workflow.
