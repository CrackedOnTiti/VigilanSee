# Held-out check on the 6 PGL Major Singapore 2026 matches

How the tick-features method does on matches it has never seen. The method is the one in
`experiments/tick_features/` (fold-disjoint standardisation included), unchanged: same feature sets, seed 0,
5 player folds, 1000 bootstrap draws, same tests and metrics. Nothing was tuned on these matches, and
nothing will be: they stay the held-out set.

## Reproduce

From the repo root, with the 6 matches unpacked under `data/heldout_singapore/demos/<match>/`:

```bash
uv run ml/ticks/extract_ticks.py data/heldout_singapore/demos --out data/heldout_singapore/ticks --workers 3
uv run experiments/tick_features/fingerprints.py data/heldout_singapore/demos --out data/heldout_singapore/fingerprints
# held-out matches alone
uv run experiments/tick_features/run.py --ticks data/heldout_singapore/ticks \
  --fingerprints data/heldout_singapore/fingerprints --cache data/heldout_singapore/cache_heldout \
  --out experiments/heldout_singapore/heldout
# all 11 matches: data/heldout_singapore/all11/{ticks,fingerprints} hold symlinks to the 5 dev matches'
# data/ticks/<match> and data/tick_features/fingerprints/*.csv, and to the 6 held-out ones
uv run experiments/tick_features/run.py --ticks data/heldout_singapore/all11/ticks \
  --fingerprints data/heldout_singapore/all11/fingerprints --cache data/heldout_singapore/cache_all11 \
  --out experiments/heldout_singapore/all_matches
# held-out transfer test (own section below): same data as the 11-match run, transfer list from a file
uv run experiments/tick_features/run.py --ticks data/heldout_singapore/all11/ticks \
  --fingerprints data/heldout_singapore/all11/fingerprints --cache data/heldout_singapore/cache_heldout_transfer \
  --out experiments/heldout_singapore/heldout_transfer \
  --transfers experiments/heldout_singapore/heldout_transfers.json
```

The only code change is plumbing: `fingerprints.py` and `run.py` take their data folders as arguments
(defaults unchanged), and `run.py` skips the transfer test when the matches contain no transfer. With the
defaults, `run.py` still writes the published 14-map `results.csv` and `transfer_ranks.csv` byte for byte.

Results: `heldout/` and `all_matches/` each hold `results.csv` (every feature set and test, with the paired
difference against the baseline) and `transfer_ranks.csv`. The held-out `transfer_ranks.csv` is empty: see
below. `heldout_transfer/` holds the held-out transfer test; only its `transfer` rows are new, the others
are the 11-match run again.

## Samples

| Run | Maps | Matches | Players | all: positives / negatives | cross-match: positives / negatives (players with a positive) | transfer: positives / negatives |
|---|---|---|---|---|---|---|
| held-out | 16 | 6 | 40 | 305 / 2745 | 165 / 1485 (15) | none |
| all 11 matches (not held-out) | 30 | 11 | 63 | 856 / 7704 | 576 / 5184 (25) | 26 / 3415 |
| published 14 maps | 14 | 5 | 40 | 202 / 1818 | 62 / 558 (10) | 26 / 1364 |

- **Held-out maps per player:** 2 maps (5 players), 3 (20), 5 (10), 8 (5).
- **Same-match positives:** 140 of the 305 held-out positives are two maps of the same match.
- **What cross-match means here:** for the held-out run, a cross-match pair is two different matches of
  the same event, played 1 to 4 days apart (2 to 6 December by file date). The published cross-match
  pairs span different events, months apart.
- **No held-out transfer test:** no player changes team inside the 6 matches, so the held-out run has no
  transfer test.
- **Transfers in the 11-match run:** it uses the same 4 transfers and 13 query maps as the 14-map run.
  The candidate pool grows from 34 to 58 players.

## Results

AUC (95% CI) and detect@5% (95% CI). Baseline = habits,buy. Best set = habits,buy + jump + movement +
inspect.

| Run | Test | Baseline AUC | Best set AUC | Baseline detect@5% | Best set detect@5% |
|---|---|---|---|---|---|
| held-out | all | 0.915 (0.876-0.945) | 0.991 (0.982-0.997) | 69% (58-78%) | 94% (88-98%) |
| held-out | cross-match | 0.917 (0.866-0.953) | 0.990 (0.977-0.998) | 69% (56-80%) | 95% (87-99%) |
| all 11 matches (not held-out) | all | 0.921 (0.892-0.945) | 0.983 (0.972-0.991) | 69% (59-77%) | 93% (85-96%) |
| all 11 matches (not held-out) | cross-match | 0.918 (0.883-0.944) | 0.979 (0.964-0.989) | 69% (57-78%) | 89% (78-96%) |
| all 11 matches (not held-out) | transfer | 0.926 (0.864-0.990) | 0.985 (0.967-1.000) | 86% (31-96%) | 98% (80-100%) |
| published 14 maps | all | 0.929 (0.892-0.962) | 0.986 (0.974-0.996) | 66% (54-83%) | 94% (84-98%) |
| published 14 maps | cross-match | 0.894 (0.821-0.953) | 0.960 (0.914-0.993) | 61% (47-83%) | 82% (49-98%) |
| published 14 maps | transfer | 0.933 (0.873-0.991) | 0.987 (0.968-1.000) | 86% (40-96%) | 98% (81-100%) |

Paired difference, best set minus baseline (same pairs, same bootstrap draws), with 95% CI:

| Run | Test | AUC | detect@5% |
|---|---|---|---|
| held-out | all | +0.076 (+0.049 to +0.112) | +25% (+18 to +36%) |
| held-out | cross-match | +0.073 (+0.041 to +0.120) | +26% (+16 to +38%) |
| all 11 matches (not held-out) | all | +0.061 (+0.043 to +0.084) | +24% (+18 to +31%) |
| all 11 matches (not held-out) | cross-match | +0.060 (+0.041 to +0.085) | +20% (+13 to +29%) |
| all 11 matches (not held-out) | transfer | +0.059 (+0.008 to +0.121) | +11% (+3 to +52%) |
| published 14 maps | all | +0.057 (+0.027 to +0.091) | +28% (+10 to +38%) |
| published 14 maps | cross-match | +0.066 (+0.007 to +0.135) | +22% (-15 to +39%) |
| published 14 maps | transfer | +0.054 (+0.009 to +0.114) | +12% (+4 to +44%) |

Transfer ranks, mean rank of the true player over each player's query maps (1 = best):

| Run | Feature set | Brollan (3 maps) | Jimpphat (3) | MartinezSa (3) | xfl0ud (4) | mean | candidates |
|---|---|---|---|---|---|---|---|
| all 11 matches (not held-out) | baseline | 1.0 | 5.3 | 1.0 | 6.5 | 3.7 | 58 |
| all 11 matches (not held-out) | best set | 1.0 | 1.7 | 1.0 | 1.2 | 1.2 | 58 |
| published 14 maps | baseline | 1.0 | 2.3 | 1.0 | 3.5 | 2.1 | 34 |
| published 14 maps | best set | 1.0 | 1.7 | 1.0 | 1.0 | 1.2 | 34 |

## Held-out transfer test (Jimpphat and xfl0ud)

A separate run, with the same method and the same data as the 11-match run. Only the transfer list
changes: it comes from `heldout_transfers.json`, passed with `--transfers`, and the default list in
`run.py` is untouched.

- **Queries:** only the two players' post-move Singapore maps.
  - Jimpphat: 3 maps with Aurora in Aurora vs Falcons.
  - xfl0ud: 5 maps with FUT, in FUT vs Spirit and MOUZ vs FUT.
- **References (positives):** their pre-move dev maps.
  - Jimpphat: 2 maps with MOUZ at IEM Rio.
  - xfl0ud: 2 maps with HEROIC at PGL Astana.
- **Their other post-move dev maps:** Jimpphat at BLAST and xfl0ud at the Esports World Cup are neither
  queries nor references.
- **Negatives:** every other player's maps outside the query's match, from the dev and the held-out
  matches.
- **Standardisation:** as in the 11-match run, the reference pairs are the 11-match "all" pairs.

Sample: 2 players, 8 query maps, 16 positive pairs, 2123 negative pairs. Candidates: 58 for Jimpphat's
queries, 63 for xfl0ud's.

| Feature set | AUC (95% CI) | detect@5% (95% CI) | mean rank | Jimpphat | xfl0ud |
|---|---|---|---|---|---|
| habits,buy (baseline) | 0.858 (0.760-0.962) | 67% (55-86%) | 6.0 | 1.7 | 8.6 |
| habits,buy + jump + movement + inspect | 0.981 (0.967-0.990) | 95% (83-98%) | 1.0 | 1.0 | 1.0 |

- **Paired difference, best set minus baseline:** AUC +0.122 (+0.015 to +0.221), detect@5% +28%
  (+3 to +41%).
- **Ranks:** with the best set, the true player ranks first on all 8 query maps. With the baseline,
  xfl0ud's ranks are 3, 4, 9, 11 and 16, and Jimpphat's are 1, 1 and 3.
- **Sample:** 2 players and 16 positive pairs are very few. The intervals are wide, and the
  bootstrap redraws only 2 transfer players.

## Against the 14-map run

- **Baseline:** on the held-out matches it scores close to the 14-map run. AUC 0.915 vs 0.929 on all
  pairs, and detect@5% 69% vs 66%.
- **Best set:** AUC 0.991 on all pairs and 0.990 across matches, against 0.986 and 0.960 on 14 maps.
- **Paired gain:** the gain over the baseline is +0.076 and +0.073 AUC. Its interval is above zero on both
  held-out tests, as on 14 maps.
- **Cross-match is easier here:** the held-out cross-match pairs come from one event a few days apart,
  while the published ones span events months apart. The two cross-match numbers don't measure the same
  thing.
- **11 matches:** the AUCs sit between the two. On transfers, the baseline's mean rank drops from 2.1 to
  3.7 with 24 more candidates: Jimpphat goes from 2.3 to 5.3, and xfl0ud from 3.5 to 6.5. The best set
  keeps a mean rank of 1.2.

## How wide the intervals are

- **On the held-out set:** the best set's AUC intervals are 0.015 wide on all pairs and 0.021 across
  matches. On 14 maps they were 0.022 and 0.079.
- **Held-out detect@5%:** about 10 to 12 points wide for the best set, and about 20 to 24 points for the
  baseline.
- **Transfer intervals stay wide:** still 4 players and 26 positive pairs. Baseline detect@5% runs from
  31% to 96%, and the paired detect@5% gain from +3% to +52%.
- **Size:** 40 players and 16 maps from one event are a small sample.

## Data notes

- **Rosters:** every held-out map has 10 players, 5 per team, and every player plays every map of their
  match.
- **No identity mismatches** across the 11 matches: no SteamID has two names, and no name has two
  SteamIDs. No player was left out.
- **Overlap with the dev set:** 17 held-out players also play in the dev matches, and 23 are new.
- **Team names:** FUT's clan name is "FUT Esports" in the dev match and "FUT ESPORTS" in Singapore. Only
  the case differs, and teams are not used in any pair.
- **File naming:** in Vitality vs G2, two files carry `m2` (`m2-dust2` and `m2-inferno`). They are two
  different maps and count as two observations.
