---
title: Tick features vs habits,buy on 14 maps
date: 2026-12-04
author: CrackedOnTiti
status: done
last_reviewed: 2026-12-04
---

# Tick features vs habits,buy on 14 maps

## Question
Do the new tick-level feature groups (jump, inspect, movement, pitch, opening routes) identify players better than our current `habits,buy` features, alone or combined with them?

## Method
140 player-maps (14 maps, 40 players). Same pairs for every feature set: a Zhang Test A style pairwise test, a cross-match variant and a transfer test (4 players, 13 query maps). One distance per group, no training beyond standardisation fitted on players outside the pair's folds; player-cluster bootstrap, and a paired bootstrap against the baseline.

## Result
- **No tick group beats `habits,buy` alone.** Baseline AUC 0.929 (0.892-0.962) on all pairs, 0.894 cross-match, 0.933 transfer.
- **Adding jump to `habits,buy` helps on every test**, paired interval above zero: AUC +0.051 (+0.026 to +0.081) all pairs, +0.072 (+0.028 to +0.129) cross-match, +0.043 (+0.009 to +0.087) transfer.
- **Best set, `habits,buy` + jump + movement + inspect:** AUC 0.988 / 0.964 / 0.988 (all / cross-match / transfer), detect@5% 95% / 83% / 98%, against 66% / 61% / 86% for the baseline.
- **Transfers:** mean rank of the true player among 34 candidates goes from 2.1 to 1.1.
- **Pitch** adds nothing; **routes** can't be judged (only 9 same-map positive pairs).

## What it changed
Decision: jump is the strongest new group and counts as a config-driven feature, reported next to buy; movement and inspect stay as behaviour groups to confirm on the full dataset.

Follow-up issues: rerun on the full dataset (#98), fix the roster and regenerate fingerprints (#97), benchmark support for distribution-distance features (#96), a behaviour-only result without config-driven features (#95), per-map normalisation of movement and pitch (#94).

## Caveats
- 14 maps, 40 players, 4 transfer players; detect@5% intervals span 20 to 60 points.
- 140 of the 202 same-player pairs are same-day; the cross-match test removes them but rests on 10 players.
- Jump is partly a key binding (scroll vs spacebar), like the buy binds: it belongs with config-driven features, not pure behaviour.

## Links
- Branch: `exp/tick-features`, PR #93 (part of #36)
- Full write-up: <https://github.com/CrackedOnTiti/VigilanSee/blob/exp/tick-features/experiments/tick_features/SUMMARY.md>
