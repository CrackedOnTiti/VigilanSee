# Every usable map: the main results again, against the 250 maps

The 250-map run ([../full_dataset/SUMMARY.md](../full_dataset/SUMMARY.md)) used part of one dataset. This
folder takes every usable demo of the same dataset and revision, then reruns the best set, mouse
sensitivity, profile size and the weapon-cell test with their scripts and rules unchanged. Nothing here
decides which feature groups the core uses. Source, unchanged: `blanchon/opencs2_dataset_demo`, revision
`912a363098feec3f220e41d68634d2f71676c28b`, CC BY 4.0. Attribution, as the card asks: "HLTV CS2 Demos
Dataset", by blanchon. No SteamID is in any committed file.

## Data

- Selection ([selection_counts.csv](selection_counts.csv), rule in [../full_dataset/select.py](../full_dataset/select.py)
  `--all`): 1,935 of 1,988 demos have two rosters of 5 or 6; 0 held-out events.
- 5 files are one part of a split map (`-pN`), set aside before download ([products.csv](products.csv)):
  the pipeline takes one whole map per file. 1,930 maps listed in [manifest.csv](manifest.csv).
- Usable: 1,777 maps, 782 matches, 63 events, 1,465 players, 46 transfer players
  ([dataset_counts.csv](dataset_counts.csv)). Set aside by the 250-map team rule: 153, of them 33 from the
  250-map run ([manifest.csv](manifest.csv), status column). No map failed to download or extract
  ([stream_raw.csv](stream_raw.csv)).
- Kept per new map: events and demo tables, fingerprints, and each analysis's per-map output. The full tick
  table and the raw mouse and frame fields were deleted after, for disk ([stream.py](stream.py)).

## Pairs: what was subsampled

The protocol is unchanged (pair rules, 5 player folds, seed 0, 1,000 player draws). Each test is capped at
500,000 pairs by a seeded rule written in [../tick_features/run.py](../tick_features/run.py) before the run
([pairs.csv](pairs.csv)):

| Test | Genuine / impostor pairs, before cap | Kept | Players with a genuine pair, after (before) |
|---|---|---|---|
| all | 158,434 / 1,425,906 | 31.6%, same share each side | 1,323 (1,446) |
| cross-match | 145,904 / 1,313,136 | 34.3%, same share each side | 1,235 (1,284) |
| transfer | 2,432 / 4,734,109 | every genuine pair, 10.6% overall | 46 (46) |

Profile size runs on 150 players: every transfer player plus a seeded draw among players with 5 or more
maps ([rerun.py](rerun.py)). Its n x n matrices would not fit in memory for every player.

## Headline numbers (AUC, 95% interval; 250 maps, then every map)

| Result | Test | 250 maps | Every map | Genuine pairs (players), 250 then all |
|---|---|---|---|---|
| Best set (habits,buy + jump + movement + inspect) | all | 0.9868 (0.9825 to 0.9908) | 0.9880 (0.9864 to 0.9896) | 5,417 (620), 50,000 (1,323) |
| | cross-match | 0.9845 (0.9788 to 0.9897) | 0.9881 (0.9866 to 0.9897) | 3,750 (344), 50,000 (1,235) |
| | transfer | 0.9671 (0.9487 to 0.9824) | 0.9823 (0.9717 to 0.9893) | 671 (46), 2,432 (46) |
| Best set + sensitivity, gain | all | +0.0065 (+0.0033 to +0.0096) | +0.0063 (+0.0052 to +0.0073) | as above |
| | cross-match | +0.0075 (+0.0032 to +0.0114) | +0.0062 (+0.0051 to +0.0073) | |
| | transfer | +0.0145 (+0.0033 to +0.0259) | +0.0073 (-0.0001 to +0.0146) | |
| Cells: best + Layer 1, against best set | all | -0.0132 (-0.0160 to -0.0107) | -0.0117 (-0.0129 to -0.0107) | as above |
| | transfer | -0.0145 (-0.0239 to -0.0056) | -0.0094 (-0.0144 to -0.0054) | |
| Cells: Layer 2 alone, same map | all | 0.7987 (0.7753 to 0.8208) | 0.8640 (0.8567 to 0.8709) | 617, 8,897 (1,022) |
| Cells: drop after a team change, best set | transfer vs same team | -0.0165 (-0.0392 to +0.0035) | -0.0090 (-0.0185 to -0.0016) | 671, 2,432 |

Sources: [tick_features/results.csv](tick_features/results.csv),
[followups/mouse_sensitivity/results.csv](followups/mouse_sensitivity/results.csv),
[weapon_context/cells/](weapon_context/cells/) (results, paired, team_change), each next to the 250-map row in
[comparison/](comparison/) (with interval widths and their ratio). The cells test's best set equals the best
step on all three tests ([weapon_context/cells/check.csv](weapon_context/cells/check.csv)).

**What changes.** The best set and the sensitivity gain hold, with intervals 2.5 to 3.7 times narrower on
all and cross-match (width ratios in [comparison/](comparison/)), about 1.6 to 1.9 times on transfer. The transfer test still rests on the same 46 players. On it, the sensitivity gain now
reaches zero. Layer 1 still lowers the best set on every test. The drop after a team change, which included
zero on the 250 maps, is now below zero, and small.

**Rerun of the cells step.** The weapon-cell rules changed after the first run: a burst now needs shots
strictly under 0.5 s apart, and only shots on live, alive ticks count
([../weapon_context/SUMMARY_cells.md](../weapon_context/SUMMARY_cells.md), "Rerun"). The per-map records hold
the result of those rules, and the tick tables of the new maps were deleted after the stream. So
[cells_stream.py](cells_stream.py) downloaded and extracted every new map again, with the same checks, and
built the records with the current cells.py: 1,897 of 1,897 maps, none failed. The cells rows above are from
the rerun, on both sides. Layer 2 does not use shots and is unchanged. Layer 1 moved by at most 0.0031 AUC,
and no paired interval changed side of zero (first run: [results.csv](https://github.com/CrackedOnTiti/VigilanSee/blob/b71247ef4a4b58c02d024aa6c36b95c5425fe14d/experiments/full_dataset_all/weapon_context/cells/results.csv),
[paired.csv](https://github.com/CrackedOnTiti/VigilanSee/blob/b71247ef4a4b58c02d024aa6c36b95c5425fe14d/experiments/full_dataset_all/weapon_context/cells/paired.csv)). Best + Layer 2 on the same map stays above the best set: +0.0017 (+0.0012
to +0.0023) on all pairs, +0.0018 (+0.0013 to +0.0025) on cross-match, -0.0009 (-0.0036 to +0.0014) on
transfer ([weapon_context/cells/paired.csv](weapon_context/cells/paired.csv)).

## Profile size and flag threshold

Answers, rules of the 250-map follow-ups unchanged
([followups/profile_size/answers.csv](followups/profile_size/answers.csv)):

| K_max | Profile size, 250 maps | Every map (150 players) | Cut on t, 250 maps | Every map |
|---|---|---|---|---|
| 4 | 2 | 2 | 0.95 | 0.95 |
| 6 | 3 | 2 | 0.95 | 0.95 |
| 8 | 4 | 2 | 0.99 | 0.95 |
| 10 | not run | 3 | not run | 0.95 |

Every population up to K_max 10 holds at least 20 genuine games here; on the 250 maps, transfer at K_max 8
did not ([followups/profile_size/population.csv](followups/profile_size/population.csv)). On every usable map,
players with at least k = 10 maps: 712 (all), 636 (cross-match), 17 (transfer)
([followups/profile_size/eligible.csv](followups/profile_size/eligible.csv)). The answer for K_max 6 and 8
moves down to 2: on cross-match the gain of k = 2 over k = 1 is now above zero for K_max 4 to 8, where on
the 250 maps its interval reached below zero ([comparison/profile_curve.csv](comparison/profile_curve.csv)).
For K_max 10 it is +0.0028 (-0.0001 to +0.0054), so the rule gives 3
([followups/profile_size/profile_curve.csv](followups/profile_size/profile_curve.csv)).

**Rerun after a sensitivity join fix.** The first run of this step read the 250-map sensitivity estimates and
joined them after the subsample, so 501 of the 2,191 observations had a step. The rerun joins this run's
estimates on the whole roster: 2,191 of 2,191
([followups/profile_size/sensitivity_join.csv](followups/profile_size/sensitivity_join.csv)). Before and
after, per K_max ([comparison/profile_rerun.csv](comparison/profile_rerun.csv), from
[profile_rerun.py](profile_rerun.py)):

| K_max | Profile size, before / after | Cut on t | Genuine games flagged, cross-match, before / after | Transfer, before / after |
|---|---|---|---|---|
| 4 | 2 / 2 | 0.95 / 0.95 | 0.0526 / 0.0550 | 0.1178 / 0.1178 |
| 6 | 2 / 2 | 0.95 / 0.95 | 0.0534 / 0.0544 | 0.0820 / 0.0820 |
| 8 | 2 / 2 | 0.95 / 0.95 | 0.0542 / 0.0548 | 0.0485 / 0.0437 |
| 10 | 2 / 3 | 0.95 / 0.95 | 0.0548 / 0.0530 | 0.0315 / 0.0236 |

The shares are at the answer's profile size and cut. The distance check AUC moves from 0.9862 to 0.9910 on
all and from 0.9855 to 0.9905 on cross-match, closer to the mouse step's 0.9943 and 0.9944
([followups/profile_size/distance_check.csv](followups/profile_size/distance_check.csv)).

## Readings taken

- The held-out guard is kept ("singapore", "major", "heldout"). It removed no demo.
- A map of the 250-map run set aside there stays set aside. Team names come only from rosters named by
  their own demo, and every map without a demo team name is named again at each checkpoint, so the result
  does not depend on when checkpoints ran ([../full_dataset/manifest.py](../full_dataset/manifest.py)).
- The intervals are over players. They do not include the variance of the pair subsample.
- `transfer_ranks.csv` is not committed: with the cap, a query's candidates are a sample.

## Reproduce

From the repo root: `uv run experiments/full_dataset/select.py --all`, `uv run
experiments/full_dataset_all/stream.py`, `uv run experiments/full_dataset_all/checkpoint.py`, then `uv run
experiments/full_dataset_all/rerun.py STEP` for best, mouse, profile, cells and compare, and `cells_stream.py`
(before cells), `pairs.py`,
`eligible.py`, `profile_rerun.py`.
