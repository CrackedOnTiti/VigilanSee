---
title: Motor habits vs opening routes across team transfers, first look
date: 2026-12-04
author: CrackedOnTiti
status: superseded
last_reviewed: 2026-12-04
---

# Motor habits vs opening routes across team transfers, first look

> Superseded by [Tick features vs habits,buy on 14 maps](2026-12-04-tick-features-vs-habits-buy.md), which measures the same groups with a fixed protocol and confidence intervals.

## Question
After a player changes team, which tick-level habits still point to them: motor habits (movement, jumps, inspects, pitch) or opening routes?

## Method
Exploratory, on the 14 extracted maps: 4 players with maps before and after a transfer. For each feature group, rank the player's own earlier profile among all candidates; in a best-of-five, check whether the same player is closest across maps.

## Result
- **Movement transition matrix:** own earlier profile ranks 1, 1, 2 and 4 of 40 candidates; in the best-of-five, the right player for 38 of 40 maps.
- **Jump habits (scroll vs spacebar):** own profile first for 3 of 4 players.
- **Inspect rhythm:** mixed. **Pitch:** map- and team-driven.
- **Opening routes on dust2:** team- and position-driven; own earlier routes rank around the median on T side.

## What it changed
Motor habits were taken forward to a measured comparison against `habits,buy`; routes were kept in it but expected to be weak.

## Caveats
4 players, no confidence intervals, no fixed protocol: a first look, not a result.

## Links
- Branch: `feature/tick-parser`, PR #91 (section "First look at transfers"); the numbers exist only in that PR description
- Full write-up: none; see the superseding entry
