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
- **Movement.** Adding it gives no established gain: the interval reaches zero on every test.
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
