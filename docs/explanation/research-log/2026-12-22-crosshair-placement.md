---
title: Crosshair placement and fire mode by distance
date: 2026-12-22
author: keynepekar
status: done
last_reviewed: 2026-12-22
---

# Crosshair placement and fire mode by distance

## Question

Do first-shot placement, fire mode by distance and moving pitch improve identification over habits,
buy, jump, movement and inspect (#162)?

## Method

We used the 14 development maps and the same pairs, folds and bootstrap draws as the tick experiment.
A shot acquires an enemy within 5 degrees. We follow the target while the same weapon fires under one
press. We use the command bit because the stored attack flag can lag by one tick (#166).
The [experiment summary](../../../experiments/tick_features/crosshair/SUMMARY.md) gives the commands,
coverage, alternative inputs and sensitivity checks.

## Result

Across matches, placement scored 0.4505, fire mode 0.5199 and moving pitch 0.6335 on their own.
Of the three new groups, only moving pitch had a cross-match AUC interval above chance
(0.5415 to 0.7202). It is worth revisiting with more matches. The reference uses the
extraction from before #166. Adding pitch alone reduced reference AUC from 0.9601 to 0.9458. Adding all three gave 0.9022,
a paired change of -0.0579 (95% interval -0.0929 to -0.0276). Using the stored flag gave 0.8902.
Changing the cone, gap or distance bands did not reverse the result.

## Decision

Keep the reference unchanged. There are only ten players in positive cross-match pairs.
An enemy behind a wall may enter the cone. Revisit that limitation when independent line-of-sight
checks are available (#160).
