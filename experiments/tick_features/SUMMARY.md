# Do the tick-level features improve identification? First comparison on 14 maps

Reproduce from the repo root (data/ticks/ extracted with `ml/ticks/extract_ticks.py` first):

```bash
uv run experiments/tick_features/fingerprints.py   # habits,buy baseline, about 1 minute
uv run experiments/tick_features/run.py            # pairs, distances, bootstrap, about 45 s
```

All seeds are fixed (seed 0, 5 player folds, 1000 bootstrap draws). Per-pair data and per-map vectors stay
in `data/tick_features/` (ignored); this folder holds aggregates only: `results.csv` (every feature set x
test, with paired differences against the baseline) and `transfer_ranks.csv` (rank of the true player per
transfer query map).

## V1 rerun: fixed button timing

The rerun of [V1_RERUN.md](../V1_RERUN.md): the 14 tick tables re-extracted with the held keys from the
command bits, and habits,buy recomputed with `fingerprints.py --command-buttons`. Same pairs, folds, seed
and 1,000 bootstrap draws. Only the four maps of patches 14141 and 14160 changed: their button columns and
their inspect and jump events ([v1_tick_tables.csv](../v1_tick_tables.csv)). The AUC and detect@5% of pitch,
movement and routes alone are identical to the old ones.

```bash
uv run experiments/tick_features/fingerprints.py data/demos --out data/v1/fingerprints --command-buttons
uv run experiments/tick_features/run.py --ticks data/v1/ticks --fingerprints data/v1/fingerprints \
  --cache data/v1/tick_features --out experiments/tick_features/v1
uv run experiments/tick_features/robustness.py --v1
uv run experiments/tick_features/scalar.py --v1
```

Files: `v1/results.csv`, `v1/transfer_ranks.csv`, `v1/results_match_ci.csv`, `v1/results_seeds.csv` and
`v1/results_scalar.csv`. AUC with its 95% interval, and the paired difference against habits,buy:

| Test | Set | AUC before | AUC V1 | Change | vs habits,buy before | vs habits,buy V1 |
|---|---|---|---|---|---|---|
| all pairs (40 players) | habits,buy | 0.9292 (0.8916 to 0.9620) | 0.9267 (0.8899 to 0.9610) | -0.0025 |  |  |
| all pairs (40 players) | habits,buy + jump | 0.9769 (0.9642 to 0.9877) | 0.9758 (0.9628 to 0.9866) | -0.0011 | +0.0477 (+0.0231 to +0.0766) | +0.0490 (+0.0233 to +0.0781) |
| all pairs (40 players) | habits,buy + movement | 0.9437 (0.9084 to 0.9757) | 0.9432 (0.9075 to 0.9754) | -0.0005 | +0.0145 (-0.0216 to +0.0448) | +0.0164 (-0.0198 to +0.0477) |
| all pairs (40 players) | habits,buy + jump + movement + inspect | 0.9864 (0.9741 to 0.9958) | 0.9862 (0.9738 to 0.9958) | -0.0002 | +0.0572 (+0.0273 to +0.0914) | +0.0595 (+0.0292 to +0.0942) |
| cross-match (10 players) | habits,buy | 0.8939 (0.8205 to 0.9531) | 0.8909 (0.8165 to 0.9540) | -0.0030 |  |  |
| cross-match (10 players) | habits,buy + jump | 0.9595 (0.9279 to 0.9822) | 0.9578 (0.9263 to 0.9819) | -0.0017 | +0.0656 (+0.0199 to +0.1210) | +0.0669 (+0.0222 to +0.1225) |
| cross-match (10 players) | habits,buy + movement | 0.8941 (0.7773 to 0.9759) | 0.8924 (0.7760 to 0.9751) | -0.0017 | +0.0002 (-0.1065 to +0.0803) | +0.0015 (-0.1046 to +0.0814) |
| cross-match (10 players) | habits,buy + jump + movement + inspect | 0.9601 (0.9138 to 0.9927) | 0.9594 (0.9125 to 0.9930) | -0.0007 | +0.0662 (+0.0069 to +0.1349) | +0.0685 (+0.0090 to +0.1376) |
| transfer (4 players) | habits,buy | 0.9330 (0.8726 to 0.9913) | 0.9325 (0.8727 to 0.9911) | -0.0005 |  |  |
| transfer (4 players) | habits,buy + jump | 0.9727 (0.9338 to 1.0000) | 0.9724 (0.9336 to 1.0000) | -0.0003 | +0.0396 (+0.0084 to +0.0816) | +0.0398 (+0.0088 to +0.0829) |
| transfer (4 players) | habits,buy + movement | 0.9549 (0.9243 to 0.9935) | 0.9552 (0.9241 to 0.9954) | +0.0003 | +0.0219 (-0.0003 to +0.0763) | +0.0227 (+0.0022 to +0.0760) |
| transfer (4 players) | habits,buy + jump + movement + inspect | 0.9871 (0.9680 to 1.0000) | 0.9873 (0.9683 to 1.0000) | +0.0002 | +0.0541 (+0.0087 to +0.1142) | +0.0548 (+0.0089 to +0.1133) |

| Test | Set | DETECT before | DETECT V1 | Change |
|---|---|---|---|---|
| all pairs (40 players) | habits,buy + jump + movement + inspect | 0.9417 (0.8413 to 0.9818) | 0.9422 (0.8360 to 0.9843) | +0.0005 |
| cross-match (10 players) | habits,buy + jump + movement + inspect | 0.8244 (0.4852 to 0.9792) | 0.8244 (0.4726 to 0.9793) | +0.0000 |
| transfer (4 players) | habits,buy + jump + movement + inspect | 0.9795 (0.8134 to 1.0000) | 0.9795 (0.8142 to 1.0000) | +0.0000 |

- **Size of the change.** No AUC row of `v1/results.csv` moves by more than 0.009 (the largest is the
  habits,buy same-map control on cross-match, -0.0086).
- **One conclusion changes.** Adding movement to habits,buy on transfer (4 players) now has a paired
  interval above zero (+0.0227, +0.0022 to +0.0760). Before the fix it reached zero (-0.0003). The
  movement point of the verdict is updated.
- **detect@5% on all pairs.** The gains of habits,buy + inspect (+0.1276, +0.0083 to +0.2250) and of
  habits,buy + jump + movement (+0.2272, +0.0010 to +0.3598) now have intervals above zero. Before the
  fix both reached below zero.
- **Scalar features.** No paired interval of `v1/results_scalar.csv` changes side.

**Before the button-timing fix.** Every other number in this summary comes from the old tables, in the
CSVs of this folder.

## Verdict

**On the cross-match test, the one closest to how the product will compare games, adding jump to
habits,buy raises AUC from 0.894 to 0.959 (+0.066, paired interval +0.020 to +0.121). The all-pairs
test is an upper bound: 140 of its 202 genuine pairs come from the same match. No tick group beats
habits,buy on its own, and pitch and routes don't help.**

- **Comparisons run.** 15 feature sets plus 2 same-map control rows, on 3 tests: 51 AUC rows and 42
  paired differences against the baseline, all on the same 14 maps. No correction was made for the
  number of comparisons: at 95%, about 2 of 42 intervals can exclude zero by chance alone. Later
  experiments on the same 14 maps (behaviour-only, per-map normalisation, learned weights, typicality)
  add more comparisons.
- **Jump is mostly a key-binding habit.** It mainly tells scroll-wheel jumpers from spacebar jumpers, a
  setting in the player's config, like the buy binds. It is strong against ban evasion but says little
  about play itself (see Reading, point 4).
- **What carries the gain.** habits,buy + jump: AUC +0.066 (cross-match), +0.048 (all pairs, upper
  bound), +0.040 (transfer, 4 players). detect@5% goes up 9 to 23 points.
- **Inspect.** It adds a smaller gain on top: +0.028 on all pairs, with the interval above zero. On
  cross-match and transfer (4 players) its interval reaches zero.
- **Movement.** Adding it gives no established gain on all pairs and cross-match: the interval reaches
  zero. On transfer (4 players) the V1 interval is above zero (+0.002 to +0.076). Before the
  button-timing fix it reached zero on every test.
- **Pitch and routes.** Pitch alone is weak (0.63 to 0.79), and adding it to the baseline lowers AUC on
  all pairs (-0.043, interval below zero). Routes can only be scored on same-map pairs, and there are
  only 9 positive same-map pairs here, so they can't be judged.
- **Best set.** habits,buy + jump, plus movement and inspect, whose gains are not established: AUC
  0.960 (cross-match), 0.986 (all pairs, upper bound) and 0.987 (transfer, 4 players), against the
  baseline's 0.894 / 0.929 / 0.933. detect@5% is 82% / 94% / 98% against 61% / 66% / 86%. On
  cross-match, habits,buy + jump alone is level with it (0.959).
- **Transfers (4 players, 13 query maps).** The mean rank of the true player among 34 candidates goes
  from 2.1 (baseline) to 1.2. The true player ranks first for every query map except one of Jimpphat's
  (third).
- **Tick groups alone, combined.** They are level with the baseline (AUC +0.013, interval -0.025 to
  +0.056). The value is in the combination: the tick groups carry information habits,buy doesn't.

- **Intervals and folds.** A match-level bootstrap (5 matches redrawn) gives intervals of about the same
  width as the player-level ones, not wider; with 5 matches it is coarse too, and 10% of its draws have
  no cross-match or transfer pair left. Redrawing the folds with 5 other seeds moves AUC by about
  0.015 at most (see "Robustness" below). Neither changes a reading.
- **Simpler jump and inspect lose.** A scroll share for jump and two inspect scalars (share of rounds
  with an inspect, median first-inspect delay) score below the current versions on every test, alone
  and in the sets; the paired intervals are below zero on all pairs and reach zero on cross-match and
  transfer. The current vectors stay (see "Scalar jump and inspect" below).

## Robustness: match-level intervals and fold seeds

From `robustness.py` (`results_match_ci.csv`, `results_seeds.csv`), with every choice fixed in its
docstring before the run. Numbers use the current extraction and will be rerun once the button-lag fix
lands.

Match-level bootstrap: the 5 matches redrawn with replacement, 2,000 draws. A pair weighs by its match,
or by both matches when it spans two. The player-level intervals are those of `results.csv`.

| Test | Feature set | AUC (player-level 95% CI) | AUC match-level 95% CI | detect@5% (player-level) | detect@5% match-level | Draws with a value |
|---|---|---|---|---|---|---|
| cross-match | habits,buy | 0.894 (0.821-0.953) | 0.874-0.964 | 61% (47-83%) | 56-91% | 90% |
| cross-match | habits,buy + jump + movement + inspect | 0.960 (0.914-0.993) | 0.931-1.000 | 82% (49-98%) | 56-100% | 90% |
| all (upper bound) | habits,buy | 0.929 (0.892-0.962) | 0.913-0.949 | 66% (54-83%) | 58-82% | 100% |
| all (upper bound) | habits,buy + jump + movement + inspect | 0.986 (0.974-0.996) | 0.972-0.997 | 94% (84-98%) | 86-99% | 100% |
| transfer (4 players) | habits,buy | 0.933 (0.873-0.991) | 0.849-0.986 | 86% (40-96%) | 34-95% | 90% |
| transfer (4 players) | habits,buy + jump + movement + inspect | 0.987 (0.968-1.000) | 0.959-1.000 | 98% (81-100%) | 81-100% | 90% |

- The match-level intervals are not wider than the player-level ones on all pairs and cross-match, and
  only somewhat wider on transfer. With 5 matches there are only 126 distinct draws, so this interval is
  coarse as well; it does not show that the player-level intervals are wide enough.
- On cross-match and transfer, 10% of the draws leave no genuine pair, because those pairs need two
  given matches. The interval is taken over the other 90%.

Fold seeds: the fold assignment redrawn with seeds 1 to 5 (seed 0 is the published one), with the
habits,buy distances and the standardisation refitted. Pairs and bootstrap draws are unchanged.

| Test | Feature set | seed 0 | seed 1 | seed 2 | seed 3 | seed 4 | seed 5 | Range (min to max) |
|---|---|---|---|---|---|---|---|---|
| cross-match | habits,buy | 0.894 | 0.901 | 0.898 | 0.890 | 0.905 | 0.897 | 0.890 to 0.905 |
| cross-match | habits,buy + jump + movement + inspect | 0.960 | 0.963 | 0.962 | 0.950 | 0.963 | 0.960 | 0.950 to 0.963 |
| all (upper bound) | habits,buy | 0.929 | 0.929 | 0.930 | 0.923 | 0.933 | 0.928 | 0.923 to 0.933 |
| all (upper bound) | habits,buy + jump + movement + inspect | 0.986 | 0.985 | 0.985 | 0.982 | 0.987 | 0.985 | 0.982 to 0.987 |
| transfer (4 players) | habits,buy | 0.933 | 0.927 | 0.925 | 0.932 | 0.935 | 0.932 | 0.925 to 0.935 |
| transfer (4 players) | habits,buy + jump + movement + inspect | 0.987 | 0.987 | 0.988 | 0.986 | 0.987 | 0.986 | 0.986 to 0.988 |

The spread over seeds (about 0.015 AUC at most) is small next to the bootstrap intervals.

## Scalar jump and inspect

From `scalar.py` (`results_scalar.csv`), with every choice fixed in its docstring before the run.
jump (scalar): scroll jumps / (scroll jumps + spacebar jumps) per player-map, absolute difference.
inspect (scalar): share of live rounds with at least one inspect, and median delay from freeze end to
the first inspect, each z-scored with the fold rule of habits,buy, summed absolute differences. The rows
of the current versions are those of `results.csv`. Numbers use the current extraction and will be
rerun once the button-lag fix lands.

| Test | Feature set | AUC (95% CI) | detect@5% (95% CI) | Scalar minus current, AUC (95% CI) |
|---|---|---|---|---|
| cross-match | jump | 0.894 (0.829-0.948) | 71% (61-85%) |  |
| cross-match | jump (scalar) | 0.842 (0.761-0.915) | 58% (45-81%) | -0.052 (-0.139 to +0.039) |
| cross-match | inspect | 0.782 (0.682-0.898) | 27% (16-63%) |  |
| cross-match | inspect (scalar) | 0.656 (0.535-0.786) | 13% (5-45%) | -0.121 (-0.256 to +0.001) |
| cross-match | habits,buy + jump | 0.960 (0.928-0.982) | 84% (74-94%) |  |
| cross-match | habits,buy + jump (scalar) | 0.940 (0.893-0.976) | 76% (64-93%) | -0.019 (-0.048 to +0.006) |
| cross-match | habits,buy + jump + movement + inspect | 0.960 (0.914-0.993) | 82% (49-98%) |  |
| cross-match | habits,buy + jump (scalar) + movement + inspect (scalar) | 0.927 (0.843-0.989) | 66% (31-94%) | -0.033 (-0.079 to +0.004) |
| all (upper bound) | jump | 0.917 (0.869-0.953) | 80% (71-87%) |  |
| all (upper bound) | jump (scalar) | 0.839 (0.795-0.875) | 56% (45-67%) | -0.077 (-0.142 to -0.022) |
| all (upper bound) | inspect | 0.836 (0.782-0.893) | 38% (23-56%) |  |
| all (upper bound) | inspect (scalar) | 0.681 (0.622-0.743) | 23% (13-35%) | -0.149 (-0.234 to -0.075) |
| all (upper bound) | habits,buy + jump | 0.977 (0.964-0.988) | 88% (83-95%) |  |
| all (upper bound) | habits,buy + jump (scalar) | 0.966 (0.941-0.983) | 85% (75-93%) | -0.011 (-0.029 to +0.004) |
| all (upper bound) | habits,buy + jump + movement + inspect | 0.986 (0.974-0.996) | 94% (84-98%) |  |
| all (upper bound) | habits,buy + jump (scalar) + movement + inspect (scalar) | 0.967 (0.938-0.987) | 84% (62-94%) | -0.020 (-0.039 to -0.007) |
| transfer (4 players) | jump | 0.885 (0.716-0.993) | 68% (53-98%) |  |
| transfer (4 players) | jump (scalar) | 0.779 (0.730-0.867) | 51% (43-77%) | -0.107 (-0.177 to +0.070) |
| transfer (4 players) | inspect | 0.772 (0.632-0.948) | 43% (26-87%) |  |
| transfer (4 players) | inspect (scalar) | 0.682 (0.445-0.881) | 24% (13-78%) | -0.086 (-0.237 to +0.052) |
| transfer (4 players) | habits,buy + jump | 0.973 (0.934-1.000) | 95% (67-100%) |  |
| transfer (4 players) | habits,buy + jump (scalar) | 0.969 (0.940-0.995) | 92% (65-98%) | -0.004 (-0.020 to +0.012) |
| transfer (4 players) | habits,buy + jump + movement + inspect | 0.987 (0.968-1.000) | 98% (81-100%) |  |
| transfer (4 players) | habits,buy + jump (scalar) + movement + inspect (scalar) | 0.976 (0.958-0.997) | 92% (83-99%) | -0.011 (-0.032 to +0.010) |

- **Jump.** The scroll share alone is below the current jump vector on every test (-0.052 cross-match,
  -0.077 all pairs, -0.107 transfer with 4 players). Only the all-pairs interval is below zero. The
  burst lengths and the spacebar count add identity beyond the share.
- **Inspect.** The two scalars are below the current histograms (-0.121 cross-match, -0.149 all pairs,
  -0.086 transfer with 4 players). Only the all-pairs interval is below zero; the cross-match one just
  reaches it (+0.001). The current distance does track how active a player is, but
  that activity, and the shape of the histograms, identify players better than these two values.
- **In the sets.** Replacing both in the best set lowers AUC by 0.033 (cross-match), 0.020 (all pairs)
  and 0.011 (transfer), with the interval below zero on all pairs only. The current versions stay.
- 2 of the 140 player-maps have no live-phase inspect, so their delay is missing, and their pairs drop
  the inspect term.

## Correction: fold-disjoint reference distances (2026-12-17)

Keyne found a leak in the standardisation (comment on PR #93). The habits,buy distance of each
reference pair was fitted on every fold except that pair's own two. When those reference distances
standardised a pair from folds a and b, folds a and b were therefore inside the mean and std. On
synthetic data, changing one map of an unrelated player in the evaluated pair's fold moved the combined
habits,buy + jump score from 0.4647 to 0.5818, while the raw baseline stayed the same.

The fix fits each reference pair's habits,buy distance without the evaluated pair's folds as well
(`held_out` columns in `run.py`), and a test now checks that such a change leaves the score unchanged.
The same 14 maps, seeds and pairs were rerun. Before fixing, the old code reproduced the published
`results.csv` and `transfer_ranks.csv` byte for byte on the re-extracted maps.

**What did not change:** the raw baseline, every tick group alone, the tick-only combinations and the
same-map rows (the leak only touched the habits,buy term of a standardised combination). The tick
vectors are identical too: the second fix (a player missing from a round's first live tick no longer
stops the map) doesn't occur on these 14 maps.

**What changed:** every set combining habits,buy with tick groups. AUC drops by 0.001 to 0.014.

**Does the verdict hold?** Yes. Jump still beats the baseline on all three tests with the paired
interval above zero, and habits,buy + jump + movement + inspect is still the best set. Three readings
change: inspect's gain is now established on all pairs only (no longer on transfer), movement has no
established gain left (its transfer interval now reaches zero), and pitch now lowers the baseline on all
pairs (interval below zero). The best set's mean transfer rank goes from 1.1 to 1.2: Jimpphat's nuke
query drops from second to third.

AUC (95% CI):

| Feature set | all: before | all: after | cross-match: before | cross-match: after | transfer (4 players): before | transfer (4 players): after |
|---|---|---|---|---|---|---|
| habits,buy + all tick groups | 0.978 (0.961-0.992) | 0.976 (0.958-0.991) | 0.953 (0.892-0.992) | 0.948 (0.883-0.990) | 0.985 (0.962-1.000) | 0.984 (0.960-1.000) |
| habits,buy + pitch | 0.898 (0.867-0.930) | 0.886 (0.852-0.919) | 0.898 (0.843-0.949) | 0.884 (0.825-0.939) | 0.940 (0.893-0.994) | 0.930 (0.884-0.990) |
| habits,buy + inspect | 0.963 (0.934-0.984) | 0.958 (0.928-0.981) | 0.918 (0.853-0.975) | 0.905 (0.836-0.967) | 0.957 (0.917-0.999) | 0.944 (0.891-0.999) |
| habits,buy + jump | 0.981 (0.969-0.991) | 0.977 (0.964-0.988) | 0.966 (0.940-0.987) | 0.959 (0.928-0.982) | 0.976 (0.942-1.000) | 0.973 (0.934-1.000) |
| habits,buy + movement | 0.948 (0.913-0.979) | 0.944 (0.908-0.976) | 0.901 (0.785-0.979) | 0.894 (0.777-0.976) | 0.960 (0.930-0.995) | 0.955 (0.924-0.994) |
| habits,buy + jump + movement | 0.978 (0.956-0.993) | 0.976 (0.953-0.992) | 0.946 (0.870-0.992) | 0.943 (0.864-0.991) | 0.982 (0.955-1.000) | 0.980 (0.950-0.999) |
| habits,buy + jump + movement + inspect | 0.988 (0.976-0.996) | 0.986 (0.974-0.996) | 0.964 (0.921-0.994) | 0.960 (0.914-0.993) | 0.988 (0.970-1.000) | 0.987 (0.968-1.000) |

detect@5% (95% CI):

| Feature set | all: before | all: after | cross-match: before | cross-match: after | transfer (4 players): before | transfer (4 players): after |
|---|---|---|---|---|---|---|
| habits,buy + all tick groups | 86% (76-97%) | 86% (76-96%) | 76% (39-97%) | 74% (37-96%) | 97% (75-100%) | 97% (74-100%) |
| habits,buy + pitch | 55% (42-70%) | 51% (38-66%) | 54% (35-82%) | 52% (33-76%) | 79% (34-98%) | 73% (31-97%) |
| habits,buy + inspect | 84% (67-92%) | 79% (64-91%) | 66% (37-90%) | 57% (35-87%) | 80% (69-99%) | 75% (64-99%) |
| habits,buy + jump | 91% (86-96%) | 88% (83-95%) | 85% (76-96%) | 84% (74-94%) | 96% (69-100%) | 95% (67-100%) |
| habits,buy + movement | 77% (44-89%) | 76% (41-88%) | 44% (10-92%) | 43% (9-90%) | 91% (49-98%) | 90% (45-98%) |
| habits,buy + jump + movement | 91% (71-96%) | 89% (69-96%) | 71% (28-97%) | 69% (25-96%) | 97% (69-100%) | 97% (67-100%) |
| habits,buy + jump + movement + inspect | 95% (85-99%) | 94% (84-98%) | 83% (50-99%) | 82% (49-98%) | 98% (81-100%) | 98% (81-100%) |

Paired AUC difference against the baseline (95% CI):

| Added to habits,buy | all: before | all: after | cross-match: before | cross-match: after | transfer (4 players): before | transfer (4 players): after |
|---|---|---|---|---|---|---|
| all tick groups | +0.049 (+0.017 to +0.085) | +0.047 (+0.014 to +0.084) | +0.059 (-0.009 to +0.132) | +0.054 (-0.017 to +0.129) | +0.052 (+0.009 to +0.118) | +0.051 (+0.009 to +0.116) |
| pitch | -0.031 (-0.068 to +0.003) | -0.043 (-0.083 to -0.007) | +0.004 (-0.040 to +0.050) | -0.010 (-0.057 to +0.036) | +0.007 (-0.023 to +0.057) | -0.003 (-0.030 to +0.042) |
| inspect | +0.033 (+0.015 to +0.053) | +0.028 (+0.010 to +0.048) | +0.024 (-0.013 to +0.077) | +0.011 (-0.030 to +0.063) | +0.024 (+0.006 to +0.068) | +0.011 (-0.010 to +0.056) |
| jump | +0.051 (+0.026 to +0.081) | +0.048 (+0.023 to +0.077) | +0.072 (+0.028 to +0.129) | +0.066 (+0.020 to +0.121) | +0.043 (+0.009 to +0.087) | +0.040 (+0.008 to +0.082) |
| movement | +0.019 (-0.017 to +0.049) | +0.015 (-0.022 to +0.045) | +0.007 (-0.100 to +0.087) | +0.000 (-0.107 to +0.080) | +0.027 (+0.003 to +0.086) | +0.022 (-0.000 to +0.076) |
| jump + movement | +0.049 (+0.016 to +0.087) | +0.047 (+0.014 to +0.086) | +0.053 (-0.024 to +0.130) | +0.049 (-0.032 to +0.128) | +0.048 (+0.008 to +0.110) | +0.047 (+0.008 to +0.109) |
| jump + movement + inspect | +0.058 (+0.028 to +0.092) | +0.057 (+0.027 to +0.091) | +0.071 (+0.014 to +0.137) | +0.066 (+0.007 to +0.135) | +0.055 (+0.009 to +0.116) | +0.054 (+0.009 to +0.114) |

Transfer ranks, mean over each player's query maps (one value when unchanged):

| Feature set | Brollan | Jimpphat | MartinezSa | xfl0ud | mean rank |
|---|---|---|---|---|---|
| habits,buy + all tick groups | 1.0 | 1.3 | 1.0 | 1.0 | 1.1 |
| habits,buy + pitch | 1.0 | 2.0 | 1.0 | 1.0 to 1.5 | 1.2 to 1.4 |
| habits,buy + inspect | 1.0 | 1.7 | 1.0 | 2.5 to 2.8 | 1.6 to 1.7 |
| habits,buy + jump | 1.0 | 1.7 to 2.3 | 1.0 | 1.8 | 1.4 to 1.5 |
| habits,buy + movement | 1.0 | 2.0 | 1.0 | 1.2 to 1.8 | 1.3 to 1.5 |
| habits,buy + jump + movement | 1.0 | 2.0 | 1.0 | 1.0 | 1.2 |
| habits,buy + jump + movement + inspect | 1.0 | 1.3 to 1.7 | 1.0 | 1.0 | 1.1 to 1.2 |

## Setup

- **Observations.** 140 player-maps: 14 maps, 40 players. Maps per player: 2 (10 players), 3 (11),
  4 (9), 5 (9), 6 (1).
- **Baseline (step 1).** habits,buy recomputed from the demos with the pinned demoparser2 0.42.2 and
  Aymeric's `ml/vectors/habits.py` and `ml/vectors/buy.py`, unchanged. `ml/vectors/__init__.py` doesn't
  exist on this branch, so `fingerprints.py` builds the `{habits, buy}` registry itself. The roster is
  fixed for this experiment only: players never alive are dropped (2 coaches on the IEM Beijing maps),
  and players who disconnect after the last round are kept (7 player-maps on BLAST that the old roster
  lost). Every map has 10 players, 5 per team.
- **Tick vectors (step 2)**, per player and map, from `ml/ticks/features.py`:

  | Group | Vector | Pair distance |
  |---|---|---|
  | pitch | pitch histogram while moving (live, alive, speed >= 20) | Jensen-Shannon |
  | inspect | first-inspect delay histogram, interval histogram, rounds without inspect | Jensen-Shannon |
  | jump | scroll-burst length histogram (`btn_scroll_jump`), spacebar presses (`btn_jump`) | Jensen-Shannon |
  | movement | 27 x 27 movement transition counts | symmetrised weighted row KL (`transition_divergence`, alpha 0.5) |
  | routes | opening routes per side, templates by average linkage at 250 units | median nearest-template distance, both ways, mean over sides; same map name only |

- **Baseline distance.** The `zhang.pair_distance` of `feature/benchmark`: z-scores and pooled
  within-player variance, gap capped at 9.
- **Combinations.** Each group's distance is standardised (mean and std), and the set's distance is the
  mean of its available groups. This is the sum of standardised distances divided by the number of
  groups present, which only differs from the plain sum when routes are missing.
- **Fitting.** Nothing is trained beyond standardisation, and all fitting is identity-disjoint. Players
  are split into 5 folds. For a pair, the baseline's z-scores and pooled variance, and every group's
  standardisation, come only from players outside the folds of the pair's two players. That includes
  the reference distances the standardisation is measured on: for a pair from folds a and b, a
  reference pair from folds c and d gets its habits,buy distance fitted on the folds outside
  {a, b, c, d}. The first version of this file missed that last step (see the correction below).
- **Copied from `feature/benchmark`.** That branch isn't merged. I copied the minimum: the `Ranked`
  metric class from `ml/metrics.py` and the identity-bootstrap weighting of `ml/zhang.py measure()`. A
  positive pair weighs as often as its player is drawn, a negative as often as both players are, and
  negatives are rescaled to the sample's ratio. This branch's `ml/metrics.py` has no pair bootstrap.

## Tests (the same pairs for every feature set)

| Test | Positives | Negatives | Players with a positive |
|---|---|---|---|
| all: Zhang Test A style, every same-player pair, 9 negatives each, 25% of them same-demo | 202 | 1818 | 40 |
| cross-match: same, but every pair spans two matches (no same-day pairs) | 62 | 558 | 10 |
| transfer: a transfer player's maps after the move against his maps before (positives) and every other player's maps outside the query's match (negatives) | 26 | 1364 | 4 |

The transfer test covers Brollan, Jimpphat, MartinezSa and xfl0ud, with 13 query maps. kyxsan is not
usable: the only extracted match with him is after his move. In the "all" test, 140 of the 202
positives come from the same match (same day).

## Results

AUC (95% CI) and detect@5% (95% CI). Mean rank = rank of the true player among 34 candidates (median),
averaged over the 13 transfer query maps (1 = best; chance would be about 17).

| Feature set | all: AUC | all: detect@5% | cross-match: AUC | cross-match: detect@5% | transfer (4 players): AUC | transfer (4 players): detect@5% | transfer (4 players): mean rank |
|---|---|---|---|---|---|---|---|
| **habits,buy (baseline)** | 0.929 (0.892-0.962) | 66% (54-83%) | 0.894 (0.821-0.953) | 61% (47-83%) | 0.933 (0.873-0.991) | 86% (40-96%) | 2.1 |
| pitch | 0.628 (0.569-0.681) | 11% (5-18%) | 0.730 (0.634-0.810) | 31% (9-51%) | 0.791 (0.668-0.884) | 46% (31-75%) | 4.2 |
| inspect | 0.836 (0.782-0.893) | 38% (23-56%) | 0.782 (0.682-0.898) | 27% (16-63%) | 0.772 (0.632-0.948) | 43% (26-87%) | 5.8 |
| jump | 0.917 (0.869-0.953) | 80% (71-87%) | 0.894 (0.829-0.948) | 71% (61-85%) | 0.885 (0.715-0.993) | 68% (53-98%) | 4.3 |
| movement | 0.879 (0.825-0.924) | 44% (14-68%) | 0.843 (0.674-0.955) | 12% (3-85%) | 0.875 (0.822-0.958) | 56% (48-87%) | 3.1 |
| routes (same-map pairs only) | 0.685 (0.491-0.846) | 14% (3-73%) | 0.670 (0.423-0.869) | 19% (2-78%) | 0.789 (0.656-0.988) | 72% (62-99%) | 2.0 (of 16) |
| tick, all groups | 0.942 (0.914-0.969) | 70% (55-86%) | 0.919 (0.838-0.983) | 59% (20-93%) | 0.965 (0.921-1.000) | 87% (74-100%) | 1.2 |
| habits,buy + all tick groups | 0.976 (0.958-0.991) | 86% (76-96%) | 0.948 (0.883-0.990) | 74% (37-96%) | 0.984 (0.960-1.000) | 97% (74-100%) | 1.1 |
| habits,buy + pitch | 0.886 (0.852-0.919) | 51% (38-66%) | 0.884 (0.825-0.939) | 52% (33-76%) | 0.930 (0.884-0.990) | 73% (31-97%) | 1.4 |
| habits,buy + inspect | 0.958 (0.928-0.981) | 79% (64-91%) | 0.905 (0.836-0.967) | 57% (35-87%) | 0.944 (0.891-0.999) | 75% (64-99%) | 1.7 |
| **habits,buy + jump** | 0.977 (0.964-0.988) | 88% (83-95%) | 0.959 (0.928-0.982) | 84% (74-94%) | 0.973 (0.934-1.000) | 95% (67-100%) | 1.5 |
| habits,buy + movement | 0.944 (0.908-0.976) | 76% (41-88%) | 0.894 (0.777-0.976) | 43% (9-90%) | 0.955 (0.924-0.994) | 90% (45-98%) | 1.5 |
| habits,buy + jump + movement | 0.976 (0.953-0.992) | 89% (69-96%) | 0.943 (0.864-0.991) | 69% (25-96%) | 0.980 (0.950-0.999) | 97% (67-100%) | 1.2 |
| **habits,buy + jump + movement + inspect** | 0.986 (0.974-0.996) | 94% (84-98%) | 0.960 (0.914-0.993) | 82% (49-98%) | 0.987 (0.968-1.000) | 98% (81-100%) | 1.2 |

For the routes row: the baseline on the same same-map pairs scores AUC 0.851 / 0.882 / 0.960.

Paired difference against the baseline (same pairs, same bootstrap draws), AUC with 95% CI:

| Added to habits,buy | all | cross-match | transfer (4 players) |
|---|---|---|---|
| jump | +0.048 (+0.023 to +0.077) | +0.066 (+0.020 to +0.121) | +0.040 (+0.008 to +0.082) |
| inspect | +0.028 (+0.010 to +0.048) | +0.011 (-0.030 to +0.063) | +0.011 (-0.010 to +0.056) |
| movement | +0.015 (-0.022 to +0.045) | +0.000 (-0.107 to +0.080) | +0.022 (-0.000 to +0.076) |
| pitch | -0.043 (-0.083 to -0.007) | -0.010 (-0.057 to +0.036) | -0.003 (-0.030 to +0.042) |
| jump + movement + inspect | +0.057 (+0.027 to +0.091) | +0.066 (+0.007 to +0.135) | +0.054 (+0.009 to +0.114) |
| all tick groups | +0.047 (+0.014 to +0.084) | +0.054 (-0.017 to +0.129) | +0.051 (+0.009 to +0.116) |
| tick groups alone (no habits,buy) | +0.013 (-0.025 to +0.056) | +0.025 (-0.065 to +0.121) | +0.032 (-0.009 to +0.109) |

Transfer ranks per player, mean over that player's query maps:

| Feature set | Brollan (3 maps) | Jimpphat (3) | MartinezSa (3) | xfl0ud (4) |
|---|---|---|---|---|
| habits,buy | 1.0 | 2.3 | 1.0 | 3.5 |
| habits,buy + jump | 1.0 | 2.3 | 1.0 | 1.8 |
| habits,buy + jump + movement + inspect | 1.0 | 1.7 | 1.0 | 1.0 |

## Reading

1. **Something beats the baseline:** adding the jump group to habits,buy improves AUC on every test,
   with the paired interval above zero: +0.05 on all pairs, +0.07 across matches, +0.04 on transfers (4 players).
2. **The gain comes from jump, then inspect** (established on all pairs only); movement adds nothing
   established. Pitch lowers the baseline on all pairs, and routes can't be assessed on 14 maps. No
   tick group beats habits,buy alone.
3. **On transfers (4 players),** the true player goes from a mean rank of 2.1 to 1.2 of 34. The baseline already
   ranks Brollan and MartinezSa first; the gain is on Jimpphat (2.3 to 1.7) and xfl0ud (3.5 to 1.0).
4. **The jump group is partly a bind.** Scroll vs spacebar jumping depends on a key binding stored in
   the account's config, like the buy binds (`ml/vectors/buy.py`). That makes it strong for ban evasion
   (the person brings their config), but a friend playing on someone's account with that config would
   inherit part of it. It should be reported apart from pure behaviour, as buy is.

## Caveats

- **Small sample.** 14 maps, 40 players (not ~50), 5 matches. The intervals are wide: detect@5%
  intervals span 20 to 60 points, and transfer AUC intervals reach 1.000. The transfer test rests on
  4 players and 13 query maps; treat the ranks as anecdotes.
- **Same-day pairs.** In "all", 140 of 202 positives are same-day (same match). The cross-match test
  removes them, but its positives come from only 10 players: the Aurora and HEROIC cores, plus the
  transfer players.
- **Map confounding.** Pitch, movement and routes depend on the map. Positives and negatives don't have
  the same map mix (25% of negatives are same-demo, hence same map), which works against map-dependent
  groups. No per-map normalisation was tried.
- **Routes.** Only 9 same-map positive pairs exist (dust2 and inferno across matches), so their row is
  not informative. The earlier exploratory look also suggested routes are team-driven.
- **Defaults untuned.** Distances and thresholds (JS, alpha 0.5, 250-unit templates, 2 deg pitch bins)
  are defaults, and nothing was tuned on these pairs. Combinations weigh every group equally.
- **Pro players only.** Pro players' habits at one patch range (14141 to 14178).

## Adding the winning groups to `ml/benchmark.py` (after the full dataset is extracted)

1. **Extract ticks for every demo** with `ml/ticks/extract_ticks.py`: about 45 s and about 25 MB per
   map. Better, write only the per-map count vectors (jump, inspect, movement: about 800 numbers per
   player-map) to `data/tick_features/vectors/<match>__<demo>.parquet` and skip keeping the tick tables.
2. **Fix the roster in `ml/common.py`** (drop never-alive players, keep early leavers) and regenerate
   `data/fingerprints/` with the pinned demoparser2. Otherwise baseline rows and tick rows don't line
   up, and the baseline stays distorted.
3. **Give the benchmark a non-column feature type.** The tick groups are count distributions with their
   own distance, not z-scored columns. Pair rows (Zhang Test A) need an extra per-pair distance term,
   standardised inside `zhang.fit_fold` on training identities, as done here. Profile rows (lomo,
   chrono, xteam, Zhang Test B) need profiles as summed counts over the profile's maps (counts add),
   shrunk toward the global profile with `features.shrink_counts`, and a query-to-profile distance
   (JS, `transition_divergence`). In the `own` score, the term could be scaled by the player's own
   spread of that distance and capped like `GAP_CAP`.
4. **Report jump with the bind-driven features** (next to buy) and keep a behaviour-only row without it.
5. **Re-check on the full set** before deciding on movement and pitch. Per-map normalisation for the
   map-dependent groups and routes (only with many same-map pairs) are the open questions.
