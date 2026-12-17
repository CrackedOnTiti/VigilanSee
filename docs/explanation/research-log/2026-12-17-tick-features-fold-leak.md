---
title: Fold leak in the tick features standardisation, fixed and rerun
date: 2026-12-17
author: CrackedOnTiti
status: done
last_reviewed: 2026-12-17
---

# Fold leak in the tick features standardisation, fixed and rerun

## Question
Keyne found two bugs in the tick features experiment on PR #93. First, a leak in the standardisation: when combining habits,buy with tick groups, the reference distances used to standardise a pair were fitted with that pair's folds inside. Second, a player missing from the first live tick of a round crashed the run and stopped vector generation for the whole map. How much did the leak inflate the results, and does the verdict hold?

## Method
- **Leak, verified first:** on synthetic data, changing one map of an unrelated player in the evaluated pair's fold moved the combined habits,buy + jump score from 0.4647 to 0.5818, with the raw baseline unchanged. This is Keyne's reproduction, kept as a test.
- **Leak, fixed:** for a pair from folds a and b, each reference pair from folds c and d now gets its habits,buy distance fitted on the folds outside {a, b, c, d}. The test now passes.
- **Missing player:** only that player's route for that round is skipped, not the map. A regression test covers a player absent from the first live tick.
- **Rerun:** the same 14 maps, seeds and pairs. Before fixing, the old code reproduced the published results byte for byte on the re-extracted maps.

## Result
- **Unchanged:** the raw baseline, every tick group alone, the tick-only combinations and the same-map rows. The tick vectors are identical: the missing-player case doesn't occur on these 14 maps.
- **Changed:** every set combining habits,buy with tick groups, AUC down by 0.001 to 0.014.
- **habits,buy + jump against the baseline:** paired AUC +0.051 / +0.072 / +0.043 before, +0.048 (+0.023 to +0.077) / +0.066 (+0.020 to +0.121) / +0.040 (+0.008 to +0.082) after (all / cross-match / transfer).
- **Best set, habits,buy + jump + movement + inspect:** AUC 0.988 / 0.964 / 0.988 before, 0.986 / 0.960 / 0.987 after; detect@5% 95% / 83% / 98% before, 94% / 82% / 98% after.
- **Transfers:** the best set's mean rank goes from 1.1 to 1.2 of 34 (Jimpphat's nuke query from second to third).

## What it changed
- **Verdict holds:** jump still beats the baseline on all three tests, and the best set is unchanged.
- **Inspect:** its gain is now established on all pairs only (+0.028, +0.010 to +0.048); the transfer gain no longer is (+0.011, -0.010 to +0.056).
- **Movement:** no established gain left; its transfer interval now reaches zero (+0.022, -0.000 to +0.076).
- **Pitch:** adding it now lowers the baseline on all pairs (-0.043, -0.083 to -0.007).

## Caveats
- Same sample as the first run: 14 maps, 40 players, 4 transfer players. The differences are well inside the bootstrap intervals; what moved is which intervals touch zero.

## Links
- Branch: `fix/tick-features-eval`, PR into `exp/tick-features` (Keyne's review of #93)
- Full write-up: <https://github.com/CrackedOnTiti/VigilanSee/blob/exp/tick-features/experiments/tick_features/SUMMARY.md> (section "Correction: fold-disjoint reference distances")
- Previous entry: [Tick features vs habits,buy on 14 maps](2026-12-04-tick-features-vs-habits-buy.md)
