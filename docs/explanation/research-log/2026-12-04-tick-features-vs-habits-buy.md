---
title: Tick features vs habits,buy on 14 maps
date: 2026-12-04
author: CrackedOnTiti
status: done
last_reviewed: 2026-12-23
---

# Tick features vs habits,buy on 14 maps

## Question
Do the new tick-level feature groups (jump, inspect, movement, pitch, opening routes) identify players better than our current `habits,buy` features, alone or combined with them?

## Method
140 player-maps (14 maps, 40 players). Same pairs for every feature set: a Zhang Test A style pairwise test, a cross-match variant and a transfer test (4 players, 13 query maps). One distance per group, no training beyond standardisation fitted on players outside the pair's folds; player-cluster bootstrap, and a paired bootstrap against the baseline.

## Result
Corrected on 2026-12-23: the numbers below were updated from [`results.csv`](https://github.com/CrackedOnTiti/VigilanSee/blob/fbf449dfcb8377298baa56e506e62cdf13184cf4/experiments/tick_features/results.csv) after the 2026-12-17 fix of a leak in the standardisation, which lowered every set combining `habits,buy` with tick groups by 0.001 to 0.014 AUC.

- **No tick group beats `habits,buy` alone.** Baseline AUC 0.929 (0.892-0.962) on all pairs, 0.894 cross-match, 0.933 transfer.
- **Adding jump to `habits,buy` helps on every test**, paired interval above zero: AUC +0.048 (+0.023 to +0.077) all pairs, +0.066 (+0.020 to +0.121) cross-match, +0.040 (+0.008 to +0.082) transfer.
- **Best set, `habits,buy` + jump + movement + inspect:** AUC 0.986 / 0.960 / 0.987 (all / cross-match / transfer), detect@5% 94% / 82% / 98%, against 66% / 61% / 86% for the baseline.
- **Transfers:** mean rank of the true player among 34 candidates goes from 2.1 to 1.2.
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
