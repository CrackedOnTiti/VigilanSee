# Typicality score and profile size, on the 14 dev maps

Reproduce from the repo root (after `experiments/tick_features/run.py`, which builds the cache):

```bash
uv run experiments/typicality/run.py       # both jobs, about 20 s
python3 experiments/typicality/tables.py   # the tables below, from the CSVs
```

Same 14 maps (5 dev matches), pairs, folds (5), seed (0) and bootstrap (1000 draws) as
`experiments/tick_features/`. The distance rows below are identical to the equal-weight best set there.
This folder holds aggregates only: `auc.csv`, `typicality.csv`, `references.csv`, `profiles.csv` and
`profile_shares.csv`.

**Button lag.** These numbers use the current extraction, where FIRE and inspect start one tick late on
the patch 14141 and 14160 maps. They will be rerun once Keyne's fix for that lag lands.

## V1 rerun: fixed button timing

The rerun of [V1_RERUN.md](../V1_RERUN.md), on the tick tables re-extracted with command buttons and the
command-based habits. It lifts the button-lag caveat above. Same pairs, folds, seed and 1,000 bootstrap
draws. `uv run experiments/typicality/run.py --v1` writes the same file names in `v1/`;
`python3 experiments/typicality/tables.py --v1` prints the tables of this summary from them.
`v1/references.csv` is identical to `references.csv`: the reference sizes do not depend on buttons.

| Test | Set | AUC before | AUC V1 | Change | vs distance before | vs distance V1 |
|---|---|---|---|---|---|---|
| all pairs (40 players) | distance | 0.9864 (0.9741 to 0.9958) | 0.9862 (0.9738 to 0.9958) | -0.0002 |  |  |
| all pairs (40 players) | typicality, pooled | 0.9796 (0.9607 to 0.9936) | 0.9796 (0.9607 to 0.9939) | +0.0000 | -0.0068 (-0.0145 to -0.0017) | -0.0066 (-0.0139 to -0.0017) |
| cross-match (10 players) | distance | 0.9601 (0.9138 to 0.9927) | 0.9594 (0.9125 to 0.9930) | -0.0007 |  |  |
| cross-match (10 players) | typicality, pooled | 0.9434 (0.8752 to 0.9893) | 0.9420 (0.8709 to 0.9892) | -0.0014 | -0.0166 (-0.0401 to -0.0015) | -0.0174 (-0.0427 to -0.0015) |
| transfer (4 players) | distance | 0.9871 (0.9680 to 1.0000) | 0.9873 (0.9683 to 1.0000) | +0.0002 |  |  |
| transfer (4 players) | typicality, pooled | 0.9830 (0.9590 to 1.0000) | 0.9824 (0.9582 to 1.0000) | -0.0006 | -0.0041 (-0.0108 to +0.0000) | -0.0049 (-0.0115 to +0.0000) |

| Test | Pairs | Cut-off | Genuine above, before | Genuine above, V1 | Impostors above, before | Impostors above, V1 |
|---|---|---|---|---|---|---|
| all pairs | 202 genuine | 0.9 | 9.9% | 8.9% | 95.7% | 96.0% |
| all pairs | 202 genuine | 0.95 | 6.4% | 6.4% | 91.1% | 91.2% |
| all pairs | 202 genuine | 0.99 | 1.5% | 1.5% | 66.4% | 64.6% |
| cross-match | 62 genuine | 0.9 | 9.7% | 9.7% | 86.7% | 86.9% |
| cross-match | 62 genuine | 0.95 | 6.5% | 6.5% | 74.9% | 74.0% |
| cross-match | 62 genuine | 0.99 | 3.2% | 3.2% | 56.5% | 54.5% |
| transfer | 26 genuine | 0.9 | 3.9% | 3.9% | 94.7% | 95.2% |
| transfer | 26 genuine | 0.95 | 3.9% | 3.9% | 86.4% | 86.0% |
| transfer | 26 genuine | 0.99 | 0.0% | 0.0% | 54.0% | 51.2% |

- **No conclusion changes.** The pooled score is still honest on all pairs and cross-match and lower on
  transfer. The AUC is still slightly below the distance's AUC, with intervals below or touching zero.
  The by-context reference still lowers separation: impostors above 0.90 on all pairs are 84.1% by
  context against 96.0% pooled (`v1/typicality.csv`).
- **Profiles.** The 'all' variant goes 0.9870, 0.9919, 0.9964, 0.9948 for k = 1 to 4, and cross-match
  stays flat at 0.9730, 0.9771, 0.9753 for k = 1 to 3 (`v1/profiles.csv`). Same players at each k as
  before.

**Before the button-timing fix.** Every other number in this summary comes from the old tables, in the
CSVs of this folder.

## The score, as built (spec for the Rust port)

1. **Distance.** For two maps, the equal-weight best-set distance: the mean of the standardised
   habits,buy, jump, movement and inspect distances. Each group is standardised with the mean and
   standard deviation of the reference pairs (the same pipeline as `experiments/tick_features/`).
2. **Reference.** A sorted list of distances between two maps of the same player, from players other
   than the one being scored. Two lists in the version tested here: same map name, and different map
   names.
3. **Typicality.** `t = (number of reference distances strictly smaller than d) / (size of the list)`,
   using the list of the pair's context. With an empty list there is no score.
4. **Shown value.** `1 - t`, "how sure we are it's them". 0.5 is an ordinary game for that player.
5. **Profile.** Against a player's profile of k past maps, `d` is the mean of the k map-to-map
   distances, and the reference list holds genuine profile distances of the same k.

In production the reference would come from the whole labelled set; here it comes from training folds
only, so every number below is measured on players the reference never saw.

## Fixed before looking

Written in `run.py`'s docstring and committed before the first run on real data:

- **Distance.** The equal-weight best set (learned weights did not beat it, #41).
- **References.** Fitted per pair of folds, on genuine training pairs only, with distances standardised
  without those folds. Two references by context, same map and different maps; a pooled reference as
  the control. No fallback when a context has no genuine pair. A test changes every reference pair that
  touches the held-out folds and checks that no held-out score moves.
- **Checks.** The share of genuine and impostor pairs above 0.90, 0.95 and 0.99, and the AUC of the
  typicality against the distance's AUC, with identity-bootstrap intervals.
- **Profiles.** The mean of k map-to-map distances, one seeded k-subset per (variant, k, query,
  candidate), two variants ('all': any other map; 'cross-match': maps from other matches only), a
  pooled reference of genuine profiles of players outside the trial's folds, and a stop at the largest k
  with at least 20 genuine queries.

## Verdict

- **The score is honest against references like its own.** On held-out genuine pairs, the share above
  0.90 / 0.95 / 0.99 is 9.9% / 6.4% / 1.5% on all pairs with the pooled reference (expected 10% / 5% /
  1%). Cross-match is close too. On transfer it is lower (3.9% / 3.9% / 0.0%), with only 26 genuine
  pairs from 4 players. This holds because the held-out pairs look like the reference pairs, and the
  all-pairs reference is made mostly of same-day pairs (140 of the 202 genuine pairs of that test come
  from the same match, see `experiments/tick_features/SUMMARY.md`). A genuine game compared with games
  from other days is usually further away, so in production false alarms will run above the nominal
  10% / 5% / 1% until the reference is built from pairs across days.
- **Two references by context do not help on 14 maps.** The same-map reference holds only 4 to 8
  genuine pairs per pair of folds, so its score moves in steps of at least 0.125 and the high cut-offs
  mean "further than all of them". Honesty is about the same for both, but separation and AUC are
  lower by context: impostors above 0.90 on all pairs drop from 95.7% (pooled) to 84.0% (by context),
  and AUC from 0.980 to 0.960. The decision to keep two references is left open; see the open point
  below.
- **The AUC is slightly below the distance's AUC.** The expected equality does not hold exactly:
  pooled -0.007 (all pairs), -0.017 (cross-match), -0.004 (transfer), with intervals below or touching
  zero. The score is monotone in the distance only inside one pair of folds; each pair of folds has its
  own reference, and many impostors tie at the top of the scale. A single reference fitted on all
  labelled pairs, as in production, would be monotone.
- **Profiles: no established gain from more maps.** On the 'all' variant the AUC goes 0.987, 0.992,
  0.997, 0.995 for k = 1 to 4, and impostors above 0.99 go 60.8%, 76.9%, 90.3%, 89.0%. Two things weaken
  that rise. The 'all' profiles can include maps from the query's own match. And the players change
  with k (40 at k = 1, 30 at k = 2, 19 at k = 3, 10 at k = 4): a larger k keeps only the players with
  many maps, so the rows are not the same population and were not compared pairwise. The cross-match
  variant, closer to how the product will compare games, stays flat: 0.974, 0.978, 0.976 for k = 1 to
  3. Honesty holds at every k. Beyond k = 4 there are fewer than 20 genuine queries (stop at k = 4;
  cross-match stops at k = 3).
- **Cross-match profiles are coarse.** Their reference holds 10 to 25 profiles, so 0.95 and 0.99 often
  give the same share.

## Results

AUC (95% CI). Typicality rows: paired difference with the distance below each value.

| Score | all | cross-match | transfer |
|---|---|---|---|
| distance | 0.986 (0.974-0.996) | 0.960 (0.914-0.993) | 0.987 (0.968-1.000) |
| typicality, by context | 0.960 (0.940-0.978)<br>-0.026 (-0.038 to -0.016) | 0.940 (0.873-0.986)<br>-0.020 (-0.043 to -0.005) | 0.971 (0.947-0.998)<br>-0.017 (-0.023 to -0.001) |
| typicality, pooled | 0.980 (0.961-0.994)<br>-0.007 (-0.015 to -0.002) | 0.943 (0.875-0.989)<br>-0.017 (-0.040 to -0.002) | 0.983 (0.959-1.000)<br>-0.004 (-0.011 to +0.000) |

Pairs per test (the same for every score):

| Test | Genuine pairs | Impostor pairs | Players with a genuine pair |
|---|---|---|---|
| all | 202 | 1818 | 40 |
| cross-match | 62 | 558 | 10 |
| transfer | 26 | 1364 | 4 |

Share of pairs above each cut-off, reference by context (95% CI). Honesty: genuine near the expected share. Separation: impostors as high as possible.

| Test | Cut-off | Expected (genuine) | Genuine | Impostor |
|---|---|---|---|---|
| all | 0.9 | 10% | 9.4% (4.3 to 16.1%) | 84.0% (77.8 to 90.2%) |
| all | 0.95 | 5% | 5.9% (1.9 to 11.4%) | 81.7% (74.7 to 88.7%) |
| all | 0.99 | 1% | 2.0% (0.0 to 5.3%) | 74.8% (65.5 to 83.8%) |
| cross-match | 0.9 | 10% | 9.7% (0.0 to 25.0%) | 84.4% (77.0 to 91.3%) |
| cross-match | 0.95 | 5% | 6.5% (0.0 to 18.4%) | 79.0% (70.4 to 86.7%) |
| cross-match | 0.99 | 1% | 3.2% (0.0 to 10.7%) | 62.7% (50.8 to 73.6%) |
| transfer | 0.9 | 10% | 3.9% (0.0 to 16.7%) | 87.2% (80.7 to 92.1%) |
| transfer | 0.95 | 5% | 3.9% (0.0 to 16.7%) | 83.0% (73.2 to 90.8%) |
| transfer | 0.99 | 1% | 0.0% (0.0 to 0.0%) | 69.9% (56.8 to 83.5%) |

Share of pairs above each cut-off, reference pooled (95% CI). Honesty: genuine near the expected share. Separation: impostors as high as possible.

| Test | Cut-off | Expected (genuine) | Genuine | Impostor |
|---|---|---|---|---|
| all | 0.9 | 10% | 9.9% (4.5 to 17.1%) | 95.7% (92.5 to 98.5%) |
| all | 0.95 | 5% | 6.4% (1.9 to 12.5%) | 91.1% (85.9 to 96.0%) |
| all | 0.99 | 1% | 1.5% (0.0 to 4.7%) | 66.4% (54.6 to 76.8%) |
| cross-match | 0.9 | 10% | 9.7% (0.0 to 25.0%) | 86.7% (78.7 to 93.3%) |
| cross-match | 0.95 | 5% | 6.5% (0.0 to 18.4%) | 74.9% (63.8 to 83.8%) |
| cross-match | 0.99 | 1% | 3.2% (0.0 to 10.7%) | 56.5% (43.2 to 68.4%) |
| transfer | 0.9 | 10% | 3.9% (0.0 to 16.7%) | 94.7% (88.2 to 98.9%) |
| transfer | 0.95 | 5% | 3.9% (0.0 to 16.7%) | 86.4% (75.1 to 96.3%) |
| transfer | 0.99 | 1% | 0.0% (0.0 to 0.0%) | 54.0% (39.0 to 69.8%) |

Genuine training pairs per reference, over the pairs of folds:

| Test | Reference | Smallest | Largest |
|---|---|---|---|
| all | pooled | 112 | 171 |
| all | same map | 4 | 8 |
| all | different maps | 107 | 163 |
| cross-match | pooled | 30 | 56 |
| cross-match | same map | 4 | 8 |
| cross-match | different maps | 25 | 48 |
| transfer | pooled | 112 | 171 |
| transfer | same map | 4 | 8 |
| transfer | different maps | 107 | 163 |

Profile of k maps: AUC of the profile distance (95% CI), and what is left at each k:

| Variant | k | AUC | Genuine queries | Players with a genuine query | Impostor trials | Smallest reference |
|---|---|---|---|---|---|---|
| all | 1 | 0.987 (0.971-0.997) | 140 | 40 | 5460 | 82 |
| all | 2 | 0.992 (0.981-0.999) | 120 | 30 | 5460 | 66 |
| all | 3 | 0.997 (0.993-1.000) | 87 | 19 | 4080 | 45 |
| all | 4 | 0.995 (0.989-0.999) | 51 | 10 | 2573 | 25 |
| cross-match | 1 | 0.974 (0.953-0.994) | 51 | 10 | 4659 | 25 |
| cross-match | 2 | 0.978 (0.951-0.997) | 51 | 10 | 4659 | 25 |
| cross-match | 3 | 0.976 (0.940-0.998) | 20 | 10 | 3180 | 10 |

Profile typicality, variant all: share above each cut-off (95% CI):

| k | Cut-off | Expected (genuine) | Genuine | Impostor |
|---|---|---|---|---|
| 1 | 0.9 | 10% | 10.0% (4.1 to 18.3%) | 97.2% (95.1 to 98.9%) |
| 1 | 0.95 | 5% | 5.0% (0.7 to 11.3%) | 94.6% (91.4 to 97.5%) |
| 1 | 0.99 | 1% | 2.1% (0.0 to 6.6%) | 60.8% (49.3 to 71.3%) |
| 2 | 0.9 | 10% | 10.0% (3.8 to 18.0%) | 98.8% (97.1 to 99.7%) |
| 2 | 0.95 | 5% | 5.0% (0.8 to 10.5%) | 95.8% (92.8 to 98.2%) |
| 2 | 0.99 | 1% | 2.5% (0.0 to 8.0%) | 76.9% (67.7 to 85.1%) |
| 3 | 0.9 | 10% | 10.3% (2.9 to 19.8%) | 98.8% (97.2 to 99.7%) |
| 3 | 0.95 | 5% | 4.6% (0.0 to 11.8%) | 97.7% (95.5 to 99.3%) |
| 3 | 0.99 | 1% | 1.1% (0.0 to 3.7%) | 90.3% (84.7 to 95.0%) |
| 4 | 0.9 | 10% | 9.8% (0.0 to 21.9%) | 98.7% (97.0 to 99.8%) |
| 4 | 0.95 | 5% | 5.9% (0.0 to 12.8%) | 96.7% (93.5 to 99.1%) |
| 4 | 0.99 | 1% | 2.0% (0.0 to 6.5%) | 89.0% (82.0 to 94.9%) |

Profile typicality, variant cross-match: share above each cut-off (95% CI):

| k | Cut-off | Expected (genuine) | Genuine | Impostor |
|---|---|---|---|---|
| 1 | 0.9 | 10% | 11.8% (0.0 to 23.5%) | 87.4% (81.8 to 92.7%) |
| 1 | 0.95 | 5% | 3.9% (0.0 to 13.3%) | 82.6% (75.8 to 88.8%) |
| 1 | 0.99 | 1% | 3.9% (0.0 to 13.3%) | 82.2% (75.2 to 88.6%) |
| 2 | 0.9 | 10% | 11.8% (0.0 to 26.7%) | 91.3% (86.4 to 95.4%) |
| 2 | 0.95 | 5% | 5.9% (0.0 to 19.6%) | 80.8% (73.2 to 87.5%) |
| 2 | 0.99 | 1% | 5.9% (0.0 to 19.6%) | 75.2% (66.2 to 83.2%) |
| 3 | 0.9 | 10% | 10.0% (0.0 to 25.0%) | 93.3% (88.0 to 97.4%) |
| 3 | 0.95 | 5% | 5.0% (0.0 to 16.7%) | 73.9% (63.3 to 83.3%) |
| 3 | 0.99 | 1% | 5.0% (0.0 to 16.7%) | 73.9% (63.3 to 83.3%) |

## Open points

- **Context references.** On this data the pooled reference beats the two context references, because
  same-map genuine pairs are rare. Whether to keep two references (with more maps) or switch to pooled
  is a product decision, not taken here.
- **Saturation.** Every impostor further than all genuine reference pairs gets typicality 1.0, so the
  top of the scale does not rank impostors. A larger reference set would push the cap further out.
