# Learned weights and a fold-fitted threshold, on the 14 dev maps

Reproduce from the repo root (after `experiments/tick_features/run.py`, which builds the cache):

```bash
uv run experiments/learned_weights/run.py        # models, bootstrap, calibration, about 20 s
uv run experiments/learned_weights/run.py --prior-correction   # the corrected run, *_prior.csv
python3 experiments/learned_weights/tables.py    # the tables below, from the CSVs
```

Same 14 maps (5 dev matches), pairs, folds (5), seed (0) and bootstrap (1000 draws) as
`experiments/tick_features/`. `run.py` here imports that run and repeats its setup in the same order: its
habits,buy and equal-weight rows are identical to `experiments/tick_features/results.csv`. This folder
holds aggregates only: `results.csv`, `transfer_ranks.csv`, `weights.csv`, `thresholds.csv` and
`reliability.csv`.

**Button lag.** These numbers use the current extraction, where FIRE and inspect start one tick late on
the four maps of patches 14141 and 14160. They will be rerun once Keyne's fix for that lag lands.

## V1 rerun: fixed button timing

The rerun of [V1_RERUN.md](../V1_RERUN.md), on the tick tables re-extracted with command buttons and the
command-based habits. It lifts the button-lag caveat below. Same pairs, folds, seed and 1,000 bootstrap
draws. `run.py --v1` and `run.py --v1 --prior-correction` write the same file names in `v1/`;
`python3 experiments/learned_weights/tables.py --v1` prints the tables of this summary from them. The
tables here use the corrected run (`v1/results_prior.csv`, `v1/thresholds_prior.csv`).

| Test | Set | AUC before | AUC V1 | Change | vs equal weights before | vs equal weights V1 |
|---|---|---|---|---|---|---|
| all pairs (40 players) | logistic, best-set groups | 0.9803 (0.9644 to 0.9928) | 0.9801 (0.9639 to 0.9930) | -0.0002 | -0.0061 (-0.0106 to -0.0020) | -0.0061 (-0.0106 to -0.0021) |
| all pairs (40 players) | logistic, best set + pitch | 0.9804 (0.9651 to 0.9929) | 0.9803 (0.9647 to 0.9930) | -0.0001 | -0.0060 (-0.0101 to -0.0021) | -0.0059 (-0.0100 to -0.0022) |
| cross-match (10 players) | logistic, best-set groups | 0.9372 (0.8656 to 0.9868) | 0.9370 (0.8657 to 0.9861) | -0.0002 | -0.0229 (-0.0504 to -0.0026) | -0.0224 (-0.0495 to -0.0030) |
| cross-match (10 players) | logistic, best set + pitch | 0.9391 (0.8666 to 0.9887) | 0.9385 (0.8662 to 0.9882) | -0.0006 | -0.0209 (-0.0493 to -0.0000) | -0.0210 (-0.0497 to -0.0011) |
| transfer (4 players) | logistic, best-set groups | 0.9831 (0.9605 to 1.0000) | 0.9834 (0.9610 to 1.0000) | +0.0003 | -0.0040 (-0.0114 to +0.0000) | -0.0039 (-0.0121 to +0.0000) |
| transfer (4 players) | logistic, best set + pitch | 0.9834 (0.9602 to 1.0000) | 0.9840 (0.9617 to 1.0000) | +0.0006 | -0.0037 (-0.0104 to +0.0000) | -0.0033 (-0.0102 to +0.0002) |

| Test | Model | False alarms before | False alarms V1 | Detection before | Detection V1 | Brier before | Brier V1 |
|---|---|---|---|---|---|---|---|
| all pairs | habits,buy + jump + movement + inspect (equal weights) | 6.4% | 6.4% | 91.9% | 91.9% |  |  |
| all pairs | logistic, best-set groups | 6.4% | 6.4% | 92.3% | 92.8% | 0.0277 | 0.0275 |
| all pairs | logistic, best set + pitch | 6.4% | 6.4% | 92.7% | 92.9% | 0.0278 | 0.0276 |
| cross-match | habits,buy + jump + movement + inspect (equal weights) | 6.5% | 6.5% | 81.2% | 79.4% |  |  |
| cross-match | logistic, best-set groups | 14.5% | 12.9% | 88.0% | 86.7% | 0.0424 | 0.0423 |
| cross-match | logistic, best set + pitch | 14.5% | 14.5% | 88.0% | 86.6% | 0.0401 | 0.0402 |
| transfer | habits,buy + jump + movement + inspect (equal weights) | 3.9% | 3.9% | 88.2% | 87.7% |  |  |
| transfer | logistic, best-set groups | 3.9% | 3.9% | 90.0% | 90.6% | 0.0164 | 0.0163 |
| transfer | logistic, best set + pitch | 3.9% | 3.9% | 90.8% | 91.3% | 0.0159 | 0.0158 |

- **The conclusion stands.** Learned weights still do not beat equal weights. The logistic model on the
  best-set groups is lower on all pairs (-0.0061) and cross-match (-0.0224), with intervals below zero,
  and lower on transfer (-0.0039), with an interval that reaches zero.
- **Pitch on cross-match.** With the fixed buttons, the model with pitch is below equal weights with an
  interval below zero (-0.0210, -0.0497 to -0.0011). Before the fix the interval reached zero. On
  transfer its interval now crosses zero (upper limit +0.0002); before it ended at zero.
- **detect@5% on all pairs.** Both logistic models are now below equal weights with intervals below zero
  (-0.0231, -0.0741 to -0.0016; with pitch -0.0226, -0.0654 to -0.0011). Before the fix both reached zero.
- **Fold-fitted threshold.** The cross-match logistic models still miss the 5% target (12.9% and 14.5%
  real false alarms).
- **Calibration.** The Brier score of the corrected run is still lower than the uncorrected one on all
  three tests (`v1/thresholds.csv` against `v1/thresholds_prior.csv`). Between 0.1 and 0.9 the
  corrected probabilities are above the observed rate in 7 of 8 bins on all pairs (best-set groups,
  `v1/reliability_prior.csv`), not 8 of 8 as before, and 7 of 8 on transfer as before. They are still
  not a usable confidence score.
- **Weights.** No weight changes sign. Movement is still the only positive group weight, in one
  cross-match model (+0.11, `v1/weights.csv`).

**Before the button-timing fix.** Every other number in this summary comes from the old tables, in the
CSVs of this folder.

## Correction of 2026-12-23: one prior per model

Thanks to Keyne, who found this bias and showed it with a no-signal check.

**What was wrong.** Each logistic model is fitted on the reference pairs outside its own pair of folds.
A genuine pair leaves one fold out of training; many impostor pairs leave two out. So the share of
genuine pairs in training differs from model to model, and so does each model's intercept. The scores of
all models were then pooled into one ranking, where those intercepts move pairs up or down even when the
weights carry nothing. With random distances (the test below), the pooled uncorrected scores rank
genuine pairs well below chance instead of at 0.5.

**What changed.** `run.py --prior-correction` scores each pair with its model's genuine-class logit minus
that model's training log odds, log(n_genuine / n_impostor). The models are fitted exactly as before.
Same pairs, folds, seed and 1,000 bootstrap draws as the published run. The choices were committed before
the run (`run.py` docstring). The default run still writes the published CSVs byte for byte. The
corrected run writes `results_prior.csv`, `thresholds_prior.csv`, `reliability_prior.csv`,
`weights_prior.csv` and `transfer_ranks_prior.csv`.

**No-signal test.** `tests/test_prior_correction.py`: 40 synthetic players with 4 maps each, pairs and
folds by the same rules, every distance random. Over 20 seeds the pooled AUC must be within 0.03 of 0.5
with the correction and below 0.45 without it. It passes in about 20 s.

**New conclusion: learned weights still do not beat equal weights.** The correction closes part of the
gap, but the logistic model on the best-set groups stays lower on all pairs (-0.006) and cross-match
(-0.023), with intervals below zero. On transfer (4 players) it is also lower (-0.004), with an interval
that reaches zero. Issue #41's conclusion stands, now on a fair comparison.

| Test | Model | AUC uncorrected | AUC corrected | vs equal weights, uncorrected | vs equal weights, corrected |
|---|---|---|---|---|---|
| all pairs | equal-weight best set | 0.986 (0.974-0.996) | same | | |
| all pairs | logistic, best-set groups | 0.978 (0.961-0.991) | 0.980 (0.964-0.993) | -0.009 (-0.014 to -0.004) | -0.006 (-0.011 to -0.002) |
| all pairs | logistic, best set + pitch | 0.978 (0.961-0.991) | 0.980 (0.965-0.993) | -0.009 (-0.013 to -0.004) | -0.006 (-0.010 to -0.002) |
| cross-match | equal-weight best set | 0.960 (0.914-0.993) | same | | |
| cross-match | logistic, best-set groups | 0.930 (0.854-0.983) | 0.937 (0.866-0.987) | -0.030 (-0.062 to -0.007) | -0.023 (-0.050 to -0.003) |
| cross-match | logistic, best set + pitch | 0.933 (0.854-0.986) | 0.939 (0.867-0.989) | -0.027 (-0.062 to -0.004) | -0.021 (-0.049 to 0.000) |
| transfer (4 players) | equal-weight best set | 0.987 (0.968-1.000) | same | | |
| transfer (4 players) | logistic, best-set groups | 0.980 (0.955-1.000) | 0.983 (0.961-1.000) | -0.007 (-0.017 to 0.000) | -0.004 (-0.011 to 0.000) |
| transfer (4 players) | logistic, best set + pitch | 0.981 (0.955-1.000) | 0.983 (0.960-1.000) | -0.006 (-0.015 to 0.000) | -0.004 (-0.010 to 0.000) |

The equal-weight and habits,buy rows are identical in both runs. With pitch, the cross-match interval now
reaches zero (upper limit 0.000 at three decimals).

**What depends on it.**

- **Weights.** Unchanged. `weights_prior.csv` has the same weights and intercepts as `weights.csv` for
  all 84 models, plus each model's training log odds (-2.09 to -1.52) and corrected intercept.
- **Fold-fitted threshold.** Within one model the correction is one constant shift of the logit, so the
  order of the pairs does not change. The threshold is an interpolated percentile, and the interpolation
  differs slightly between the probability and the logit scale, so a few pairs near it can flip. False
  alarms and detection are unchanged at the precision shown, except the cross-match model with pitch (16%
  to 15% false alarms). The cross-match logistic models still miss the 5% target.
- **Calibration.** For the corrected run every model's probability is put on one common prior, the log
  odds of the test's whole reference pair set. The Brier score improves on all three tests. The
  probabilities are still too high between 0.1 and 0.9, by less: on all pairs, every bin from 0.1 to 0.9
  is still above its observed rate (8 of 8, best-set groups), but the gaps shrink. On transfer it is
  still too high in 7 of 8 bins. The probability is still not a usable confidence score.

| Test | Model | False alarms, uncorrected | False alarms, corrected | Detection, uncorrected | Detection, corrected | Brier, uncorrected | Brier, corrected |
|---|---|---|---|---|---|---|---|
| all pairs | logistic, best-set groups | 6% (1-13%) | 6% (1-13%) | 92% (88-97%) | 92% (88-97%) | 0.032 (0.020-0.049) | 0.028 (0.018-0.041) |
| all pairs | logistic, best set + pitch | 6% (1-13%) | 6% (1-13%) | 93% (88-96%) | 93% (88-96%) | 0.032 (0.021-0.049) | 0.028 (0.018-0.042) |
| cross-match | logistic, best-set groups | 15% (2-31%) | 15% (2-31%) | 88% (81-94%) | 88% (81-94%) | 0.049 (0.030-0.072) | 0.042 (0.025-0.062) |
| cross-match | logistic, best set + pitch | 16% (2-35%) | 15% (0-33%) | 88% (82-93%) | 88% (81-93%) | 0.046 (0.028-0.068) | 0.040 (0.024-0.060) |
| transfer (4 players) | logistic, best-set groups | 4% (0-17%) | 4% (0-17%) | 90% (82-98%) | 90% (82-98%) | 0.023 (0.005-0.043) | 0.016 (0.003-0.030) |
| transfer (4 players) | logistic, best set + pitch | 4% (0-17%) | 4% (0-17%) | 91% (83-98%) | 91% (83-98%) | 0.023 (0.004-0.045) | 0.016 (0.002-0.031) |

Reliability, logistic model on the best-set groups, all pairs:

| Probability bin | Pairs, uncorrected | Predicted | Observed | Pairs, corrected | Predicted | Observed |
|---|---|---|---|---|---|---|
| 0.0-0.1 | 1624 | 0.009 | 0.006 | 1665 | 0.007 | 0.006 |
| 0.1-0.2 | 67 | 0.143 | 0.060 | 66 | 0.146 | 0.076 |
| 0.2-0.3 | 44 | 0.244 | 0.045 | 40 | 0.253 | 0.125 |
| 0.3-0.4 | 32 | 0.348 | 0.188 | 23 | 0.356 | 0.304 |
| 0.4-0.5 | 30 | 0.449 | 0.333 | 16 | 0.442 | 0.438 |
| 0.5-0.6 | 17 | 0.560 | 0.412 | 21 | 0.548 | 0.524 |
| 0.6-0.7 | 18 | 0.636 | 0.444 | 15 | 0.647 | 0.600 |
| 0.7-0.8 | 22 | 0.743 | 0.636 | 25 | 0.750 | 0.560 |
| 0.8-0.9 | 32 | 0.848 | 0.469 | 25 | 0.851 | 0.520 |
| 0.9-1.0 | 134 | 0.973 | 0.940 | 124 | 0.972 | 0.976 |

- **Not affected.** The equal-weight results do not use the logistic models (their rows are identical
  above). The typicality score (`experiments/typicality/`) imports only `fold_frames` and `weights_of`
  from this file, neither of which changed. Neither is rerun.

**Button lag.** All numbers above use the current extraction and will be rerun after the button timing
fix (#166).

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

## Verdict (superseded on 2026-12-23)

The logistic numbers in this section and in "Results" below are from the uncorrected pooling and are
superseded by the correction at the top. They are kept for the record. The habits,buy and equal-weight
numbers are unchanged.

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

## Results (logistic rows superseded on 2026-12-23)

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
