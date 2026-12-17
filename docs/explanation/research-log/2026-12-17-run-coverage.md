---
title: Runs of matches now require full coverage
date: 2026-12-17
author: CrackedOnTiti
status: done
last_reviewed: 2026-12-17
---

# Runs of matches now require full coverage

## Question
Keyne found on PR #28 that the "N matches in a row" rows averaged distances over the union of candidates, and pandas skips missing values in a mean. A candidate with a distance in only one match of a run was judged on that one distance. Does that change our 2, 3 and 5 match results?

## Method
- **Verified first:** Keyne's synthetic two-match case (A 0.622 and 0.494, B 1.089 and 1.358, C missing then 0). C won with a mean of 0. It is now a test.
- **Fix:** a candidate counts for a run only with a distance in every match of the run (and for a match, in every map). A new `full coverage` column gives the share of candidates kept, pooled over runs.
- **Rerun:** the chronological rows on the same 65 matches. Before fixing, the old code reproduced the published `chronological.csv` byte for byte.

## Result
- **Coverage:** 89% of a run's candidates have a distance in every match for 2-match runs, 83% for 3 and 73% for 5.
- **Detection and AUC:** unchanged at the precision we report. Global profile: detect@5% 98% / 99% / 100%, AUC 0.994 / 0.998 / 0.999 (2 / 3 / 5 matches).
- **Top-1:** up 1 to 2 points. Global profile: 93% / 96% / 99% before, 94% / 98% / 100% after. With k = 2: 95% / 98% / 100% before, 97% / 99% / 100% after.
- Every other chronological row, `past: whole match` included, is identical.

## What it changed
The 2, 3 and 5 match rows can be quoted as they were for detection and AUC. Identification on runs was slightly understated: some impostors only won because they were scored on a single match. The conclusions of the per-map shrinkage experiment don't rest on these rows and are unchanged.

## Caveats
- 65 matches, 92 queryable players. The run rows rest on 64, 56 and 36 players.

## Links
- Branch: `fix/shrinkage-coverage`, PR into `exp/shrinkage-k` (Keyne's review of #28)
- Full write-up: <https://github.com/CrackedOnTiti/VigilanSee/blob/exp/shrinkage-k/experiments/shrinkage_k/SUMMARY.md> (section "Correction: full match coverage in runs of matches")
- Data: <https://github.com/CrackedOnTiti/VigilanSee/blob/exp/shrinkage-k/experiments/shrinkage_k/chronological.csv>
