---
title: ML research suite
status: current
last_reviewed: 2026-12-04
---

# ML research suite

`ml/` and `experiments/` hold the Python research code: demo parsing, player fingerprints, evaluation and the experiments built on them. It sits outside the runtime: nothing in the Rust service depends on it. None of it is on `dev` yet; it lives on the branches below. How results are measured: [How we measure player identification](../explanation/evaluation-protocol.md).

## Branches

| Branch | PR | Adds | Base |
|---|---|---|---|
| `ml_levelONE_verification` | | `ml/common.py`, `extract.py`, `vectors/`, `evaluate.py`, `effects.py`, `metrics.py`, `ruff.toml` (Aymeric) | `main` |
| `exp/shrinkage-k` | #28 | `evaluate.py` flags `--context-k`, `--strict`, `--map-centred`; `experiments/shrinkage_k/`, `experiments/zhang_protocol/` | `ml_levelONE_verification` |
| `feature/benchmark` | #90 | `ml/benchmark.py`, `ml/zhang.py`, `metrics.cluster_bootstrap`, `experiments/benchmark/`, these docs | `exp/shrinkage-k` |
| `feature/tick-parser` | #91 | `ml/ticks/` (tick-level tables and features) | `ml_levelONE_verification` |
| `exp/tick-features` | #93 | `experiments/tick_features/` | `feature/tick-parser` |

The two stacks (`#28` then `#90`, and `#91` then `#93`) share `ml_levelONE_verification` and don't contain each other's work yet.

## Running the code
- **Python and uv:** every script declares its Python range (3.12 to 3.13) and dependencies in inline script metadata, so `uv run <script>` from the repo root is enough. There is no shared environment.
- **Pins:** pandas 3.1.1 and numpy 2.5.5 in the evaluation scripts. demoparser2 0.42.2 (with pyarrow 26.0.1) in `ml/ticks/` and in `ml/extract.py` on the `feature/tick-parser` stack. On this branch, `ml/extract.py` still leaves demoparser2, pandas and numpy unpinned.
- **Imports:** modules import each other by bare name (`import metrics`, `from vectors import VECTORS`), so run them as scripts from the repo root rather than as a package.
- **Lint:** `uvx ruff check --config ml/ruff.toml ml` (line length 110, Python 3.12 target).
- **Tests:** only `ml/ticks/` has a test suite (pytest, on `feature/tick-parser`); its README gives the command.

## Scripts

| Path | What it does |
|---|---|
| `ml/common.py` | `Demo`: one demo parsed lazily with demoparser2 and shared by every vector (events, per-tick state, roster) |
| `ml/vectors/habits.py` | out-of-combat habits: keys, weapon handling, movement. Behaviour only |
| `ml/vectors/buy.py` | buy order and timing in freeze time. Partly driven by the account's binds: report it apart from behaviour |
| `ml/vectors/aim.py` | aim in the second before the first shot of each engagement. Not in the default feature set |
| `ml/vectors/strafe.py` | counter-strafe timing before shooting. Not in the default feature set |
| `ml/extract.py` | runs every vector on every demo and writes one fingerprint CSV per demo |
| `ml/evaluate.py` | verification and identification on the fingerprints, row by row (leave-one-match-out, chronological, cross-event, cross-team) |
| `ml/effects.py` | how much a feature measures the map or the team rather than the player |
| `ml/metrics.py` | AUC, detect@5%, EER, top-1 / top-3, player bootstrap, `cluster_bootstrap`, `Ranked` |
| `ml/zhang.py` | Zhang's protocol (arXiv 2608.24893): identity-disjoint folds, Test A and Test B |
| `ml/benchmark.py` | every evaluation for every profile configuration in one table ([how-to](../how-to/run-the-ml-benchmark.md)) |
| `ml/ticks/` | tick-level Parquet tables and behavioural features, on `feature/tick-parser`; see its `README.md`, `SCHEMA.md` and `TIMINGS.md` |
| `experiments/<name>/` | one folder per experiment: a `run.py`, its CSVs and a `SUMMARY.md` written from them |

`ml/evaluate.py` and `ml/benchmark.py` describe their options in their docstrings (`uv run ml/evaluate.py --help`).

## Data layout
Everything under `data/` is personal data (SteamIDs and behaviour) and is never committed (`data/` in `.gitignore`).

| Path | Content | Written by |
|---|---|---|
| `data/demos/<match_folder>/<map>.dem` | HLTV demos, one folder per match; a map split in two files ends in `-p1` / `-p2` | by hand |
| `data/fingerprints/<match>__<demo>.csv` | one row per player: SteamID64, name, team, match, map, demo, date played, then one column per feature (`habits.*`, `buy.*`, ...) | `ml/extract.py` |
| `data/ticks/<match_folder>/<map_game>/{ticks,events,demo}.parquet` | tick-level tables (`-pN` suffix for split maps) | `ml/ticks/extract_ticks.py` |

Experiments write their per-pair data under `data/<experiment>/` and commit only aggregates in `experiments/<name>/`.

## Known issues
- **`ml/extract.py` can't run as is (issue #97):** it imports `VECTORS` from `ml/vectors/__init__.py`, which doesn't exist on any branch. #97 commits it, fixes the roster and regenerates the fingerprints. Until then, rebuild the registry by hand (as `experiments/tick_features/fingerprints.py` does, on `exp/tick-features`) or get the fingerprints from the team.
- **Stale fingerprints:** the fingerprints of new-patch maps in `data/fingerprints/` were computed with an older, unpinned demoparser2, and differ from what the same code gives with the pinned version (PR #91, [research log](../explanation/research-log/2026-12-04-tick-extractor-verified.md)). Regenerate them with demoparser2 0.42.2 once the roster is fixed.
- **Roster bug (issue #97):** `Demo.roster()` in `ml/common.py` takes each player's team at the last tick of the demo. It keeps coaches who sit on a team slot and drops players who disconnected before the end, so their maps are missing from the fingerprints. Measured on 14 maps: 2 coaches kept on the IEM Beijing maps, 7 player-maps lost on BLAST ([tick features write-up](https://github.com/CrackedOnTiti/VigilanSee/blob/exp/tick-features/experiments/tick_features/SUMMARY.md)). The fix is to drop players who are never alive and keep early leavers.
- **Same-day ordering:** `played_on` has day resolution, so maps of the same day are ordered by folder name in the chronological rows.
