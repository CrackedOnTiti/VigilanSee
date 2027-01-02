---
title: Profile size and flag threshold for the beta
date: 2026-12-28
author: CrackedOnTiti
status: done
last_reviewed: 2026-12-29
---

# Profile size and flag threshold for the beta

## Question

How many past maps must a player's profile hold before the typicality score is reliable? And at which score should the beta flag a game as "probably not the account owner"?

## Method

V1 inputs on the 14 development maps, the equal-weight best set plus sensitivity. Profiles of k past maps, with the same scored games and the same reference for every k. Answer rules fixed before the run: the smallest k whose AUC gain over k = 1 has an interval above zero, and the lowest cut-off whose false-alarm interval ends at or below 10% ([experiment summary](https://github.com/CrackedOnTiti/VigilanSee/blob/exp/profile-size-threshold/experiments/profile_size_threshold/SUMMARY.md)).

## Result

Neither answer is established. Cross-match, a one-map profile already gives a typicality AUC of 0.957, and the gain of k = 2 (+0.013) has an interval that starts at exactly zero ([profile_curve.csv](https://github.com/CrackedOnTiti/VigilanSee/blob/exp/profile-size-threshold/experiments/profile_size_threshold/profile_curve.csv)). At k = 1, every cut-off flags 5.0% of genuine games, one game of 20, with an interval up to 16.7%. The 0.95 and 0.99 cut-offs flag the same games, because the reference holds at most 18 profiles ([thresholds.csv](https://github.com/CrackedOnTiti/VigilanSee/blob/exp/profile-size-threshold/experiments/profile_size_threshold/thresholds.csv)).

## What it changed

For now this is a data problem. With more data and more edge cases, we should be able to build better formulas and better outputs overall. The question isn't wrong, maybe misguided, and more data can fix that too. The rerun on the larger dataset will tell.

## Caveats

20 genuine scored games from 10 players and 5 matches. The references are mostly same-day pairs, so false alarms across days may be higher.

## Links

- Branch: `exp/profile-size-threshold`
- Full write-up: <https://github.com/CrackedOnTiti/VigilanSee/blob/exp/profile-size-threshold/experiments/profile_size_threshold/SUMMARY.md>
