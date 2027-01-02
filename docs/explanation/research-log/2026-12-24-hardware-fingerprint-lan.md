---
title: Client frame rate as a hardware fingerprint on LAN demos
date: 2026-12-24
author: CrackedOnTiti
status: done
last_reviewed: 2026-12-27
---

# Client frame rate as a hardware fingerprint on LAN demos

## Question

Does the player's frame rate, read from the demo, identify the PC behind an account?

## Method

Each user command carries the render timestamps of the last client frames, which give the frame rate directly. We checked first whether it follows the player or the team's setup, then ran the usual identity test ([experiment summary](../../../experiments/hardware_fingerprint/SUMMARY.md)).

## Result

On these LAN demos the frame rate follows the team's setup: teammates differ less than the same player across two matches, and one team sits at a 400 fps cap. Alone, it is at chance across matches (0.4969). Adding it lowers AUC in every set (-0.0237 across matches after the button-timing fix).

## What it changed

Nothing for now. We cannot judge it until we have data from outside professional LAN events, where each player uses his own PC.

## Caveats

All our demos come from LAN events, often on organiser PCs. Polling rate could not be estimated.

## Links

- Full write-up: [experiments/hardware_fingerprint/SUMMARY.md](../../../experiments/hardware_fingerprint/SUMMARY.md)
