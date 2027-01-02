---
title: Learned weights after the prior correction
date: 2026-12-24
author: CrackedOnTiti
status: done
last_reviewed: 2026-12-27
---

# Learned weights after the prior correction

## Question

Do learned feature weights beat equal weights once the comparison is fair?

## Method

Keyne found that pooling scores from several logistic models biased the ranking: each model's intercept depended on its share of genuine training pairs. We subtract each model's training log odds and rerun on the same pairs and folds ([experiment summary](../../../experiments/learned_weights/SUMMARY.md)).

## Result

The bias was real, and correcting it narrows the gap, but learned weights still lose. After the button-timing fix: -0.0061 AUC on all pairs, -0.0224 across matches, intervals below zero; -0.0039 on transfer, interval reaching zero.

## What it changed

We keep equal weights for now. We still think learned weights are interesting and keep them in the record: they need data from a much wider range of players before they can be judged.

## Caveats

40 professional players, 10 in cross-match pairs.

## Links

- Full write-up: [experiments/learned_weights/SUMMARY.md](../../../experiments/learned_weights/SUMMARY.md)
