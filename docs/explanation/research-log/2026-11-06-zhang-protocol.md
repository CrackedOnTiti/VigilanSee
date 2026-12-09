---
title: Our method under Zhang's protocol
date: 2026-11-06
author: CrackedOnTiti
status: done
last_reviewed: 2026-12-04
---

# Our method under Zhang's protocol

## Question
How does our untrained distance on `habits,buy` compare with the published figures of Zhang (arXiv 2608.24893) when measured with his protocol rather than ours?

## Method
His protocol on our 156 demos and 184 players: person-disjoint folds, Test A (pairwise, 1:9 positives to negatives) and Test B (history of K = 1, 3, 5 maps against 4 negative groups), 95% CIs from a player-cluster bootstrap. Zhang's figures come from the task brief, not a re-reading of the paper.

## Result
- **Pairwise (Test A):** AUC 0.917 (0.902-0.933). Below his final model E5 (0.956, 0.948-0.965; the intervals don't overlap), above his behaviour-only model E2 (0.874).
- **History (Test B, K = 5):** our per-map profile 0.972 (0.961-0.982), his 0.975: level (his figure is inside our interval).
- **Per-map vs global profile at K = 5:** +0.003 AUC (+0.001 to +0.005), small but established.
- **Aim features alone:** AUC 0.589 (0.559-0.618), against 0.915 for him. Adding aim and strafe to `habits,buy` costs 0.024 AUC (-0.037 to -0.015).
- **Time gap:** our AUC barely moves with the gap between maps (0.920 same day, 0.905 at 31 days or more); his drops from 0.989 to 0.924 by 8 to 30 days.

## What it changed
- Zhang's Test A and Test B became rows of the benchmark (`ml/benchmark.py`, PR #90).
- Aim and strafe stay out of the default feature set.

## Caveats
- Not like for like: different data (his 539 demos, our 156), 245 features against our 20, a trained model against an untrained distance.
- Same-player pairs nearly always share a team, so part of the AUC may be team or context rather than the person.
- Only 0.96% of our negatives are same-demo, against a 25% quota, so we can't say how we do on them.
- "Level" means we can't tell the two apart, not that equality is shown.

## Links
- Branch: `exp/shrinkage-k` (commit `fd38659`), PR #28; the code moved to `ml/zhang.py` in PR #90
- Full write-up: <https://github.com/CrackedOnTiti/VigilanSee/blob/exp/shrinkage-k/experiments/zhang_protocol/SUMMARY.md>
