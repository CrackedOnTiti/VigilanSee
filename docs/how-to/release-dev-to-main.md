---
title: Release dev to main
status: current
last_reviewed: 2026-12-10
---

# Release dev to main

`main` only receives promotions from `dev`. The `release.yml` workflow prepares each one as a pull request, without the AI context files (`CLAUDE.md`, `.claude/`), which stay on `dev` ([ADR 0001](../explanation/decisions/0001-shared-team-memory.md)). What the workflow does step by step: [CI workflows](../reference/ci-workflows.md#releaseyml-job-release-pr).

## Steps
1. On GitHub, open **Actions**, then **Release dev to main**, then **Run workflow**. Enter the version, for example `v0.1.0`. The workflow accepts `vMAJOR.MINOR.PATCH` with an optional suffix such as `v0.1.0-beta.1`, and stops on anything else.
2. The workflow creates `release/<version>` from `main`, merges `dev` into it, removes `CLAUDE.md` and `.claude/`, pushes the branch and opens the pull request **Release \<version\>** into `main`.
3. Check the pull request: the CI checks pass, and `CLAUDE.md` and `.claude/` are not in the diff.
4. Get one approval from someone other than the owner of `RELEASE_TOKEN`: the pull request is opened under their account, and you can't approve your own pull request. Merge with **Create a merge commit**.

The workflow creates no tag and no GitHub release. To mark the version, tag the merge commit on `main`:
```bash
git fetch origin && git tag <version> origin/main && git push origin <version>
```

## If something fails
- **"Bad version":** the version doesn't match `vMAJOR.MINOR.PATCH`. Rerun with a valid one.
- **"Real conflicts, resolve manually":** `main` has a change that `dev` doesn't. The job stops before pushing anything. Bring that change to `dev` with a normal pull request (for example a cherry-pick of the `main` commit), then rerun. **Never merge `main` into `dev`:** it would delete `CLAUDE.md` and `.claude/` from `dev`.
- **The push fails because `release/<version>` already exists:** an earlier run for that version pushed the branch. Delete the branch if its pull request was closed, or choose the next version.
- **Authentication errors at checkout, push or `gh pr create`:** `RELEASE_TOKEN` has expired or lost access. Its owner renews it and updates the repository secret. A personal token is used rather than the workflow's own token, because a pull request opened with the workflow's token doesn't trigger the CI checks.
