# Behaviour only: identification without the config-driven groups, on the 14 dev maps

Reproduce from the repo root (after `experiments/tick_features/run.py`, which builds the cache):

```bash
uv run experiments/behaviour_only/inspect_lag.py   # inspect and fire vs their command bits, about 2 min
uv run experiments/behaviour_only/run.py           # feature sets, bootstrap, about 15 s
```

Same 14 maps (5 dev matches), pairs, folds (5), seed (0) and bootstrap (1000 draws) as
`experiments/tick_features/`. `run.py` here imports that run and repeats its setup in the same order: its
baseline and best-set rows are identical to `experiments/tick_features/results.csv`. This folder holds
aggregates only: `results.csv`, `transfer_ranks.csv` and `inspect_lag.csv`.

## V1 rerun: fixed button timing

The rerun of [V1_RERUN.md](../V1_RERUN.md), on the tick tables re-extracted with command buttons and the
command-based habits. Same pairs, folds, seed and bootstrap. `uv run experiments/behaviour_only/run.py --v1`
writes `v1/results.csv`, `v1/transfer_ranks.csv` and `v1/paired_inspect.csv`. `inspect_lag.py` reads
the demos, not the tick tables: rerun as a check, it wrote the same `inspect_lag.csv` byte for byte.

| Test | Set | AUC before | AUC V1 | Change | vs habits,buy before | vs habits,buy V1 |
|---|---|---|---|---|---|---|
| all pairs (40 players) | habits + movement + inspect | 0.9466 (0.9178 to 0.9736) | 0.9462 (0.9177 to 0.9736) | -0.0004 | +0.0174 (-0.0121 to +0.0470) | +0.0195 (-0.0097 to +0.0490) |
| cross-match (10 players) | habits + movement + inspect | 0.8765 (0.7882 to 0.9595) | 0.8730 (0.7843 to 0.9538) | -0.0035 | -0.0174 (-0.0998 to +0.0534) | -0.0179 (-0.0985 to +0.0535) |
| transfer (4 players) | habits + movement + inspect | 0.9267 (0.8620 to 0.9982) | 0.9282 (0.8642 to 0.9986) | +0.0015 | -0.0063 (-0.0453 to +0.0720) | -0.0043 (-0.0428 to +0.0710) |

| Test | Set | AUC before | AUC V1 | Change | vs best set before | vs best set V1 |
|---|---|---|---|---|---|---|
| all pairs (40 players) | habits + movement + inspect | 0.9466 (0.9178 to 0.9736) | 0.9462 (0.9177 to 0.9736) | -0.0004 | -0.0398 (-0.0603 to -0.0205) | -0.0400 (-0.0598 to -0.0208) |
| cross-match (10 players) | habits + movement + inspect | 0.8765 (0.7882 to 0.9595) | 0.8730 (0.7843 to 0.9538) | -0.0035 | -0.0836 (-0.1376 to -0.0280) | -0.0864 (-0.1408 to -0.0328) |
| transfer (4 players) | habits + movement + inspect | 0.9267 (0.8620 to 0.9982) | 0.9282 (0.8642 to 0.9986) | +0.0015 | -0.0604 (-0.1283 to -0.0010) | -0.0591 (-0.1268 to -0.0011) |

- **No conclusion changes.** Behaviour only stays level with habits,buy (every interval includes zero)
  and below the best set (every interval below zero). habits without buy stays below habits,buy on all
  pairs and cross-match, with intervals below zero. With pitch and routes, AUC is still lower on all pairs
  and higher on cross-match and transfer.
- **Size of the change.** No AUC row of `v1/results.csv` moves by more than 0.009 (the largest is habits
  alone on cross-match, -0.0088). No paired interval of `v1/paired_inspect.csv` changes side.

**Before the button-timing fix.** Every other number in this summary comes from the old tables, in the
CSVs of this folder.

## Why

jump (scroll wheel or spacebar) and buy partly come from key bindings and game config. Someone playing on
another person's account with the same config inherits them. For account sharing, the honest number
leaves them out. `GROUP_KIND` in `experiments/tick_features/run.py` now labels every group:

- **config:** buy, jump.
- **behaviour:** habits, movement, inspect, pitch, routes.

habits,buy was one distance. Here habits gets its own, fitted the same way (training folds only) on the
`habits.*` columns.

## Verdict

**Behaviour only (habits + movement + inspect) is level with the habits,buy baseline and clearly below
the full best set.** Against the baseline, the paired intervals include zero on all three tests. Against
habits,buy + jump + movement + inspect, AUC is lower on all three tests and every interval is below zero.

- **Cost of leaving config out.** AUC -0.040 (all pairs), -0.084 (cross-match), -0.060 (transfer) against
  the best set. detect@5% drops by 16, 31 and 22 points.
- **buy alone matters.** habits without buy is below habits,buy on all pairs and cross-match (AUC -0.068
  and -0.091, intervals below zero).
- **pitch and routes.** Both exist in the current code, so they were included as a separate set. They
  give no clear gain: with them, AUC is lower on all pairs (0.928 against 0.947) and slightly higher on
  cross-match (0.883 against 0.876) and transfer (0.932 against 0.927). No paired difference between these
  two sets was computed. routes is only defined for two maps with the same map name.
- **Without inspect** (habits + movement), AUC is lower than with it on all three tests (0.910, 0.844,
  0.917 against 0.947, 0.876, 0.927). The paired difference (with minus without inspect, same pairs and
  draws, `paired_inspect.csv`) is established on all pairs only: +0.037 (+0.018 to +0.060). On
  cross-match (+0.033, -0.010 to +0.086) and transfer (+0.010, -0.010 to +0.058) the interval reaches
  zero. detect@5% on transfer is the exception (80% against 76%).
- **Transfers.** The behaviour sets keep the true player near the top: mean rank 1.3 for habits +
  movement + inspect and 1.0 with pitch and routes, against 2.1 (baseline) and 1.2 (best set). This is 13
  query maps from 4 players, so it weighs little against the AUC rows.
- **Sample.** 40 players. Cross-match has only 10 players with a positive pair (62 positives), so its
  intervals are wide.

## Inspect signal lag

Keyne found that on the older patches the FIRE prop starts one tick after its command bit
(`usercmd_buttonstate_1`). `inspect_lag.py` checks INSPECT (bit 35) the same way on all 14 maps, with FIRE
(bit 0) as a control. Offsets are named tick minus command tick, over every rising edge of the prop.

| Patch | Maps | INSPECT one tick late | FIRE one tick late |
|---|---|---|---|
| 14141 | IEM Rio, 2 maps | 62 of 3587 (2%) | 3270 of 3344 (98%) |
| 14160 | PGL Astana, 2 maps | 2921 of 2921 (100%) | 4435 of 4435 (100%) |
| 14172, 14174, 14178 | the other 10 maps | 0 | 0 |

**Inspect has the same lag on the two patch 14160 maps.** On 14141 it is almost always aligned. No rising
edge is unmatched within 3 ticks, and no other offset appears except one FIRE edge on 14141. A one-tick
shift moves the first-inspect delay by one tick and leaves the intervals between inspects unchanged. It
was not corrected here: every behaviour set was run with and without inspect instead.

## Results

Reference sets first. All values from `results.csv`; 95% intervals from the identity bootstrap.

AUC (95% CI):

| Feature set | Kind | all | cross-match | transfer |
|---|---|---|---|---|
| habits,buy (baseline) | config + behaviour | 0.929 (0.892-0.962) | 0.894 (0.821-0.953) | 0.933 (0.873-0.991) |
| habits,buy + jump + movement + inspect (best) | config + behaviour | 0.986 (0.974-0.996) | 0.960 (0.914-0.993) | 0.987 (0.968-1.000) |
| habits | behaviour | 0.861 (0.814-0.906) | 0.803 (0.690-0.904) | 0.865 (0.720-0.968) |
| habits + movement + inspect | behaviour | 0.947 (0.918-0.974) | 0.876 (0.788-0.960) | 0.927 (0.862-0.998) |
| habits + movement | behaviour | 0.910 (0.869-0.945) | 0.844 (0.719-0.945) | 0.917 (0.847-0.983) |
| habits + movement + inspect + pitch + routes | behaviour | 0.928 (0.896-0.961) | 0.883 (0.794-0.961) | 0.932 (0.898-1.000) |
| habits + movement + pitch + routes | behaviour | 0.890 (0.841-0.931) | 0.861 (0.735-0.952) | 0.928 (0.895-0.995) |

detect@5% (95% CI):

| Feature set | all | cross-match | transfer |
|---|---|---|---|
| habits,buy (baseline) | 66% (54-83%) | 61% (47-83%) | 86% (40-96%) |
| habits,buy + jump + movement + inspect (best) | 94% (84-98%) | 82% (49-98%) | 98% (81-100%) |
| habits | 50% (36-62%) | 43% (28-67%) | 57% (42-91%) |
| habits + movement + inspect | 78% (52-87%) | 51% (16-85%) | 76% (64-99%) |
| habits + movement | 62% (22-75%) | 19% (6-77%) | 80% (53-95%) |
| habits + movement + inspect + pitch + routes | 60% (46-79%) | 56% (12-81%) | 70% (60-100%) |
| habits + movement + pitch + routes | 45% (23-71%) | 29% (3-79%) | 72% (47-99%) |

Paired AUC difference of each behaviour set (95% CI, same bootstrap draws):

| Feature set | vs baseline: all | cross-match | transfer | vs best: all | cross-match | transfer |
|---|---|---|---|---|---|---|
| habits | -0.068 (-0.095 to -0.040) | -0.091 (-0.153 to -0.035) | -0.068 (-0.162 to +0.008) | -0.125 (-0.169 to -0.084) | -0.157 (-0.272 to -0.061) | -0.122 (-0.274 to -0.029) |
| habits + movement + inspect | +0.017 (-0.012 to +0.047) | -0.017 (-0.100 to +0.053) | -0.006 (-0.045 to +0.072) | -0.040 (-0.060 to -0.020) | -0.084 (-0.138 to -0.028) | -0.060 (-0.128 to -0.001) |
| habits + movement | -0.019 (-0.059 to +0.015) | -0.050 (-0.159 to +0.028) | -0.016 (-0.050 to +0.027) | -0.077 (-0.107 to -0.049) | -0.116 (-0.202 to -0.040) | -0.070 (-0.145 to -0.017) |
| habits + movement + inspect + pitch + routes | -0.001 (-0.041 to +0.040) | -0.010 (-0.106 to +0.067) | -0.001 (-0.020 to +0.078) | -0.058 (-0.083 to -0.033) | -0.077 (-0.127 to -0.028) | -0.055 (-0.091 to -0.000) |
| habits + movement + pitch + routes | -0.039 (-0.093 to +0.010) | -0.033 (-0.153 to +0.053) | -0.005 (-0.019 to +0.051) | -0.097 (-0.135 to -0.061) | -0.099 (-0.182 to -0.033) | -0.059 (-0.090 to -0.005) |

The detect@5% differences are in `results.csv` (`d_detect*` against the baseline, `vs_best_detect*`
against the best set).

Transfer ranks (mean rank of the true player per query map, median 34 candidates, from
`transfer_ranks.csv`):

| Feature set | Brollan | Jimpphat | MartinezSa | xfl0ud | Mean |
|---|---|---|---|---|---|
| habits,buy (baseline) | 1.0 | 2.3 | 1.0 | 3.5 | 2.1 |
| habits,buy + jump + movement + inspect (best) | 1.0 | 1.7 | 1.0 | 1.0 | 1.2 |
| habits | 2.0 | 3.7 | 1.0 | 8.5 | 4.2 |
| habits + movement + inspect | 1.0 | 1.0 | 1.0 | 2.0 | 1.3 |
| habits + movement | 1.3 | 2.7 | 1.0 | 3.2 | 2.2 |
| habits + movement + inspect + pitch + routes | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| habits + movement + pitch + routes | 1.0 | 2.0 | 1.3 | 1.2 | 1.4 |

Sample sizes (from `results.csv`):

| Test | Positive pairs | Negative pairs | Players with a positive | Players |
|---|---|---|---|---|
| all | 202 | 1818 | 40 | 40 |
| cross-match | 62 | 558 | 10 | 40 |
| transfer | 26 | 1364 | 4 | 40 |
