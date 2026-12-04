---
title: Release dev to main
status: current
last_reviewed: 2026-12-04
---

# Release dev to main

`main` only receives promotions from `dev`. The `release.yml` workflow prepares each one as a pull request, without the AI context files (`CLAUDE.md`, `.claude/`), which stay on `dev` ([ADR 0001](../explanation/decisions/0001-shared-team-memory.md)). What the workflow does step by step: [CI workflows](../reference/ci-workflows.md#releaseyml-job-release-pr).

## The first promotion (once)
`release.yml` is on `dev` but not on `main`. A manually started workflow can only run from the default branch, which is `main`, so the button doesn't exist yet. The first promotion is a plain pull request:

1. Check that `CLAUDE.md` and `.claude/` are not on `dev`: nothing strips them in this first promotion.
   ```bash
   git fetch origin && git ls-tree --name-only origin/dev CLAUDE.md .claude
   ```
   The command must print nothing.
2. Open a pull request from `dev` into `main`. `ci.yml` and `docker.yml` run on it.
3. Check the files that exist on `main` but not on `dev`. The merge keeps them, unless the pull request deletes them. Check each one before merging:
   - `.github/workflows/rust.yml`: an older build check that runs on pushes to `main` and on pull requests into it
   - `documents/deployment.md`, `documents/technology_environment.md`, `documents/testing_policy.md`
   - `documents/Pdf/VigilanSee Pitch.pdf`

   To list them again: `git diff --name-only --diff-filter=A origin/dev...origin/main`.
4. Get one approval, then merge with **Create a merge commit**. A squash or rebase gives `main` commits that `dev` doesn't have, and the next promotion then conflicts.

The merge also triggers `deployMD.yml` (the mdBook on GitHub Pages is rebuilt from `main`) and `mirror.yml`. From then on, `release.yml` is on `main` and every later promotion uses it.

## Every later promotion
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
