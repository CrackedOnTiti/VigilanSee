# Per-map normalisation of movement and pitch, on the 14 dev maps

Reproduce from the repo root (after `experiments/tick_features/run.py`, which builds the cache):

```bash
uv run experiments/per_map_norm/run.py   # about 20 s
```

Same 14 maps (5 dev matches), pairs, folds (5), seed (0) and bootstrap (1000 draws) as
`experiments/tick_features/`. `run.py` here imports that run and repeats its setup in the same order: its
30 unnormalised rows are identical to `experiments/tick_features/results.csv`. This folder holds
aggregates only: `results.csv` and `transfer_ranks.csv`.

## V1 rerun: fixed button timing

The rerun of [V1_RERUN.md](../V1_RERUN.md), on the tick tables re-extracted with command buttons and the
command-based habits. Same pairs, folds, seed and bootstrap. `uv run experiments/per_map_norm/run.py --v1`
writes `v1/results.csv` and `v1/transfer_ranks.csv`. Movement and pitch read no button: their rows alone
(current, per map, pooled) are identical to the old ones.

| Test | Set | AUC before | AUC V1 | Change | per map vs pooled before | per map vs pooled V1 |
|---|---|---|---|---|---|---|
| all pairs (40 players) | movement [per map] | 0.7445 (0.7003 to 0.7897) | 0.7445 (0.7003 to 0.7897) | +0.0000 | +0.0626 (+0.0216 to +0.1036) | +0.0626 (+0.0216 to +0.1036) |
| all pairs (40 players) | habits,buy + movement [per map] | 0.8961 (0.8541 to 0.9347) | 0.8937 (0.8510 to 0.9335) | -0.0024 | +0.0338 (+0.0094 to +0.0581) | +0.0331 (+0.0083 to +0.0580) |
| cross-match (10 players) | movement [per map] | 0.7499 (0.6457 to 0.8638) | 0.7499 (0.6457 to 0.8638) | +0.0000 | +0.0934 (+0.0353 to +0.1650) | +0.0934 (+0.0353 to +0.1650) |
| cross-match (10 players) | habits,buy + movement [per map] | 0.8438 (0.7497 to 0.9307) | 0.8418 (0.7450 to 0.9288) | -0.0020 | +0.0437 (+0.0100 to +0.0821) | +0.0450 (+0.0107 to +0.0863) |
| transfer (4 players) | movement [per map] | 0.7328 (0.5067 to 0.9008) | 0.7328 (0.5067 to 0.9008) | +0.0000 | +0.0418 (-0.0492 to +0.1497) | +0.0418 (-0.0492 to +0.1497) |
| transfer (4 players) | habits,buy + movement [per map] | 0.9015 (0.8424 to 0.9907) | 0.9009 (0.8414 to 0.9929) | -0.0006 | +0.0327 (+0.0101 to +0.0544) | +0.0323 (+0.0095 to +0.0534) |

| Test | Set | AUC before | AUC V1 | Change | vs current before | vs current V1 |
|---|---|---|---|---|---|---|
| all pairs (40 players) | habits,buy + jump + movement + inspect [per map] | 0.9800 (0.9672 to 0.9907) | 0.9796 (0.9669 to 0.9903) | -0.0004 | -0.0063 (-0.0198 to +0.0091) | -0.0066 (-0.0203 to +0.0093) |
| cross-match (10 players) | habits,buy + jump + movement + inspect [per map] | 0.9510 (0.9187 to 0.9795) | 0.9502 (0.9168 to 0.9788) | -0.0008 | -0.0091 (-0.0454 to +0.0460) | -0.0092 (-0.0470 to +0.0472) |
| transfer (4 players) | habits,buy + jump + movement + inspect [per map] | 0.9662 (0.9271 to 1.0000) | 0.9666 (0.9281 to 1.0000) | +0.0004 | -0.0209 (-0.0436 to +0.0000) | -0.0207 (-0.0431 to +0.0000) |

- **No conclusion of the verdict changes.** No per-map row is above its current row on any test. The
  per-map reference still helps movement against the pooled control, alone (all pairs, cross-match) and
  added to habits,buy (all three tests), with intervals above zero. Pitch keeps its mixed effect. Mean
  transfer ranks are still worse with the per-map reference for every set.
- **Intervals that change side, none of them used in the verdict.** Added to habits,buy, movement on
  transfer: the paired gain over habits,buy is now above zero (+0.0227, +0.0022 to +0.0760; it reached
  zero before). The pooled tick (all groups) against habits,buy on all pairs now reaches zero (-0.0470,
  -0.0950 to +0.0016; below zero before). The pooled best set against the current one on transfer now
  ends at zero at four decimals (-0.0310, -0.0507 to -0.0000; below zero before).
- **Size of the change.** No AUC row of `v1/results.csv` moves by more than 0.004 (the largest is
  habits,buy + movement [pooled] on cross-match, -0.0033).

**Before the button-timing fix.** Every other number in this summary comes from the old tables, in the
CSVs of this folder.

## Question

Movement transition counts and the pitch histogram depend on the map. Compared across maps without
normalisation, movement may look weaker than it is.

## Method

- **Vectors.** Movement: the 27 x 27 transition counts, as frequencies (counts / total). Pitch: the
  histogram, as frequencies.
- **Per-map reference.** Each observation is z-scored cell by cell against the mean and std of that cell
  over its own map's observations from training players only. Cells with no spread on the map are left
  out. A map with fewer than 2 training observations gives no distance (it never happened here: every set
  scores all 202 / 62 / 26 positive pairs).
- **Distance.** The baseline's form on those z-scores: square root of the mean, over the cells usable on
  both maps, of `min((za - zb)^2 / 2, 9)`.
- **No leak.** As for habits,buy: a pair's references come only from players outside its two players'
  folds, and every standardisation reference pair gets a distance fitted without the evaluated pair's
  folds as well. A test checks that a held-out player's vector does not move the reference.
- **Control (added after the first run).** The per-map rows change two things at once: the reference and
  the distance (z-scores instead of KL for movement and Jensen-Shannon for pitch). The `pooled` rows use
  the same z-score distance with one reference over all maps (training players only). Per map minus pooled
  is the effect of the per-map reference alone.

## Verdict

**Per-map normalisation, as built here, does not beat the current distances.** Movement alone drops from
0.879 to 0.745 AUC on all pairs. No per-map row is above its current row on any test.

- **The distance is the main cost.** With one pooled reference, movement alone falls to 0.682: the
  z-score distance is much weaker than the current KL distance.
- **The per-map reference itself helps movement.** Against the pooled control, movement gains +0.063
  (all pairs) and +0.093 (cross-match), with the interval above zero. Added to habits,buy, the gain is
  above zero on all three tests (+0.034, +0.044, +0.033). So the map does hide part of the movement
  signal, as suspected. On transfer, movement alone gains +0.042, with an interval that reaches below zero.
- **But not enough to catch up.** Even with the per-map reference, every movement set stays at or below
  the current KL version. The best set with it is 0.980 / 0.951 / 0.966 against 0.986 / 0.960 / 0.987,
  with intervals that include zero on all pairs and cross-match.
- **Pitch.** No consistent effect. The per-map reference helps pitch alone on all pairs (+0.033 against
  pooled) and hurts it on transfer (-0.042). Added to habits,buy, it is below pooled on cross-match and
  transfer.
- **Transfers.** Mean ranks get worse with the per-map reference for every set (13 query maps from 4
  players, so this weighs little).
- **Sample.** 40 players. Cross-match has only 10 players with a positive pair (62 positives), so its
  intervals are wide.

A per-map reference applied to the current distances (KL on map-relative profiles) was not tried: it was
not asked for, and choosing it now would mean choosing a method after seeing these results.

## Results

All values from `results.csv`; 95% intervals from the identity bootstrap. "current" is the
tick-features distance with no reference.

AUC (95% CI):

| Feature set | Reference | all | cross-match | transfer |
|---|---|---|---|---|
| habits,buy (baseline) | | 0.929 (0.892-0.962) | 0.894 (0.821-0.953) | 0.933 (0.873-0.991) |
| movement | current (no reference) | 0.879 (0.825-0.924) | 0.843 (0.674-0.955) | 0.875 (0.823-0.958) |
|  | per map | 0.745 (0.700-0.790) | 0.750 (0.646-0.864) | 0.733 (0.507-0.901) |
|  | pooled (control) | 0.682 (0.646-0.727) | 0.656 (0.565-0.755) | 0.691 (0.563-0.822) |
| pitch | current (no reference) | 0.628 (0.569-0.681) | 0.730 (0.634-0.810) | 0.791 (0.668-0.884) |
|  | per map | 0.628 (0.590-0.666) | 0.661 (0.554-0.760) | 0.714 (0.613-0.869) |
|  | pooled (control) | 0.595 (0.544-0.644) | 0.673 (0.556-0.772) | 0.756 (0.659-0.888) |
| habits,buy + movement | current (no reference) | 0.944 (0.908-0.976) | 0.894 (0.777-0.976) | 0.955 (0.924-0.994) |
|  | per map | 0.896 (0.854-0.935) | 0.844 (0.750-0.931) | 0.901 (0.842-0.991) |
|  | pooled (control) | 0.862 (0.821-0.906) | 0.800 (0.711-0.890) | 0.869 (0.813-0.967) |
| habits,buy + pitch | current (no reference) | 0.886 (0.852-0.919) | 0.884 (0.825-0.939) | 0.930 (0.884-0.990) |
|  | per map | 0.852 (0.811-0.893) | 0.791 (0.693-0.887) | 0.866 (0.780-0.979) |
|  | pooled (control) | 0.857 (0.814-0.901) | 0.838 (0.748-0.920) | 0.918 (0.875-0.989) |
| habits,buy + jump + movement | current (no reference) | 0.976 (0.953-0.992) | 0.943 (0.864-0.991) | 0.980 (0.950-1.000) |
|  | per map | 0.964 (0.944-0.981) | 0.938 (0.894-0.978) | 0.961 (0.912-0.999) |
|  | pooled (control) | 0.948 (0.923-0.970) | 0.915 (0.858-0.961) | 0.942 (0.893-0.993) |
| habits,buy + jump + movement + inspect | current (no reference) | 0.986 (0.974-0.996) | 0.960 (0.914-0.993) | 0.987 (0.968-1.000) |
|  | per map | 0.980 (0.967-0.991) | 0.951 (0.919-0.980) | 0.966 (0.927-1.000) |
|  | pooled (control) | 0.969 (0.951-0.983) | 0.937 (0.904-0.970) | 0.956 (0.924-0.999) |
| tick (all groups) | current (no reference) | 0.943 (0.914-0.969) | 0.919 (0.838-0.983) | 0.965 (0.921-1.000) |
|  | per map | 0.885 (0.854-0.922) | 0.841 (0.765-0.917) | 0.835 (0.764-0.998) |
|  | pooled (control) | 0.880 (0.840-0.919) | 0.864 (0.797-0.925) | 0.886 (0.817-0.998) |
| tick without routes | current (no reference) | 0.940 (0.914-0.965) | 0.919 (0.845-0.981) | 0.963 (0.919-0.999) |
|  | per map | 0.876 (0.844-0.914) | 0.840 (0.766-0.920) | 0.828 (0.755-0.996) |
|  | pooled (control) | 0.874 (0.833-0.915) | 0.862 (0.795-0.926) | 0.881 (0.809-0.997) |
| habits,buy + tick | current (no reference) | 0.976 (0.958-0.991) | 0.948 (0.883-0.990) | 0.984 (0.960-1.000) |
|  | per map | 0.958 (0.938-0.977) | 0.904 (0.848-0.955) | 0.927 (0.888-1.000) |
|  | pooled (control) | 0.945 (0.920-0.969) | 0.919 (0.873-0.959) | 0.947 (0.908-1.000) |

detect@5% (95% CI):

| Feature set | Reference | all | cross-match | transfer |
|---|---|---|---|---|
| habits,buy (baseline) | | 66% (54-83%) | 61% (47-83%) | 86% (40-96%) |
| movement | current (no reference) | 44% (14-68%) | 12% (3-85%) | 56% (48-87%) |
|  | per map | 33% (22-44%) | 25% (12-56%) | 32% (9-77%) |
|  | pooled (control) | 19% (14-27%) | 15% (7-41%) | 19% (14-59%) |
| pitch | current (no reference) | 11% (5-18%) | 31% (9-51%) | 46% (31-75%) |
|  | per map | 12% (8-21%) | 11% (6-35%) | 24% (14-68%) |
|  | pooled (control) | 10% (4-16%) | 21% (7-37%) | 33% (25-73%) |
| habits,buy + movement | current (no reference) | 76% (41-88%) | 43% (9-90%) | 90% (45-98%) |
|  | per map | 62% (38-73%) | 44% (24-75%) | 63% (51-97%) |
|  | pooled (control) | 47% (34-58%) | 34% (20-61%) | 42% (28-90%) |
| habits,buy + pitch | current (no reference) | 51% (38-66%) | 52% (33-76%) | 73% (31-97%) |
|  | per map | 37% (27-55%) | 27% (15-58%) | 36% (22-93%) |
|  | pooled (control) | 37% (23-59%) | 26% (18-72%) | 71% (27-96%) |
| habits,buy + jump + movement | current (no reference) | 89% (69-96%) | 69% (25-96%) | 97% (67-100%) |
|  | per map | 82% (74-91%) | 76% (59-92%) | 84% (73-100%) |
|  | pooled (control) | 74% (66-86%) | 68% (48-86%) | 76% (54-97%) |
| habits,buy + jump + movement + inspect | current (no reference) | 94% (84-98%) | 82% (49-98%) | 98% (81-100%) |
|  | per map | 90% (84-95%) | 80% (69-92%) | 89% (81-100%) |
|  | pooled (control) | 82% (75-92%) | 75% (62-87%) | 82% (71-100%) |
| tick (all groups) | current (no reference) | 70% (55-86%) | 59% (20-93%) | 87% (74-100%) |
|  | per map | 52% (42-64%) | 47% (33-64%) | 48% (36-99%) |
|  | pooled (control) | 50% (31-66%) | 60% (34-73%) | 59% (47-99%) |
| tick without routes | current (no reference) | 70% (54-84%) | 59% (27-93%) | 87% (74-100%) |
|  | per map | 51% (41-64%) | 41% (29-66%) | 47% (34-99%) |
|  | pooled (control) | 49% (31-65%) | 50% (34-73%) | 59% (45-99%) |
| habits,buy + tick | current (no reference) | 86% (76-96%) | 74% (37-96%) | 97% (74-100%) |
|  | per map | 80% (72-89%) | 56% (43-83%) | 74% (55-100%) |
|  | pooled (control) | 74% (64-84%) | 68% (55-83%) | 77% (61-100%) |

Paired AUC difference, per map minus current (95% CI):

| Feature set | all | cross-match | transfer |
|---|---|---|---|
| movement | -0.135 (-0.191 to -0.062) | -0.093 (-0.260 to +0.127) | -0.143 (-0.368 to +0.047) |
| pitch | -0.000 (-0.047 to +0.046) | -0.068 (-0.146 to +0.016) | -0.077 (-0.113 to -0.009) |
| habits,buy + movement | -0.048 (-0.086 to -0.005) | -0.050 (-0.157 to +0.085) | -0.053 (-0.100 to -0.000) |
| habits,buy + pitch | -0.034 (-0.069 to +0.006) | -0.092 (-0.145 to -0.037) | -0.064 (-0.133 to -0.005) |
| habits,buy + jump + movement | -0.013 (-0.036 to +0.013) | -0.005 (-0.071 to +0.086) | -0.019 (-0.047 to +0.001) |
| habits,buy + jump + movement + inspect | -0.006 (-0.020 to +0.009) | -0.009 (-0.045 to +0.046) | -0.021 (-0.044 to +0.000) |
| tick (all groups) | -0.057 (-0.090 to -0.019) | -0.077 (-0.156 to +0.014) | -0.130 (-0.175 to -0.001) |
| tick without routes | -0.064 (-0.098 to -0.025) | -0.079 (-0.159 to +0.022) | -0.135 (-0.181 to -0.001) |
| habits,buy + tick | -0.018 (-0.039 to +0.003) | -0.044 (-0.096 to +0.026) | -0.057 (-0.090 to +0.000) |

Paired AUC difference, per map minus pooled (95% CI):

| Feature set | all | cross-match | transfer |
|---|---|---|---|
| movement | +0.063 (+0.022 to +0.104) | +0.093 (+0.035 to +0.165) | +0.042 (-0.049 to +0.150) |
| pitch | +0.033 (+0.002 to +0.064) | -0.011 (-0.070 to +0.051) | -0.042 (-0.088 to -0.009) |
| habits,buy + movement | +0.034 (+0.009 to +0.058) | +0.044 (+0.010 to +0.082) | +0.033 (+0.010 to +0.054) |
| habits,buy + pitch | -0.005 (-0.031 to +0.023) | -0.046 (-0.085 to -0.008) | -0.051 (-0.112 to -0.004) |
| habits,buy + jump + movement | +0.015 (+0.003 to +0.031) | +0.023 (+0.007 to +0.042) | +0.019 (+0.004 to +0.031) |
| habits,buy + jump + movement + inspect | +0.011 (+0.003 to +0.022) | +0.014 (-0.003 to +0.031) | +0.010 (-0.006 to +0.020) |
| tick (all groups) | +0.006 (-0.021 to +0.037) | -0.022 (-0.071 to +0.025) | -0.051 (-0.089 to +0.001) |
| tick without routes | +0.002 (-0.025 to +0.035) | -0.022 (-0.068 to +0.025) | -0.053 (-0.091 to +0.000) |
| habits,buy + tick | +0.012 (-0.004 to +0.033) | -0.015 (-0.045 to +0.011) | -0.020 (-0.051 to +0.012) |

Transfer mean rank (13 query maps):

| Feature set | current | per map | pooled |
|---|---|---|---|
| habits,buy (baseline) | 2.1 | | |
| movement | 3.1 (13) | 6.6 (13) | 6.4 (13) |
| pitch | 4.2 (13) | 4.8 (13) | 3.8 (13) |
| habits,buy + movement | 1.5 (13) | 2.5 (13) | 1.6 (13) |
| habits,buy + pitch | 1.4 (13) | 2.4 (13) | 1.3 (13) |
| habits,buy + jump + movement | 1.2 (13) | 1.7 (13) | 1.3 (13) |
| habits,buy + jump + movement + inspect | 1.2 (13) | 1.5 (13) | 1.2 (13) |
| tick (all groups) | 1.2 (13) | 2.7 (13) | 1.6 (13) |
| tick without routes | 1.2 (13) | 2.8 (13) | 1.8 (13) |
| habits,buy + tick | 1.1 (13) | 1.5 (13) | 1.2 (13) |

Sample sizes, the same for every set (from `results.csv`):

| Test | Positive pairs | Negative pairs | Players with a positive | Players |
|---|---|---|---|---|
| all | 202 | 1818 | 40 | 40 |
| cross-match | 62 | 558 | 10 | 40 |
| transfer | 26 | 1364 | 4 | 40 |
