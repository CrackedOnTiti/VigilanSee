# Learned weights and a fold-fitted threshold, on the 14 dev maps

Reproduce from the repo root (after `experiments/tick_features/run.py`, which builds the cache):

```bash
uv run experiments/learned_weights/run.py        # models, bootstrap, calibration, about 20 s
python3 experiments/learned_weights/tables.py    # the tables below, from the CSVs
```

Same 14 maps (5 dev matches), pairs, folds (5), seed (0) and bootstrap (1000 draws) as
`experiments/tick_features/`. `run.py` here imports that run and repeats its setup in the same order: its
habits,buy and equal-weight rows are identical to `experiments/tick_features/results.csv`. This folder
holds aggregates only: `results.csv`, `transfer_ranks.csv`, `weights.csv`, `thresholds.csv` and
`reliability.csv`.

**Button lag.** These numbers use the current extraction, where FIRE and inspect start one tick late on
the four maps of patches 14141 and 14160. They will be rerun once Keyne's fix for that lag lands.

## Fixed before looking

Written in `run.py`'s docstring and committed before any result was read:

- **Inputs.** The standardised group distances of the tick-features pipeline: habits,buy, jump,
  movement, inspect, pitch. routes is left out: it only exists for two maps with the same map name.
- **Missing distances.** 0 plus one missing indicator per group.
- **Model.** Logistic regression, L2, C = 1.0, no class weights, no search (scikit-learn 1.10.0, which
  takes the strength as `alpha = 1 / C`).
- **Fitting.** One model per pair of folds of the evaluated pairs, fitted only on reference pairs whose
  players are all outside those folds, with the same fold-disjoint habits,buy distances and the same
  standardisation as the pipeline. A test changes every reference pair that touches the held-out folds and
  checks that the held-out scores and thresholds do not move.
- **Sets.** habits,buy; the best set with equal weights; the logistic model on the best-set groups; the
  logistic model on the best-set groups plus pitch.
- **Threshold.** For every set, the 95th percentile of the genuine training pairs' scores, applied
  unchanged to the held-out pairs.
- **Calibration.** Brier score and 10 equal-width probability bins, on held-out pairs.

## Verdict

**Learned weights do not beat equal weights here.** The logistic model on the best-set groups is lower
on all pairs (AUC -0.009) and cross-match (-0.030), with intervals below zero, and level on transfer.

- **Weights.** Every group gets a negative weight in all 60 models of the all-pairs and cross-match tests
  (15 pairs of folds, 2 models, 2 tests; a larger distance lowers the probability), except movement in
  one cross-match model with pitch (+0.13).
  jump weighs most, then habits,buy, inspect and movement. movement is the least stable: -0.60 to -2.05
  across the all-pairs models.
- **Pitch.** The model gives pitch a small weight (-0.21 on all pairs, -0.63 cross-match). With it, the
  model is level with the model without it (AUC 0.978 against 0.978 on all pairs). The weights stop pitch
  from diluting the other groups, but pitch adds nothing.
- **Missing indicators.** In place and tested, but unused: no pair has a missing habits,buy, jump,
  movement, inspect or pitch distance on these 14 maps, so every indicator weight is 0.
- **Fold-fitted threshold.** On all pairs it holds for every set: 5 to 6% real false alarms, and real
  detection close to detect@5% (92% against 94% for the equal-weight best set). On cross-match it holds
  for equal weights (6%) but not for the logistic models (15 and 16% real false alarms). On transfer every
  set has 4% real false alarms, and real detection falls below detect@5% (88% against 98% for the
  equal-weight best set).
- **Calibration.** Brier score 0.032 / 0.049 / 0.023 (all / cross-match / transfer). The probabilities
  are right at the ends (0.0-0.1 and 0.9-1.0) and too high in between: on all pairs, every bin from 0.1
  to 0.9 has a lower observed rate than predicted. Part of this is the sampling: training pairs have 9
  impostors per genuine pair, so the probability is relative to that ratio, not to a real-world one. On
  transfer (26 genuine pairs out of 1390) the gap is larger. As it stands, this probability is not yet a
  usable confidence score.
- **Sample.** 40 players. Cross-match has 10 players with a genuine pair (62 genuine pairs), transfer 4
  players (26 genuine pairs), so their intervals are wide.

## Results

AUC (95% CI):

| Set | all | cross-match | transfer |
|---|---|---|---|
| habits,buy | 0.929 (0.892-0.962) | 0.894 (0.821-0.953) | 0.933 (0.873-0.991) |
| habits,buy + jump + movement + inspect (equal weights) | 0.986 (0.974-0.996) | 0.960 (0.914-0.993) | 0.987 (0.968-1.000) |
| logistic, best-set groups | 0.978 (0.961-0.991) | 0.930 (0.854-0.983) | 0.980 (0.955-1.000) |
| logistic, best set + pitch | 0.978 (0.961-0.991) | 0.933 (0.854-0.986) | 0.981 (0.955-1.000) |

detect@5% (95% CI):

| Set | all | cross-match | transfer |
|---|---|---|---|
| habits,buy | 66% (54 to 83%) | 61% (47 to 83%) | 86% (40 to 96%) |
| habits,buy + jump + movement + inspect (equal weights) | 94% (84 to 98%) | 82% (49 to 98%) | 98% (81 to 100%) |
| logistic, best-set groups | 91% (78 to 97%) | 72% (28 to 94%) | 97% (74 to 100%) |
| logistic, best set + pitch | 91% (77 to 97%) | 65% (25 to 96%) | 97% (73 to 100%) |

Paired difference, logistic minus equal weights (95% CI):

| Set | Metric | all | cross-match | transfer |
|---|---|---|---|---|
| logistic, best-set groups | AUC | -0.009 (-0.014 to -0.004) | -0.030 (-0.062 to -0.007) | -0.007 (-0.017 to +0.000) |
| logistic, best-set groups | detect@5% | -3% (-9 to -1%) | -11% (-25 to -2%) | -1% (-8 to +1%) |
| logistic, best set + pitch | AUC | -0.009 (-0.013 to -0.004) | -0.027 (-0.062 to -0.004) | -0.006 (-0.015 to +0.000) |
| logistic, best set + pitch | detect@5% | -3% (-9 to -1%) | -18% (-28 to +0%) | -1% (-10 to +2%) |

Paired difference, minus habits,buy (95% CI):

| Set | Metric | all | cross-match | transfer |
|---|---|---|---|---|
| habits,buy + jump + movement + inspect (equal weights) | AUC | +0.057 (+0.027 to +0.091) | +0.066 (+0.007 to +0.135) | +0.054 (+0.009 to +0.114) |
| habits,buy + jump + movement + inspect (equal weights) | detect@5% | +28% (+10 to +38%) | +22% (-15 to +39%) | +12% (+4 to +44%) |
| logistic, best-set groups | AUC | +0.049 (+0.021 to +0.082) | +0.036 (-0.036 to +0.107) | +0.047 (+0.009 to +0.103) |
| logistic, best-set groups | detect@5% | +25% (+5 to +35%) | +11% (-38 to +31%) | +11% (+4 to +38%) |
| logistic, best set + pitch | AUC | +0.049 (+0.021 to +0.083) | +0.039 (-0.039 to +0.113) | +0.048 (+0.009 to +0.104) |
| logistic, best set + pitch | detect@5% | +25% (+5 to +35%) | +4% (-40 to +33%) | +11% (+4 to +38%) |

Transfer: mean rank of the true player over the query maps:

| Set | Mean rank | Query maps |
|---|---|---|
| habits,buy | 2.1 | 13 |
| habits,buy + jump + movement + inspect (equal weights) | 1.2 | 13 |
| logistic, best-set groups | 1.2 | 13 |
| logistic, best set + pitch | 1.1 | 13 |

Weights, all test: mean (min to max) over the 15 fold models (standardised inputs; negative = a larger distance lowers the probability):

| Input | logistic, best-set groups | logistic, best set + pitch |
|---|---|---|
| intercept | -5.79 (-7.03 to -4.55) | -5.79 (-7.01 to -4.57) |
| habits,buy | -2.02 (-2.47 to -1.72) | -2.04 (-2.50 to -1.73) |
| jump | -2.47 (-3.34 to -1.66) | -2.46 (-3.34 to -1.64) |
| movement | -1.34 (-2.05 to -0.60) | -1.27 (-2.01 to -0.50) |
| inspect | -1.68 (-2.46 to -1.02) | -1.67 (-2.42 to -1.00) |
| habits,buy missing | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) |
| jump missing | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) |
| movement missing | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) |
| inspect missing | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) |
| pitch |  | -0.21 (-0.35 to -0.05) |
| pitch missing |  | 0.00 (0.00 to 0.00) |

Weights, cross-match test: mean (min to max) over the 15 fold models (standardised inputs; negative = a larger distance lowers the probability):

| Input | logistic, best-set groups | logistic, best set + pitch |
|---|---|---|
| intercept | -4.49 (-5.44 to -3.62) | -4.54 (-5.40 to -3.74) |
| habits,buy | -1.75 (-2.06 to -1.41) | -1.77 (-2.20 to -1.25) |
| jump | -1.99 (-2.46 to -1.46) | -1.98 (-2.45 to -1.39) |
| movement | -0.86 (-2.06 to -0.09) | -0.69 (-1.90 to 0.13) |
| inspect | -1.22 (-2.16 to -0.40) | -1.14 (-2.06 to -0.36) |
| habits,buy missing | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) |
| jump missing | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) |
| movement missing | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) |
| inspect missing | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) |
| pitch |  | -0.63 (-0.83 to -0.27) |
| pitch missing |  | 0.00 (0.00 to 0.00) |

Threshold fitted on training pairs, applied to held-out pairs (95% CI):

| Set | Test | detect@5% (same pairs) | Real false alarms | Real detection |
|---|---|---|---|---|
| habits,buy | all | 66% | 5% (2 to 10%) | 62% (51 to 73%) |
| habits,buy + jump + movement + inspect (equal weights) | all | 94% | 6% (2 to 12%) | 92% (87 to 96%) |
| logistic, best-set groups | all | 91% | 6% (1 to 13%) | 92% (88 to 97%) |
| logistic, best set + pitch | all | 91% | 6% (1 to 13%) | 93% (88 to 96%) |
| habits,buy | cross-match | 61% | 3% (0 to 8%) | 57% (44 to 69%) |
| habits,buy + jump + movement + inspect (equal weights) | cross-match | 82% | 6% (0 to 18%) | 81% (72 to 89%) |
| logistic, best-set groups | cross-match | 72% | 15% (2 to 31%) | 88% (81 to 94%) |
| logistic, best set + pitch | cross-match | 65% | 16% (2 to 35%) | 88% (82 to 93%) |
| habits,buy | transfer | 86% | 4% (0 to 17%) | 61% (37 to 82%) |
| habits,buy + jump + movement + inspect (equal weights) | transfer | 98% | 4% (0 to 17%) | 88% (76 to 97%) |
| logistic, best-set groups | transfer | 97% | 4% (0 to 17%) | 90% (82 to 98%) |
| logistic, best set + pitch | transfer | 97% | 4% (0 to 17%) | 91% (83 to 98%) |

Brier score of the probabilities, held-out pairs (95% CI):

| Model | all | cross-match | transfer |
|---|---|---|---|
| logistic, best-set groups | 0.032 (0.020-0.049) | 0.049 (0.030-0.072) | 0.023 (0.005-0.043) |
| logistic, best set + pitch | 0.032 (0.021-0.049) | 0.046 (0.028-0.068) | 0.023 (0.004-0.045) |

Reliability, logistic, best-set groups: predicted vs observed rate of genuine pairs per probability bin (held-out pairs):

| Bin | all: predicted / observed (pairs) | cross-match: predicted / observed (pairs) | transfer: predicted / observed (pairs) |
|---|---|---|---|
| 0.0-0.1 | 0.01 / 0.01 (1624) | 0.01 / 0.02 (460) | 0.01 / 0.00 (1179) |
| 0.1-0.2 | 0.14 / 0.06 (67) | 0.14 / 0.09 (46) | 0.14 / 0.00 (75) |
| 0.2-0.3 | 0.24 / 0.05 (44) | 0.25 / 0.05 (21) | 0.24 / 0.00 (33) |
| 0.3-0.4 | 0.35 / 0.19 (32) | 0.34 / 0.08 (13) | 0.36 / 0.00 (25) |
| 0.4-0.5 | 0.45 / 0.33 (30) | 0.44 / 0.25 (16) | 0.45 / 0.08 (25) |
| 0.5-0.6 | 0.56 / 0.41 (17) | 0.53 / 0.44 (9) | 0.56 / 0.44 (9) |
| 0.6-0.7 | 0.64 / 0.44 (18) | 0.66 / 0.54 (13) | 0.64 / 0.43 (7) |
| 0.7-0.8 | 0.74 / 0.64 (22) | 0.75 / 0.50 (12) | 0.75 / 0.25 (16) |
| 0.8-0.9 | 0.85 / 0.47 (32) | 0.86 / 0.86 (7) | 0.85 / 0.30 (10) |
| 0.9-1.0 | 0.97 / 0.94 (134) | 0.97 / 0.91 (23) | 0.97 / 0.82 (11) |

The reliability of the model with pitch is in `reliability.csv`; the weights of every fold model,
with its number of training pairs, are in `weights.csv`.

Sample sizes, the same for every set (from `results.csv`):

| Test | Genuine pairs | Impostor pairs | Players with a genuine pair | Players |
|---|---|---|---|---|
| all | 202 | 1818 | 40 | 40 |
| cross-match | 62 | 558 | 10 | 40 |
| transfer | 26 | 1364 | 4 | 40 |
