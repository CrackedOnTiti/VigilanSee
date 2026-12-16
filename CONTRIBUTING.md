# Contributing to VigilanSee

VigilanSee is an Epitech EIP project run by a four-person team. Outside contributions are welcome, under the rules on this page. The team's own workflow is in [docs/explanation/contributing-workflow.md](docs/explanation/contributing-workflow.md).

## 1. Claiming an issue

You don't start work silently. Comment on the issue first to say you want to work on it, and mention both maintainers in that comment, `@CrackedOnTiti` and `@M3RICK`, so the comment reaches them. A comment without the mentions can go unseen. How many people are already on the issue decides what happens next.

| People on the issue | What you do |
|---|---|
| None | Comment that you are taking it, then start. You don't need to wait for an answer. |
| One | Comment asking that person if they are okay with you joining. Start only once someone answers yes. |
| Two | Don't take it. Pick another issue. |

"On the issue" means assigned, or having claimed it in a comment. A maintainer assigns you once you have claimed it.

Large changes (a new crate, a new dependency, a change to the data model) need a maintainer's go-ahead on the issue before you write code.

## 2. Declaring AI use

If you use an AI to write code, tests or text, say so, and name the exact model, not only the tool.

- In your claim comment: `AI: <model>`, for example `AI: Claude Opus 5.5` or `AI: none`.
- In every PR description, the same line.
- If the model changes during the work, update the PR description.

You are responsible for everything you submit, whoever or whatever wrote it. You must be able to explain any line of it in review.

## 3. Opening issues

Anyone can open an issue. Only team members can set labels, assignees, milestones and project fields; a maintainer triages new issues and sets those for you.

Give each issue:
- the problem, not only the fix you have in mind
- steps to reproduce, for bugs
- the parent issue, if it is a sub-task

## 4. Branching

You don't have write access, so work from a fork. Always branch off the most recent `dev`.

```bash
git clone https://github.com/<you>/VigilanSee.git
cd VigilanSee
git remote add upstream https://github.com/CrackedOnTiti/VigilanSee.git
git fetch upstream
git checkout -b fix/short-description upstream/dev
```

Before opening the PR, and again if `dev` moves while it is open, bring your branch up to date:

```bash
git fetch upstream
git rebase upstream/dev
```

Never branch off `main`. If the work you need only exists on an unmerged feature branch, ask on the issue which branch to use before you start, and say so in the PR description.

Branch prefixes: `feat/`, `fix/`, `docs/`, `chore/`, `ci/`.

## 5. Pull requests

1. One issue per PR. Keep it small.
2. Run what CI runs before pushing:
   ```bash
   cargo fmt --all -- --check
   cargo clippy --workspace --all-targets --all-features --locked -- -D warnings
   cargo build --workspace --all-targets --locked
   cargo test --workspace --all-features --locked
   ```
3. Open the PR into `dev`. Link the issue (`Refs #NN` or `Closes #NN`) and add your `AI:` line.
4. Say what you tested and on what setup.
5. CI runs on fork PRs once a maintainer approves the workflow run, so your first PR waits for that.
6. `dev` and `main` are protected. A PR needs green checks (`check`, `build (vigilansee)`, `build (portal)`) and one approval from someone other than the author. Nobody can bypass this.

## 6. Commit messages

Conventional commit style: a type, an optional scope, then a short summary in lower case. Reference the issue when there is one.

```
type(scope): short summary (#issue)
```

| Type    | Use for                                          |
|---------|--------------------------------------------------|
| `feat`  | new code or features                             |
| `fix`   | bug fixes and corrections                        |
| `docs`  | documentation only                               |
| `chore` | cleanup, dependencies, config, ignored files     |
| `ci`    | workflows and CI configuration                   |

Examples from the history:
- `feat(core): scheduler with a fixed parse pool and concurrent scoring (first slice of #105)`
- `fix(ci): check, build and test the whole workspace`
- `docs(research-log): add extraction time and peak memory to the extractor entry`

No AI trailers in commits: no `Co-Authored-By`, `Claude-Session` or similar.

## 7. Strict rules

Breaking these gets a PR closed.

**Repository**
1. Never commit `data/`, `tmp/`, `.env`, `.claude/`, demo files or datasets. Stage files by name, not with `git add .`.
2. Never commit real SteamIDs or other player identifiers, even in tests. Use made-up values.
3. Never commit secrets. Configuration goes through environment variables, see [docs/reference/environment-variables.md](docs/reference/environment-variables.md).
4. Don't add workflows, bots or automation unless the issue asks for them.

**Documentation**
5. Never create or edit an Architecture Decision Record (ADR) in `docs/explanation/decisions/` unless a maintainer asks for that specific ADR. ADRs record the team's own reasoning; they are graded.
6. Never invent numbers. Every number in a document comes from a file in the repo, linked.
7. At most one docs change per code change, in the same PR. No generated diagrams, charts or summaries nobody asked for.
8. Target architecture and current architecture are separate documents. Don't describe planned parts as built.
9. Style: plain, short sentences. English in the repo. No emojis, no em dashes.

**Credit**
10. Your work is credited to you in the PR, the commit history and the Contributors section of the README, once your first PR is merged. Never present someone else's work as yours, or yours as a team member's.

When unsure, ask on the issue. Don't guess.

## 8. License and ownership

VigilanSee is licensed under the [GNU Affero General Public License v3.0](LICENSE). Its owners are Thierry Bungaroo (`@CrackedOnTiti`) and Aymeric (`@M3RICK`).

Before your first PR is merged, you agree to the contributor agreement, which gives the owners the rights to your contribution, including the right to release it under other licenses. Credit stays yours. A PR without that agreement is not merged.
