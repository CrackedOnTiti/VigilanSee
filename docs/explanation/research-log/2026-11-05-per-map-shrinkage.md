---
title: Per-map shrinkage of player profiles, and map-centring
date: 2026-11-05
author: CrackedOnTiti
status: done
last_reviewed: 2026-12-04
---

# Per-map shrinkage of player profiles, and map-centring

## Question
A player's profile is one average over all their maps. Does a per-map profile, shrunk toward the player's global profile, identify players better? And is subtracting the population's average per map (map-centring) a simpler way to get the same gain?

## Method
`habits,buy` fingerprints of 65 matches (156 maps, 184 players), scored with `ml/evaluate.py` under a new leak-free mode (`--strict`). Per-map shrinkage with weight n_map / (n_map + k), for fixed k and for per-feature Bühlmann-Straub k. Gains measured with a paired bootstrap (1000 resamples) by match and by player.

## Result
- **Overall, leak-free, k = 2:** detect@5% 87.4% to 90.6% (+3.2 points, 95% CI +0.7 to +5.9), AUC 0.9769 to 0.9811 (+0.41 points, CI +0.20 to +0.64).
- **Chronological:** the AUC gain holds (k = 2: +0.25, CI +0.08 to +0.41). The detection gain is not established for k = 2 (+0.3 points, CI -1.3 to +4.1); with Straub it is, just (+2.1, CI +0.2 to +4.7).
- **Cross-team (team transfers):** no gain established for any k. k = 2: detect@5% +2.2 points (CI -5.5 to +13.7).
- **Shrinkage is needed:** raw per-map profiles (k = 0) do worse than the global profile.
- **Map-centring alone** is not an established gain (+0.07 AUC, CI -0.04 to +0.20) and lowers cross-team AUC by 0.72 (CI -1.31 to -0.11, by match). It adds nothing on top of per-map profiles.

## What it changed
- Proposal: per-map profiles with per-feature Bühlmann-Straub k (no free parameter), with k = 2 as the fallback set in advance.
- Global, k = 2 and Straub became the three profile configurations of the benchmark (`ml/benchmark.py`, PR #90).
- Team transfers are recorded as unsolved by this change.

## Caveats
- Cross-team evidence rests on 9 transfer players and 178 queries; its detection intervals are about 20 points wide.
- 56% of (player, map) cells hold a single map, and 92 of 184 candidates have a single match.
- Straub was added after the first grid, so it must be confirmed on new matches.
- The bootstrap resamples queries, not profiles, and many intervals are reported without multiple-comparison correction.
- Pro data only; impostors are other pros, not a friend playing on someone's account.

## Links
- Branch: `exp/shrinkage-k`, PR #28
- Full write-up: <https://github.com/CrackedOnTiti/VigilanSee/blob/exp/shrinkage-k/experiments/shrinkage_k/SUMMARY.md> (map-centring is its last section)
