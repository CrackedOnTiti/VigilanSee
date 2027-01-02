---
title: Decision prototype, two approaches head to head
status: current
last_reviewed: 2026-12-27
---

# Decision prototype: two approaches head to head

Date: 2026-12-27. Author: Thierry Bungaroo.

## Context

Our identity score compares a new game with a player's profile. Two design choices were open: how much each feature group counts, and which normal variation the score is compared against. We tested both with the same protocol: the 14 development maps, the same pairs, folds and bootstrap draws, after the button-timing fix.

## Comparison 1: equal weights or learned weights

A logistic model learned how much each feature group counts. It does worse than equal weights: -0.006 AUC on all pairs, -0.022 across matches, and -0.004 on players who changed team, with intervals below zero or touching it ([learned weights results](../../experiments/learned_weights/SUMMARY.md)).

## Comparison 2: one reference over all maps or one reference per map

A reference per map does worse than the current method, which keeps the current distances and one reference over all maps. For the best set, per map minus current is -0.0066 AUC on all pairs (-0.0203 to +0.0093), -0.0092 across matches (-0.0470 to +0.0472) and -0.0207 on players who changed team (-0.0431 to +0.0000) ([V1 results](../../experiments/per_map_norm/v1/results.csv), column `vs_current_auc`; [per-map reference results](../../experiments/per_map_norm/SUMMARY.md)).

The per-map rows also change the distance. A pooled control keeps that distance fixed and uses one reference over all maps, so it measures the reference alone. Against it, per map is higher for the best set: +0.0118 on all pairs (+0.0031 to +0.0223), +0.0152 across matches (-0.0027 to +0.0344) and +0.0103 on players who changed team (-0.0055 to +0.0210). Only the first interval excludes zero ([V1 results](../../experiments/per_map_norm/v1/results.csv), column `vs_pooled_auc`).

## Decision

We keep equal weights and one pooled reference, as a provisional choice.

With 40 professional players, a more tuned setup mostly learns these players' habits. Pros play almost mechanically, and we cannot expect these numbers to fit the whole player base. We keep both comparisons in the record, because we expect to run them again.

## What would make us revisit it

A much larger pool of players, with enough data for each rank. Then we redo the weights and references properly, per rank, as described in our [subjects to challenge](expert-subjects.md).
