---
title: Tick extractor verified on 14 real HLTV maps
date: 2026-12-04
author: CrackedOnTiti
status: done
last_reviewed: 2026-12-04
---

# Tick extractor verified on 14 real HLTV maps

## Question
The tick-level extractor (`ml/ticks/`, issue #36) was written against fakes and 15 written-down assumptions about demoparser2. Do they hold on real demos, and how big are the tables?

## Method
14 maps from 5 HLTV matches (game patches 14141 to 14178), demoparser2 0.42.2. Each assumption checked against what the parser returns; the output cross-checked against the existing per-map fingerprints of the same players.

## Result
- **What real demos broke:**
  - The `buttons` field is gone from patch 14172 on; held keys now come from `usercmd_buttonstate_1`.
  - demoparser2 never refuses an unknown field, it silently returns no column; the extractor now checks the columns it gets.
  - Scroll-wheel jumps only exist in `usercmd_buttonstate_3`, and the `player_jump` event doesn't exist; a derived `takeoff` event replaces it.
  - Round boundaries: the round counter increments on `round_end`, there is a winnerless `round_end` at match start, a match-end freeze flag and a voided pre-match round.
  - Coaches sit on team slots and are dropped (never alive); crouch reads `ducked`, since `ducking` is the transition.
- **Volumes:** 16.6 to 24.4 MB of Parquet per 40 minutes, against a synthetic estimate of 57 MB; 341 MB for all 14 maps.
- **Time and memory:** 29 to 65 s per map, 358 s for all 14 with 2 maps at a time; peak memory about 2.8 GiB per worker, on a 6-core laptop ([TIMINGS.md](https://github.com/CrackedOnTiti/VigilanSee/blob/feature/tick-parser/ml/ticks/TIMINGS.md)).
- **Cross-check:** correlation 0.9998 to 1.0 with the fingerprints on old-patch maps.
- 43 tests pass on fakes reshaped to the real output.

## What it changed
- The extractor, `SCHEMA.md` and tests were fixed, and demoparser2 0.42.2 is pinned in `ml/ticks/` and `ml/extract.py`.
- The new-patch fingerprints were computed with an older demoparser2 and need regenerating; the roster bug found on the way (coaches kept, early leavers dropped) is issue #97.

## Caveats
- 14 maps, 5 matches, one patch range. Two assumptions are still open: fast weapon switch, and tick numbering in split (`-p2`) demos.

## Links
- Branch: `feature/tick-parser`, PR #91 (part of #36)
- Full write-up: <https://github.com/CrackedOnTiti/VigilanSee/blob/feature/tick-parser/ml/ticks/README.md> (checklist), <https://github.com/CrackedOnTiti/VigilanSee/blob/feature/tick-parser/ml/ticks/SCHEMA.md> (fields and volumes) and <https://github.com/CrackedOnTiti/VigilanSee/blob/feature/tick-parser/ml/ticks/TIMINGS.md> (time and memory)
