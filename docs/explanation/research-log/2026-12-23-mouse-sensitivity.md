---
title: Mouse sensitivity read from demos as an identity feature
date: 2026-12-23
author: CrackedOnTiti
status: done
last_reviewed: 2026-12-27
---

# Mouse sensitivity read from demos as an identity feature

## Question

Can we read each player's in-game sensitivity from the demo, and does it help identify who is behind an account?

## Method

Every view change driven by the mouse is a whole number of one per-player step, which is sensitivity times `m_yaw`. We estimate that step on the 14 development maps, then add it to the best set with the usual protocol ([experiment summary](../../../experiments/mouse_sensitivity/SUMMARY.md)).

## Result

Every player-map gets an estimate. After the button-timing fix, adding sensitivity raises cross-match AUC from 0.9594 to 0.9767 (+0.0173, interval +0.0016 to +0.0389). On all pairs and on transfer, the gain's interval reaches zero. Within a match the step almost never moves, and four players changed it by 5 to 13% between events months apart. A later check on sprays found three player-maps where the step changed during the map, one of which had passed the whole-map quality check.

## What it changed

It opens a new axis after the jump binding: settings are valuable identity data. It helps pin down long-term players who change little. It is also a double-edged sword: a change of settings can mean a new person on the account, or the same player after an upgrade. We have to take that into account before acting on it.

## Caveats

10 players in cross-match pairs. The estimate assumes one step per player and map, which is wrong for the three player-maps above. It is a setting, not a skill: someone copying the owner's settings defeats it. The check against published pro settings was not done.

## Links

- Full write-up: [experiments/mouse_sensitivity/SUMMARY.md](../../../experiments/mouse_sensitivity/SUMMARY.md)
