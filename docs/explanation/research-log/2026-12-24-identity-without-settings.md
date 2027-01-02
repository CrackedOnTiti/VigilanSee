---
title: Identity without settings and key bindings
date: 2026-12-24
author: CrackedOnTiti
status: done
last_reviewed: 2026-12-27
---

# Identity without settings and key bindings

## Question

How well do we identify players if someone copies the owner's settings and key bindings?

## Method

We kept only the behaviour groups that no setting controls, movement and inspect timing, and compared them with the full set, with the usual protocol ([experiment summary](../../../experiments/hardware_fingerprint/SUMMARY.md)).

## Result

Across matches, movement and inspect alone reach 0.8527 AUC (interval 0.7545 to 0.9362), against 0.9772 for the full set with settings and sensitivity. These numbers come from before the button-timing fix; the V1 rerun moved no AUC by more than 0.009.

## What it changed

It measures our weakest point: a careful impostor who copies settings. We need behaviour features that survive that, and we expect the gap to shrink as player profiles get richer and cover more data. Some loss will remain.

## Caveats

10 players in cross-match pairs.

## Links

- Full write-up: [experiments/hardware_fingerprint/SUMMARY.md](../../../experiments/hardware_fingerprint/SUMMARY.md)
