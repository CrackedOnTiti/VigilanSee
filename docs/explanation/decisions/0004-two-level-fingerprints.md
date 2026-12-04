---
title: Two-level fingerprints now, population level later
status: accepted
date: 2026-10
---

# 0004. Two-level fingerprints now, population level later

- **Author:** Aymeric (`M3RICK`). Drafted into the repo from the register presented at the 23 October and 13 November 2026 mentor meetings; Aymeric to confirm.
- **Related:** PR #28 (per-map shrinkage, see the amendment below), [research log: per-map shrinkage](../research-log/2026-11-05-per-map-shrinkage.md)

> Amendment proposed: 2026-11-05 (how the context level is built and shrunk, measured in PR #28; not merged yet)

## Context
A player's behaviour changes with context: map, side, team. With one global profile per player, a map played in an unusual context looks like a different person, and verification fails on team and role changes. Measured on the current code, leak-free, with `habits,buy` and one global profile: 87.4% of impostors detected at 5% false alarms overall, against 63.6% when the true player's profile comes only from maps with another team ([shrinkage write-up](https://github.com/CrackedOnTiti/VigilanSee/blob/exp/shrinkage-k/experiments/shrinkage_k/SUMMARY.md)). The dataset is still small.

## Decision
Two levels now: a player's global profile, plus player x context profiles shrunk toward it. Each context cell gets weight w = n / (n + k), where n is how much data the cell holds, so a cell with little data stays close to the player's global profile. Population norms (how everyone plays a context) come later, when the data allows. This extends the shrinkage already applied to each player's variance to the mean, per context. Everything stays statistical: k is estimated or tuned against the evaluation protocol, not learned by gradient descent.

**Proposed amendment (PR #28, open):** the context is the map, because fingerprints are per map and carry no side split. k is estimated per feature with Bühlmann-Straub (no free parameter), with k = 2 as the fallback set in advance. Measured leak-free with k = 2: detect@5% 87.4% to 90.6% (+3.2 points, 95% CI +0.7 to +5.9). Raw per-map profiles without shrinkage (k = 0) do worse than the global profile, so the shrinkage is needed. No configuration gives an established gain after a team transfer. Subtracting the population's average per map was also tested and isn't an established gain. Straub was chosen after the first grid, so it must be confirmed on new matches before this amendment is accepted.

## Alternatives considered
- **A single global profile per player:** fails on team and role changes (measured, see Context).
- **Three levels, with population norms:** needs far more data than we have.

## Consequences
- Players without history get no help: shrinkage pulls toward the player's own global profile, and there is no population level to fall back on yet. Revisit when the dataset grows.
- Every new feature must be measurable per context cell, and every evaluation has to keep the query's match out of both levels (leak-free mode in `ml/evaluate.py`, PR #28).
- Team transfers are not solved by this decision.

## Questions for Aymeric
1. The exact date of the decision (the register says "October 2026").
2. The cell was planned as player x map x side, counted in halves. Is per map (what the fingerprints allow today) the intended form for now?
3. `ml/evaluate.py` and `ml/vectors/habits.py` cite ADR 0007, 0012 and 0013 from the ML decisions kept in `ml/`. Are they this decision, and should their content be merged here or into new ADRs?
4. Which run first measured that a single global profile fails after a transfer? The register's figure differs from the current code (question also asked in PR #28).
