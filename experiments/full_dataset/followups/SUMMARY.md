# Follow-ups on the 250 maps: profile size, removals, team changes, raw-demo experiments

Four follow-ups to [../SUMMARY.md](../SUMMARY.md), on the same 250 usable maps, 629 players and 46
transfer players ([../dataset_counts.csv](../dataset_counts.csv)). Same protocol as the earlier reruns:
pair rules of `experiments/tick_features/`, 5 player folds, seed 0, 1,000 bootstrap draws over players.
Every choice (populations, subsets, sets, readings) is fixed in the docstring of the script that uses
it, committed before the run. Later commits add the results, this file and three code changes that
change no rule: `--workers` for mouse sensitivity, player-maps with no estimate left out of its
breakdown, and the same-players fix of Part 3 (said where they apply).

## Reproduce

From the repo root, after `experiments/tick_features/run.py --full-dataset` has built its cache:

```bash
uv run experiments/full_dataset/followups/stream_raw.py --workers 3   # Part 0: raw fields of the 250 maps
uv run experiments/mouse_sensitivity/run.py --full-dataset --workers 3
uv run experiments/mouse_sensitivity/breakdown.py --full-dataset
uv run experiments/hardware_fingerprint/run.py --full-dataset
uv run --no-project --python 3.12 --with demoparser2==0.42.2 --with pandas==3.1.1 --with numpy==2.5.5 \
  --with pyarrow==26.0.1 python experiments/tick_features/crosshair.py --full-dataset
uv run experiments/full_dataset/followups/profile_size.py    # Part 1, about 40 min
uv run experiments/full_dataset/followups/coverage.py        # Part 1 coverage, a few seconds
uv run experiments/full_dataset/followups/ties.py            # sensitivity rank ties
uv run experiments/full_dataset/followups/groups.py          # Parts 2 and 3, about 1 h 40 min
uv run experiments/full_dataset/followups/typicality_half.py # Part 4, peak 10 GB
```

Run them one or two at a time on 16 GB. The crosshair aggregate is copied from
`data/full_dataset/crosshair/scores.csv` to [crosshair/scores.csv](crosshair/scores.csv); its
`support.csv` stays private.

## Part 0: data

`data/full_dataset/` (tick tables, count vectors, fingerprints, tick-feature cache) was present, so it
was **not rebuilt**. Only the raw-demo fields of mouse sensitivity and hardware fingerprint were missing.
`stream_raw.py` downloaded each of the 250 usable maps once at the pinned revision, checked size and
sha256 against the manifest, ran both extractions while the demo was on disk, then deleted it. All 250
maps are `ok` in [stream_raw.csv](stream_raw.csv), all on patch 14141.

Crosshair needs no demo here: the full-dataset tick tables already hold `legacy_btn_attack` and
`has_command`, so `crosshair.py` reads only the tick tables. The parent SUMMARY lists it under raw-demo
experiments; that was too careful.

Four maps failed on the first pass. Their manifest rows had no size or sha256: `fetch.py` stored both only
when its first check passed, and 37 records (33 failed maps and these 4 usable ones) had none.
`manifest.py` now fills them from the Hub tree (size and LFS sha256), and the four maps then streamed
`ok`. No usable map changed. The total in [../dataset_counts.csv](../dataset_counts.csv) now counts
those 37 downloads too: 130,803,956,156 bytes.

## Part 1: profile size and flag threshold

[profile_size.py](profile_size.py), the method of PR #203 with the best set plus sensitivity, copied
unchanged where the docstring does not say otherwise. The check: the pair-level AUC of this distance is
0.9934 on all pairs and 0.9919 cross-match, the same as
[mouse_sensitivity/results.csv](mouse_sensitivity/results.csv) ([profile_size/distance_check.csv](profile_size/distance_check.csv)).

**Populations.** #203's rule for K_max (the largest k with at least 20 genuine scored games) would give
k up to 12 cross-match and 13 on all, from 3 players each ([profile_size/population.csv](profile_size/population.csv),
rows "eligible per k"). That is too few to answer anything. Reading taken: three fixed, nested
populations per variant, K_max = 4, 6 and 8. Within each, every k uses the same trials and the same
reference population. Players with k eligible maps ([profile_size/population.csv](profile_size/population.csv)):

| k | cross-match games (players, matches) | all games (players, matches) | transfer games (players, matches) |
|---|---|---|---|
| 1 | 1,867 (344, 115) | 2,492 (620, 115) | 348 (46, 106) |
| 2 | 1,726 (328, 115) | 2,054 (401, 115) | 348 (46, 106) |
| 3 | 1,174 (217, 109) | 1,739 (296, 115) | 253 (42, 93) |
| 4 | 868 (112, 103) | 1,363 (202, 111) | 229 (38, 84) |
| 5 | 656 (89, 93) | 1,018 (133, 106) | 104 (20, 46) |
| 6 | 430 (58, 80) | 730 (85, 92) | 38 (9, 18) |
| 7 | 329 (39, 61) | 499 (52, 80) | 13 (3, 6) |
| 8 | 198 (25, 37) | 363 (35, 64) | 9 (2, 4) |

Matches: the distinct matches of the scored games. A profile draws from a game's eligible genuine maps, and
those come from few matches: at k = 4, a median of 3 matches on cross-match and 2 on transfer, at least 2
([profile_size/coverage.csv](profile_size/coverage.csv), from [coverage.py](coverage.py), which also checks
that its games and players equal population.csv's). Several maps of one match are not independent evidence.

Transfer games use only the player's maps on the other side of his move. Transfer at K_max 8 has 9
games, under the 20 needed, so it is not scored.

**Answers**, #203's rules unchanged ([profile_size/answers.csv](profile_size/answers.csv)):

| K_max | Profile size (smallest k with a gain over k = 1 above zero) | Cut-off on t (false alarm upper limit at most 10%) |
|---|---|---|
| 4 | 2 | 0.95 |
| 6 | 3 | 0.95 |
| 8 | 4 | 0.99 |

Cross-match typicality AUC and its paired gain over k = 1 ([profile_size/profile_curve.csv](profile_size/profile_curve.csv)):

| K_max | k = 1 | gain at k = 2 | gain at the answer k | gain at k = K_max |
|---|---|---|---|---|
| 4 | 0.987 (0.980 to 0.994) | +0.005 (+0.001 to +0.010) | k = 2, as left | +0.007 (+0.003 to +0.011) |
| 6 | 0.983 (0.969 to 0.994) | +0.007 (-0.000 to +0.016) | k = 3: +0.009 (+0.003 to +0.018) | +0.011 (+0.003 to +0.019) |
| 8 | 0.983 (0.964 to 0.999) | +0.006 (-0.002 to +0.017) | k = 4: +0.010 (+0.001 to +0.021) | +0.011 (+0.001 to +0.022) |

On transfer, no gain over k = 1 has an interval above zero at K_max 4 (+0.006, -0.002 to +0.014 at k = 2)
or at K_max 6.

**False alarms and detection at each cut-off**, at the answer k of each population, cross-match and
transfer separately ([profile_size/thresholds.csv](profile_size/thresholds.csv); false alarm = genuine
games flagged, detection = impostor trials flagged):

| K_max, k | Test | Cut-off | False alarm | Detection |
|---|---|---|---|---|
| 4, 2 | cross-match | 0.90 | 10.3% (6.6 to 14.2) | 99.5% (99.2 to 99.7) |
| 4, 2 | cross-match | 0.95 | 5.0% (2.4 to 7.9) | 97.4% (96.4 to 98.1) |
| 4, 2 | cross-match | 0.99 | 0.9% (0.1 to 1.8) | 85.1% (81.2 to 88.5) |
| 4, 2 | transfer | 0.90 | 24.0% (12.4 to 36.4) | 99.6% (99.2 to 99.9) |
| 4, 2 | transfer | 0.95 | 15.7% (6.9 to 26.4) | 97.8% (96.5 to 98.8) |
| 4, 2 | transfer | 0.99 | 3.9% (0.5 to 8.9) | 87.6% (82.4 to 91.9) |
| 6, 3 | cross-match | 0.90 | 10.0% (4.8 to 16.5) | 99.4% (98.9 to 99.8) |
| 6, 3 | cross-match | 0.95 | 5.3% (1.9 to 9.7) | 97.8% (96.7 to 98.7) |
| 6, 3 | cross-match | 0.99 | 0.9% (0.0 to 2.1) | 86.4% (80.8 to 91.1) |
| 6, 3 | transfer | 0.90 | 10.5% (0.0 to 25.5) | 99.6% (98.8 to 100) |
| 6, 3 | transfer | 0.95 | 2.6% (0.0 to 10.5) | 98.1% (95.5 to 99.7) |
| 6, 3 | transfer | 0.99 | 0.0% (0.0 to 0.0) | 89.5% (78.7 to 96.1) |
| 8, 4 | cross-match | 0.90 | 12.1% (1.7 to 26.1) | 99.8% (99.4 to 100) |
| 8, 4 | cross-match | 0.95 | 5.6% (0.5 to 12.5) | 99.2% (97.6 to 100) |
| 8, 4 | cross-match | 0.99 | 1.5% (0.0 to 4.0) | 80.4% (64.8 to 90.7) |

The transfer rows at K_max 4 come from 229 games of 38 players in 84 matches, at K_max 6 from 38 games of 9 players in 18 matches ([profile_size/coverage.csv](profile_size/coverage.csv)). Every k of every population is in the CSV.

**These rates are not time-ordered.** A profile may use maps played after the scored game. So the 15.7%
transfer false alarm rate at K_max 4 and cut-off 0.95 (above) does not say what a deployment, which only
has earlier games, would see. With every reference map (genuine and impostor) restricted to a strictly
earlier `match_date`, few queries still qualify ([profile_size/earlier.csv](profile_size/earlier.csv),
from [coverage.py](coverage.py)):

| K_max | cross-match queries (players), all references / strictly earlier | transfer queries (players), all references / strictly earlier |
|---|---|---|
| 4 | 868 (112) / 386 (111) | 229 (38) / 113 (29) |
| 6 | 430 (58) / 126 (46) | 38 (9) / 6 (2) |
| 8 | 198 (25) / 58 (20) | 9 (2) / 0 (0) |

On transfer, every query kept has its eligible genuine maps in exactly 2 matches. At K_max 6 only 2 transfer
players remain, and at K_max 8 none: no conclusion can be drawn there. This checks eligibility only. The
false alarm rates were not recomputed on strictly earlier references. These counts reproduce Keyne's check
on the PR (113 of 229 queries and 29 players at K_max 4, 6 of 38 and 2 players at K_max 6).

**Computing.** The distances were computed only for the 928,203 pairs among the 1,363 maps the
populations use, not all 3.1 million, and the shares above each cut-off in blocks of 50 draws (a test
checks they equal `typicality/run.py`'s). Nothing was cut.

## Ties in the transfer ranks (sensitivity alone)

Transfer ranks give the true player rank 1 plus the number of candidates strictly closer, so a tie
for first counts as rank 1. `transfer_ranks` in [tick_features/run.py](../../tick_features/run.py) now
also writes `tied` (other candidates at exactly the true player's distance) and prints unique and
shared first places apart. Its results files are not rerun here.

The pipeline stores sensitivity estimates only rounded to 6 decimals
([mouse_sensitivity/estimates.csv](mouse_sensitivity/estimates.csv)). No unrounded estimate is kept
anywhere. [ties.py](ties.py) recomputes them with the same estimator on the same inputs and checks that
each rounds to the published value: 2,500 of the 2,500 finite steps do. It then ranks the true player
with sensitivity alone, as Keyne did, on every transfer query and on the queries whose references
(genuine and impostor) are all strictly earlier ([ties/ties.csv](ties/ties.csv)):

| Queries | Steps | Players | First, unique | First, shared | Below first |
|---|---|---|---|---|---|
| all, 169 | published (rounded) | 46 | 23 | 110 | 36 |
| all, 169 | unrounded | 46 | 24 | 85 | 60 |
| strictly earlier, 167 | published (rounded) | 45 | 31 | 104 | 32 |
| strictly earlier, 167 | unrounded | 45 | 32 | 79 | 56 |

Rounding creates some of the ties: on the strictly-earlier queries, 25 shared first places are gone
once unrounded (24 fall below first, 1 becomes a unique first). Most shared first places remain: 79 of 167 queries still tie exactly
on unrounded estimates. So rank 1 with sensitivity alone mostly means "tied for first", not "identified".
These counts reproduce Keyne's check on the PR (31 unique and 104 shared on `step_yaw`, 32 and 79 on
the finer column). They are for sensitivity alone, not for the combined distance.

## Part 2: the removals as one measured row

[groups.py](groups.py), [groups/removals.csv](groups/removals.csv). The best set already leaves out
pitch and routes. Reading taken: "as today" is the set before those removals, habits,buy + every tick
group; "without pitch and routes" is the final set. Its rows equal the published best set on all three
tests ([groups/check.csv](groups/check.csv)). Same pairs and draws for the four versions:

| Test | As today | Without pitch | Without routes | Final set (without both) | Final minus as today |
|---|---|---|---|---|---|
| all | 0.9790 (0.9742 to 0.9836) | 0.9874 (0.9832 to 0.9913) | 0.9777 (0.9728 to 0.9824) | 0.9868 (0.9825 to 0.9908) | +0.0079 (+0.0056 to +0.0104) |
| cross-match | 0.9781 (0.9727 to 0.9834) | 0.9844 (0.9788 to 0.9894) | 0.9775 (0.9721 to 0.9829) | 0.9845 (0.9788 to 0.9897) | +0.0064 (+0.0037 to +0.0089) |
| transfer | 0.9642 (0.9477 to 0.9779) | 0.9661 (0.9477 to 0.9813) | 0.9645 (0.9481 to 0.9782) | 0.9671 (0.9487 to 0.9824) | +0.0028 (-0.0039 to +0.0105) |

- Taking out pitch raises AUC on all pairs and cross-match with intervals above zero; on transfer the
  interval holds zero.
- Taking out routes alone lowers AUC a little on all pairs (-0.0013, -0.0018 to -0.0009) and
  cross-match (-0.0006, -0.0009 to -0.0002), with pitch still in.
- Without pitch, routes changes little: the final set minus "without pitch" is -0.0005 (-0.0009 to
  -0.0002) on all pairs, +0.0001 (-0.0003 to +0.0006) cross-match, +0.0009 (-0.0001 to +0.0025) on
  transfer (the `vs_final` columns, sign reversed).

## Part 3: what drops after a team change

[groups/team_change.csv](groups/team_change.csv) and [groups/team_change_drop.csv](groups/team_change_drop.csv).
Drop = AUC on transfer pairs minus AUC on cross-match pairs, interval from the same 1,000 player draws
(the pairs differ, so it is not paired by pair). "Same players" keeps the cross-match pairs with a
transfer player on either side, and of their genuine pairs only those inside one team: 356 genuine pairs
of 39 transfer players, against 8,742 impostor pairs. Config groups: buy, jump, sensitivity. Behaviour
groups: habits, movement, inspect, and pitch and routes outside the best set.

A first run of `groups.py` kept the same-player pairs that span the move in that subset (671 of 1,027,
which are the transfer pairs themselves), against its own docstring. The code was fixed to the
docstring's rule and the script rerun; Part 2 and the rows against all cross-match pairs came out
identical, only the same-players rows changed. The numbers here are from the rerun.

| Group alone | Kind | Transfer | Drop vs cross-match | Drop vs same players |
|---|---|---|---|---|
| sensitivity | config | 0.9585 | +0.0012 (-0.0195 to +0.0214) | -0.0090 (-0.0337 to +0.0138) |
| jump | config | 0.9377 | +0.0010 (-0.0139 to +0.0144) | -0.0073 (-0.0206 to +0.0043) |
| buy | config | 0.8076 | -0.0297 (-0.0600 to +0.0033) | -0.0211 (-0.0529 to +0.0085) |
| habits | behaviour | 0.8199 | -0.0351 (-0.0766 to -0.0011) | -0.0577 (-0.1022 to -0.0185) |
| movement | behaviour | 0.8308 | -0.0429 (-0.0748 to -0.0171) | -0.0449 (-0.0757 to -0.0204) |
| inspect | behaviour | 0.7492 | -0.0629 (-0.1168 to -0.0118) | -0.0628 (-0.1265 to -0.0047) |
| pitch | behaviour | 0.6729 | +0.0040 (-0.0319 to +0.0364) | -0.0278 (-0.0576 to -0.0024) |
| routes | behaviour | 0.6938 | -0.1068 (-0.1765 to -0.0458) | -0.1000 (-0.1988 to -0.0050) |

| Best set, split into five groups | Transfer | Drop vs cross-match | Drop vs same players |
|---|---|---|---|
| all five | 0.9641 | -0.0189 (-0.0351 to -0.0058) | -0.0191 (-0.0426 to +0.0015) |
| minus habits | 0.9614 | -0.0180 (-0.0341 to -0.0059) | -0.0139 (-0.0361 to +0.0073) |
| minus buy | 0.9563 | -0.0208 (-0.0378 to -0.0070) | -0.0203 (-0.0446 to +0.0029) |
| minus jump | 0.9270 | -0.0316 (-0.0555 to -0.0116) | -0.0342 (-0.0685 to +0.0001) |
| minus movement | 0.9548 | -0.0243 (-0.0456 to -0.0076) | -0.0223 (-0.0528 to +0.0048) |
| minus inspect | 0.9612 | -0.0168 (-0.0299 to -0.0047) | -0.0208 (-0.0349 to -0.0081) |

The best set as defined (habits,buy as one distance) drops -0.0174 (-0.0330 to -0.0055) against all
cross-match pairs and -0.0165 (-0.0392 to +0.0035) against the same players.

Observations, not conclusions:

- Against the same players, every behaviour group alone loses after a move with an interval below zero:
  habits -0.058, movement -0.045, inspect -0.063, pitch -0.028, routes -0.100.
- No config group alone does: sensitivity -0.009, jump -0.007 and buy -0.021, all with intervals that
  hold zero. Sensitivity and jump hold their AUC best (0.9585 and 0.9377 on transfer).
- In the sets, only taking out inspect leaves a set whose drop against the same players is below zero;
  taking out jump costs the most AUC (0.9270 on transfer).
- 39 players and 356 genuine pairs give wide intervals; a group that holds zero here is not shown to be
  stable after a move.

## Part 4: typicality learning curve and the raw-demo experiments

### Learning curve on half the players

[typicality_half.py](typicality_half.py). Subset rule fixed before the run: a seeded random half of the
players (default_rng([0, 5])), with all their maps. The typicality code ran unchanged on it, setup
included. 315 players, 1,299 observations, all 250 maps, peak memory 9.99 GB; k reached 13 on all and
12 cross-match ([typicality_half/subset.csv](typicality_half/subset.csv)).

From [typicality_half/profiles.csv](typicality_half/profiles.csv) (AUC of the profile distance):

| k | all | cross-match |
|---|---|---|
| 1 | 0.9887 (0.9836 to 0.9930), 311 players | 0.9827 (0.9755 to 0.9891), 185 players |
| 2 | 0.9928 (0.9897 to 0.9956), 202 players | 0.9903 (0.9854 to 0.9947), 173 players |
| 4 | 0.9941 (0.9901 to 0.9974), 109 players | 0.9900 (0.9825 to 0.9959), 64 players |
| 8 | 0.9954 (0.9903 to 0.9990), 22 players | 0.9923 (0.9810 to 0.9997), 14 players |

The players change with k here (profile.py's rule), so this curve is not paired; Part 1 is. From k = 12
(all) and k = 11 (cross-match) the smallest reference is empty for some pairs of folds
(`reference_min` 0), so their shares rest on fewer folds. The pair-level files (`auc.csv`,
`typicality.csv`) are those of the half, not of the full run in [../typicality/](../typicality/).
On the half, genuine shares above 0.90, 0.95 and 0.99 are near 10%, 5% and 1% on all and cross-match;
on transfer they are 28.1%, 17.1% and 5.4% (by context, [typicality_half/typicality.csv](typicality_half/typicality.csv)).

### Mouse sensitivity

[mouse_sensitivity/](mouse_sensitivity/), `mouse_sensitivity/run.py --full-dataset`. Every live tick has
mouse input on all 250 maps (`share_mouse_dx` 1.0, [mouse_sensitivity/coverage.csv](mouse_sensitivity/coverage.csv)).
6 player-maps are flagged as not constant and one has no estimate ([mouse_sensitivity/estimates.csv](mouse_sensitivity/estimates.csv)).

| Test | Sensitivity alone | Best set | Best set + sensitivity | Gain |
|---|---|---|---|---|
| all | 0.9660 (0.9555 to 0.9748) | 0.9868 | 0.9934 (0.9903 to 0.9959) | +0.0065 (+0.0033 to +0.0096) |
| cross-match | 0.9578 (0.9437 to 0.9699) | 0.9845 | 0.9919 (0.9880 to 0.9954) | +0.0075 (+0.0032 to +0.0114) |
| transfer | 0.9588 (0.9345 to 0.9782) | 0.9671 | 0.9815 (0.9704 to 0.9911) | +0.0145 (+0.0033 to +0.0259) |

From [mouse_sensitivity/results.csv](mouse_sensitivity/results.csv). The gain has an interval above zero
on all three tests; on 14 maps it did only cross-match. The same player keeps the same step in 86.25%
of pairs across matches, against 2.76% for different players
([mouse_sensitivity/stability_breakdown.csv](mouse_sensitivity/stability_breakdown.csv)).
`breakdown.py` now leaves out player-maps with no estimate (none on the 14 maps, whose files do not
change). The pro check against `pro_settings.csv` is skipped: that file lists dev players only.

The per-map estimates now run in a process pool (`--workers`), the same function per map. On one
process the full run would take close to 3 hours.

### Hardware fingerprint

[hardware_fingerprint/](hardware_fingerprint/), `hardware_fingerprint/run.py --full-dataset`.

| Test | Hardware alone | Added to best set + sensitivity | Added to movement + inspect |
|---|---|---|---|
| all | 0.6884 (0.6620 to 0.7172) | -0.0004 (-0.0012 to +0.0002) | -0.0023 (-0.0098 to +0.0052) |
| cross-match | 0.6701 (0.6344 to 0.7042) | -0.0006 (-0.0015 to +0.0003) | -0.0027 (-0.0128 to +0.0069) |
| transfer | 0.6137 (0.5635 to 0.6620) | +0.0003 (-0.0018 to +0.0023) | +0.0061 (-0.0081 to +0.0207) |

From [hardware_fingerprint/results.csv](hardware_fingerprint/results.csv). It adds nothing measurable.
509 of 2,501 player-maps have no fps estimate ([hardware_fingerprint/estimates.csv](hardware_fingerprint/estimates.csv)).
The LAN check ([hardware_fingerprint/lan.csv](hardware_fingerprint/lan.csv)): the player explains 0.78 of
the variance of ln(fps), the team within the match 0.27; teammates differ more (median 0.090) than the
same player across matches (0.050), so the decision rule does not call it the team's setup here.

### Crosshair placement, fire mode, moving pitch

[crosshair/scores.csv](crosshair/scores.csv), command source. Each group added to the best set:

| Test | Reference | + placement | + mode | + moving pitch | + all three |
|---|---|---|---|---|---|
| all | 0.9868 | -0.0163 (-0.0188 to -0.0137) | -0.0121 (-0.0145 to -0.0098) | -0.0060 (-0.0087 to -0.0033) | -0.0349 (-0.0400 to -0.0295) |
| cross-match | 0.9845 | -0.0169 (-0.0197 to -0.0141) | -0.0121 (-0.0150 to -0.0092) | -0.0053 (-0.0084 to -0.0022) | -0.0340 (-0.0396 to -0.0282) |
| transfer | 0.9671 | -0.0244 (-0.0328 to -0.0163) | -0.0148 (-0.0230 to -0.0073) | -0.0001 (-0.0072 to +0.0063) | -0.0355 (-0.0508 to -0.0210) |

Alone they score 0.50 (placement), 0.55 (mode) and 0.65 (moving pitch) on all pairs. Every addition
lowers AUC or holds it, as on 14 maps.

## What could not be done

- The pro check of mouse sensitivity: no list of public settings for the 629 players exists in the repo.
- Part 1 transfer at K_max 8 (9 games), see above.
- Part 4 on all players: the half fits (peak 9.99 GB); the full set did not, as before.
