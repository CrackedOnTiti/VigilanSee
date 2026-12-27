# Mouse sensitivity from raw mouse input, on the 14 dev maps

Reproduce from the repo root (after `experiments/tick_features/run.py`, which builds its cache):

```bash
uv run experiments/mouse_sensitivity/extract.py     # mouse fields of the 14 maps into data/, a few minutes
uv run experiments/mouse_sensitivity/run.py         # estimates, stability, identity test, about 9 min
uv run experiments/mouse_sensitivity/breakdown.py   # stability by match (added after the results)
```

Same 14 maps (5 dev matches), 140 observations, pairs, seed-0 folds and 1,000 player bootstrap draws as
`experiments/tick_features/`. The method and every choice are in the docstrings of `sensitivity.py` and
`run.py`, committed before the full run. `breakdown.py` was added after the results and says so. The
best-set rows of `results.csv` are identical to `experiments/tick_features/results.csv`, and a second
run of `run.py` wrote the same CSVs byte for byte.

**Button lag.** These numbers use the current extraction, where FIRE starts one tick late on the four
maps of patches 14141 and 14160 (the tick rules skip t+1 of a shot for that reason). They will be rerun
after the button timing fix (#166).

## V1 rerun: fixed button timing

The rerun of [V1_RERUN.md](../V1_RERUN.md), on the tick tables re-extracted with command buttons and the
command-based habits. It lifts the button-lag caveat above. Same observations, pairs, folds, seed and
1,000 bootstrap draws, and the same mouse fields in `data/` (not extracted again).
`uv run experiments/mouse_sensitivity/run.py --v1` and `breakdown.py --v1` write the same file names
in `v1/`.

| Test | Set | AUC before | AUC V1 | Change | vs best set before | vs best set V1 |
|---|---|---|---|---|---|---|
| all pairs (40 players) | sensitivity | 0.9605 (0.9258 to 0.9855) | 0.9602 (0.9254 to 0.9855) | -0.0003 |  |  |
| all pairs (40 players) | habits,buy + jump + movement + inspect | 0.9864 (0.9741 to 0.9958) | 0.9862 (0.9738 to 0.9958) | -0.0002 |  |  |
| all pairs (40 players) | habits,buy + jump + movement + inspect + sensitivity | 0.9905 (0.9794 to 0.9984) | 0.9906 (0.9799 to 0.9985) | +0.0001 | +0.0041 (-0.0066 to +0.0125) | +0.0044 (-0.0061 to +0.0126) |
| cross-match (10 players) | sensitivity | 0.9268 (0.8348 to 0.9850) | 0.9262 (0.8344 to 0.9842) | -0.0006 |  |  |
| cross-match (10 players) | habits,buy + jump + movement + inspect | 0.9601 (0.9138 to 0.9927) | 0.9594 (0.9125 to 0.9930) | -0.0007 |  |  |
| cross-match (10 players) | habits,buy + jump + movement + inspect + sensitivity | 0.9772 (0.9475 to 0.9972) | 0.9767 (0.9465 to 0.9969) | -0.0005 | +0.0172 (+0.0018 to +0.0387) | +0.0173 (+0.0016 to +0.0389) |
| transfer (4 players) | sensitivity | 0.9057 (0.7531 to 1.0000) | 0.9057 (0.7531 to 1.0000) | +0.0000 |  |  |
| transfer (4 players) | habits,buy + jump + movement + inspect | 0.9871 (0.9680 to 1.0000) | 0.9873 (0.9683 to 1.0000) | +0.0002 |  |  |
| transfer (4 players) | habits,buy + jump + movement + inspect + sensitivity | 0.9939 (0.9851 to 1.0000) | 0.9939 (0.9853 to 1.0000) | +0.0000 | +0.0068 (-0.0000 to +0.0238) | +0.0067 (-0.0001 to +0.0236) |

| Test | Set | DETECT before | DETECT V1 | Change | vs best set before | vs best set V1 |
|---|---|---|---|---|---|---|
| all pairs (40 players) | habits,buy + jump + movement + inspect | 0.9417 (0.8413 to 0.9818) | 0.9422 (0.8360 to 0.9843) | +0.0005 |  |  |
| all pairs (40 players) | habits,buy + jump + movement + inspect + sensitivity | 0.9851 (0.9164 to 0.9977) | 0.9851 (0.9160 to 0.9977) | +0.0000 | +0.0435 (+0.0061 to +0.0946) | +0.0429 (+0.0020 to +0.0979) |
| cross-match (10 players) | habits,buy + jump + movement + inspect | 0.8244 (0.4852 to 0.9792) | 0.8244 (0.4726 to 0.9793) | +0.0000 |  |  |
| cross-match (10 players) | habits,buy + jump + movement + inspect + sensitivity | 0.9068 (0.6718 to 0.9926) | 0.9050 (0.6521 to 0.9918) | -0.0018 | +0.0824 (+0.0069 to +0.2127) | +0.0806 (+0.0048 to +0.2120) |
| transfer (4 players) | habits,buy + jump + movement + inspect | 0.9795 (0.8134 to 1.0000) | 0.9795 (0.8142 to 1.0000) | +0.0000 |  |  |
| transfer (4 players) | habits,buy + jump + movement + inspect + sensitivity | 0.9897 (0.9139 to 1.0000) | 0.9897 (0.9161 to 1.0000) | +0.0000 | +0.0103 (-0.0018 to +0.1121) | +0.0103 (-0.0019 to +0.1122) |

- **No conclusion changes.** Sensitivity still helps on cross-match: +0.0173 AUC over the best set, with
  the interval above zero (+0.0016 to +0.0389). On all pairs (+0.0044) and transfer (4 players, +0.0067)
  the interval still reaches zero. On transfer it now crosses zero by 0.0001 (-0.0001); before, it ended
  at -0.0000. Alone it scores 0.9602 / 0.9262 / 0.9057.
- **Estimates.** The tick rules read FIRE, so the samples move on the patch 14141 and 14160 maps: in
  `v1/estimates.csv`, `samples_yaw` changes in 41 of 140 rows and `sensitivity` in 2 rows, by at
  most 0.00002. `step_yaw` does not change. `v1/changes.csv`, `v1/coverage.csv`, `v1/stability.csv`
  and `v1/stability_breakdown.csv` are identical to the old ones.
- **Sample validation fix.** The sample validation change merged after the first run also moves some
  sample counts. A rerun on the old tables with the current code (not committed) changed only
  `estimates.csv`, in its sample counts; `results.csv`, `players.csv`, `stability.csv` and
  `coverage.csv` came out byte for byte the same. So the changes in `v1/results.csv` come from the
  fixed extraction.

**Before the button-timing fix.** Every other number in this summary comes from the old tables, in the
CSVs of this folder.

## Verdict

**Sensitivity helps, mostly on cross-match.** Added to the best set, it raises cross-match AUC from 0.960
to 0.977 (+0.017, interval +0.002 to +0.039). On all pairs (+0.004) and transfer (4 players, +0.007) the
interval reaches zero. Alone it scores 0.961 / 0.927 / 0.906 (all pairs / cross-match / transfer).

- **It is a setting, not a skill.** It belongs next to the jump key binding: a config feature. Someone
  who copies the owner's sensitivity defeats it, and many players share a round value (sensitivity 1.0
  is common).
- **It is exact within a match.** Every same-player pair inside one match has the same step (largest
  change 0.0010, under the 0.1% resolution of the estimate), once 2 flagged maps are removed.
- **Players do change it between events.** 4 players changed it by 5 to 13% between events months
  apart. So a stored profile needs refreshing, and a change between events alone does not mean another
  person.

## What the fields are

`usercmd_mouse_dx` and `usercmd_mouse_dy` are the raw mouse counts in each player's user command, read
with demoparser2 0.42.2 in `extract.py` (the shared extractor in `ml/ticks/` is not changed). The
`mouse_dx` of tick t goes with the view change from tick t-1 to tick t. Moving the mouse right lowers yaw;
moving it up lowers pitch (positive pitch looks down).

With raw input, one count turns the view by exactly sensitivity x m_yaw degrees (m_yaw = 0.022 by
default). So every yaw change is a whole number of that step, and the step is what we estimate. Mouse DPI
is not in it and cannot be recovered.

The literal ratio yaw change / `mouse_dx` is not the step here. `mouse_dx` holds only part of the counts
of a tick: 2.5 to 13.0 times fewer counts than the yaw change shows (median per player-map, unflagged
maps), probably the last client frame. So that ratio (0.105 to 0.257 degrees per count) mixes the setting
with the frame rate. It is reported in `estimates.csv` (`naive_ratio`), not used. This was seen on a slice
of one development map before the choices were fixed (`sensitivity.py` docstring).

## Coverage

Share of live ticks of alive players with a value, per map (`coverage.csv`). The fields exist and are
filled on every map and every build: 14141 and 14160 (the older builds) and 14172, 14174, 14178. None is
missing or empty.

| Map | Build | Live ticks of alive players | With mouse_dx | With mouse_dy | Mouse moved |
|---|---|---|---|---|---|
| fokus-vs-aurora-m1-cache (blast-bounty) | 14172 | 1,135,217 | 100% | 100% | 32% |
| fokus-vs-aurora-m2-nuke (blast-bounty) | 14172 | 904,284 | 100% | 100% | 35% |
| fokus-vs-aurora-m3-dust2 (blast-bounty) | 14172 | 720,068 | 100% | 100% | 32% |
| fut-vs-spirit-m1-cache (esports-world-cup) | 14174 | 955,629 | 100% | 100% | 33% |
| fut-vs-spirit-m2-anubis (esports-world-cup) | 14174 | 1,336,148 | 100% | 100% | 33% |
| fut-vs-spirit-m3-ancient (esports-world-cup) | 14174 | 1,291,117 | 100% | 100% | 35% |
| fut-vs-spirit-m4-nuke (esports-world-cup) | 14174 | 800,770 | 100% | 100% | 37% |
| 3dmax-vs-heroic-m1-cache (iem-beijing) | 14178 | 937,046 | 100% | 100% | 31% |
| 3dmax-vs-heroic-m2-inferno (iem-beijing) | 14178 | 879,282 | 100% | 100% | 32% |
| 3dmax-vs-heroic-m3-dust2 (iem-beijing) | 14178 | 837,316 | 100% | 100% | 31% |
| mouz-vs-aurora-m1-dust2 (iem-rio) | 14141 | 858,429 | 100% | 100% | 31% |
| mouz-vs-aurora-m2-mirage (iem-rio) | 14141 | 960,254 | 100% | 100% | 32% |
| heroic-vs-gentle-mates-m1-inferno (pgl-astana) | 14160 | 846,884 | 100% | 100% | 34% |
| heroic-vs-gentle-mates-m2-mirage (pgl-astana) | 14160 | 841,997 | 100% | 100% | 34% |

## Estimates

From `estimates.csv` and `players.csv`.

- Every one of the 140 player-maps has an estimate, from at least 9,207 ticks (median 20,675).
- Lattice share (ticks within 0.15 count of a whole step): median 1.000. Two player-maps fall under the
  0.8 limit and are flagged as not constant:
  - yxngstxr, pgl-astana mirage: the estimator picked a quarter of the step (0.0056). On odd rounds alone it
    gives 0.0224, his value on inferno.
  - xfl0ud, pgl-astana inferno: lattice share 0.755, step 0.0259 against 0.0255 on mirage in the same match.
    It may be a change during the map. It is not established.
- Sign check: the yaw change has the sign opposite to `mouse_dx` on at least 99.5% of the counted ticks,
  and the pitch change has the sign of `mouse_dy` on at least 98.9%.
- The pitch step equals the yaw step for every player-map (ratio 0.9992 to 1.0000): everyone uses the
  default m_pitch.
- Step / 0.022 gives round in-game values: player medians from 0.637 to 2.300, 26 distinct values
  (two decimals) among 40 players.

**Scoped.** AWP and SSG 08 at the first zoom level, at least 100 ticks: 14 players, 36 player-maps.
33 of them have a scoped step of 0.4444 times the unscoped step, consistent with a zoom sensitivity ratio
of 1 and a field of view of 40 against 90. Two of the other three are the flagged maps; the third is kyxsan on one map (0.400). So for
nearly everyone the scoped step follows from the unscoped one and adds little. Other scoped ticks (AUG,
SG 553, second zoom) total 1,489 and are only counted.

## Stability

Change between two maps = |ln(step_a / step_b)|; 0.01 is a 1% change. Rules fixed before the run
(`stability.csv`):

| Step | Comparison | Pairs | Median | 95th percentile | Max | Same setting (under 0.005) | Different players above the same-player max |
|---|---|---|---|---|---|---|---|
| unscoped | same player | 202 | 0.000 | 0.124 | 1.386 | 86% | |
| unscoped | different players | 9,528 | 0.308 | 0.875 | 2.200 | 4% | 0.9% |
| scoped | same player | 43 | 0.000 | 0.000 | 0.000 | 100% | |
| scoped | different players | 587 | 0.231 | 0.693 | 0.876 | 10% | 90.5% |

The fixed change rule ("unusual" = larger than the largest same-player change) gives 1.386. That value
comes from the flagged yxngstxr map, an estimation failure, so the rule is useless as it stands: only 0.9%
of different-player pairs exceed it. The scoped step does better on this rule (90.5%), but only 14
players have one.

Added after the results (`breakdown.py`, `stability_breakdown.csv`, `changes.csv`), unscoped step, the 2
flagged maps removed:

| Comparison | Pairs | Median | 95th percentile | Max | Same setting (under 0.005) | Players with a change |
|---|---|---|---|---|---|---|
| same player, same match | 138 | 0.000 | 0.000 | 0.0010 | 100% | 0 |
| same player, different matches | 58 | 0.000 | 0.125 | 0.1252 | 62% | 4 |
| different players | 9,257 | 0.307 | 0.833 | 1.2637 | 4% | 40 |

| Player | Earlier event, sensitivity | Later event, sensitivity | Change |
|---|---|---|---|
| Jimpphat | iem-rio: 1.50 | blast-bounty: 1.70 | 0.125 |
| xfl0ud | pgl-astana: 1.16 | esports-world-cup: 1.04 | 0.109 |
| Chr1zN | pgl-astana: 0.79 | iem-beijing: 0.75 | 0.052 |
| susp | pgl-astana: 0.65 | iem-beijing: 0.70 | 0.074 |

**For change detection on these maps:** within one match, any change of 0.005 (0.5%) or more is unusual
for the same person: none of the 138 same-match pairs reaches it. Between events months apart, changes
of 5 to 13% happen for real players, so a change there supports a claim only together with other signals.

## Pro settings check

Skipped. prosettings.net could not be reached from this environment on 2026-12-23 (the host name does not
resolve). No value was taken from memory. The round values above suggest the step is the in-game
sensitivity, but that is not checked against a public source.

## Identity test

Protocol of `experiments/tick_features/run.py` (`results.csv`). Sensitivity distance: |ln(step_a /
step_b)| of the unscoped steps. In a set, it is standardised with the same fold-disjoint reference pairs
as the other groups.

| Test | Features | AUC (95% CI) | detect@5% (95% CI) | Plus sensitivity minus best set, AUC (95% CI) |
|---|---|---|---|---|
| all pairs | sensitivity | 0.961 (0.926-0.986) | 81% (73-98%) |  |
| all pairs | habits,buy + jump + movement + inspect | 0.986 (0.974-0.996) | 94% (84-98%) |  |
| all pairs | habits,buy + jump + movement + inspect + sensitivity | 0.991 (0.979-0.998) | 99% (92-100%) | +0.004 (-0.007 to +0.013) |
| cross-match | sensitivity | 0.927 (0.835-0.985) | 78% (68-95%) |  |
| cross-match | habits,buy + jump + movement + inspect | 0.960 (0.914-0.993) | 82% (49-98%) |  |
| cross-match | habits,buy + jump + movement + inspect + sensitivity | 0.977 (0.948-0.997) | 91% (67-99%) | +0.017 (+0.002 to +0.039) |
| transfer (4 players) | sensitivity | 0.906 (0.753-1.000) | 82% (67-100%) |  |
| transfer (4 players) | habits,buy + jump + movement + inspect | 0.987 (0.968-1.000) | 98% (81-100%) |  |
| transfer (4 players) | habits,buy + jump + movement + inspect + sensitivity | 0.994 (0.985-1.000) | 99% (91-100%) | +0.007 (0.000 to +0.024), lower limit rounds to 0 |


- On cross-match (10 players with a genuine pair, 62 genuine pairs) the gain is +0.017, interval above zero.
- On all pairs the paired interval reaches zero (-0.007 to +0.013); detect@5% rises from 94% to 99%.
- Transfer (4 players, 26 genuine pairs): +0.007, interval from 0.000 to +0.024. Jimpphat, one of the 4,
  changed sensitivity between the two events of his transfer.
- Comparisons on these 14 maps keep adding up across experiments, with no correction for multiple
  comparisons.

## Caveats

- 40 players, 5 matches. Cross-match and transfer rest on 10 and 4 players.
- The step assumes raw input without acceleration; the lattice share checks it.
- The flagged maps stay in the identity test and in `stability.csv`, as fixed before the run.
- Every number uses the current extraction and will be rerun after the button timing fix (#166).
