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

## Comparison 2: one pooled reference or one reference per map

A reference per map does worse than one pooled reference: -0.007 AUC on all pairs, -0.009 across matches and -0.021 on players who changed team ([per-map reference results](../../experiments/per_map_norm/SUMMARY.md)).

## Decision

We keep equal weights and one pooled reference, as a provisional choice.

With 40 professional players, a more tuned setup mostly learns these players' habits. Pros play almost mechanically, and we cannot expect these numbers to fit the whole player base. We keep both comparisons in the record, because we expect to run them again.

## What would make us revisit it

A much larger pool of players, with enough data for each rank. Then we redo the weights and references properly, per rank, as described in our [subjects to challenge](expert-subjects.md).
