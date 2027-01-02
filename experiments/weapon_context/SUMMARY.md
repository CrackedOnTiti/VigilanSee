# Weapon context: role as a fingerprint, behaviour within a weapon class

## Question

A player does not play the same way with an AWP as with an AK. The behaviour features pool every tick of
a map, whatever the weapon. Three questions: is the role itself (what a player holds and buys) a
fingerprint? Do movement, habits and inspect identify better when compared within one weapon class? Does a
change of role explain part of the behaviour drop after a team change found in the follow-ups
([../full_dataset/followups/SUMMARY.md](../full_dataset/followups/SUMMARY.md), Part 3)?

## Method

The 250 maps, 629 players and 46 transfer players of `experiments/full_dataset/`
([../full_dataset/dataset_counts.csv](../full_dataset/dataset_counts.csv)), with the same
observations, pairs, folds, seed 0 and 1,000 player draws as `experiments/tick_features/`. Every rule is
in the docstring of [run.py](run.py), committed before the run:

- Weapon classes from `ticks.weapon`: sniper, rifle, smg, pistol, heavy, other (knives, grenades, C4,
  Zeus). Every name seen maps to one class ([results/weapon_classes.csv](results/weapon_classes.csv)).
  Conditioning uses sniper, rifle and the rest pooled.
- A cell (player, map, class) needs 60 s of live, alive ticks over 3 rounds. Otherwise it takes the
  player's pooled value on that map.
- Role group: share of live time per class, share of rounds with a sniper (held in freeze time or the
  first 20 s: the tick tables have no purchase event), weapon switches per round.
- Habits are recomputed from the tick tables, so conditioned and unconditioned habits share one code.
  "U" is the best set with these habits and buy as its own group; "C" is U with habits, movement and
  inspect computed per class. Jump, buy and sensitivity are unchanged.

The best set comes out as published on all three tests ([results/check.csv](results/check.csv)).
The tick habits match the demo habits closely: Pearson correlation 0.98 or more on 11 of 12 columns,
0.79 for crouch ([results/habits_check.csv](results/habits_check.csv)).

Fallbacks to the pooled value, over 2,501 player-maps ([results/fallback.csv](results/fallback.csv)):
sniper 1,972 (78.8 %), rifle 37 (1.5 %), rest 1 (0.04 %). Splitting by class keeps a median 99.6 % of the
movement transitions ([results/movement_kept.csv](results/movement_kept.csv)).

## Results

AUC with 95 % intervals ([results/results.csv](results/results.csv)) and paired differences on the same
pairs ([results/paired.csv](results/paired.csv)).

| Set | All | Cross-match | Transfer |
|---|---|---|---|
| role alone | 0.7153 | 0.7173 | 0.6995 |
| best set | 0.9868 | 0.9845 | 0.9671 |
| U (unconditioned) | 0.9849 | 0.9824 | 0.9637 |
| C (conditioned) | 0.9658 | 0.9626 | 0.9546 |
| best set + sensitivity | 0.9934 | 0.9919 | 0.9815 |
| C + sensitivity | 0.9807 | 0.9785 | 0.9725 |

| Paired difference | All | Cross-match | Transfer |
|---|---|---|---|
| best set + role vs best set | -0.0051 (-0.0069 to -0.0034) | -0.0048 (-0.0070 to -0.0026) | -0.0088 (-0.0161 to -0.0024) |
| C vs U | -0.0191 (-0.0258 to -0.0133) | -0.0198 (-0.0279 to -0.0127) | -0.0091 (-0.0260 to +0.0060) |
| C + role vs U | -0.0283 (-0.0354 to -0.0222) | -0.0287 (-0.0374 to -0.0213) | -0.0255 (-0.0466 to -0.0075) |
| C vs U, both with sensitivity | -0.0114 (-0.0159 to -0.0076) | -0.0121 (-0.0175 to -0.0074) | -0.0056 (-0.0181 to +0.0051) |
| best set + role vs best set, with sensitivity | -0.0027 (-0.0039 to -0.0016) | -0.0027 (-0.0041 to -0.0014) | -0.0057 (-0.0107 to -0.0016) |

Per group, conditioned against pooled (cross-match): habits 0.8498 against 0.8481, inspect 0.8446 against
0.8121, movement 0.7883 against 0.8737. On transfer: habits 0.8403 against 0.8191, inspect 0.8067 against
0.7492, movement 0.7664 against 0.8308.

Team changes ([results/team_change.csv](results/team_change.csv),
[results/transfer_roles.csv](results/transfer_roles.csv)). The main class changed for 7 of the 46 transfer
players (90 transfer genuine pairs, 53 same-player pairs); 39 kept it. Drop = transfer AUC minus same-player
cross-match AUC:

| Group | Main class changed (7) | Unchanged (39) | All 46 |
|---|---|---|---|
| behaviour, unconditioned | -0.0552 (-0.1172 to -0.0201) | -0.0424 (-0.0909 to +0.0002) | -0.0443 (-0.0869 to -0.0060) |
| behaviour, conditioned | -0.0495 (-0.1531 to -0.0035) | -0.0152 (-0.0462 to +0.0132) | -0.0200 (-0.0458 to +0.0046) |
| U | -0.0256 (-0.0577 to -0.0075) | -0.0197 (-0.0454 to +0.0014) | -0.0206 (-0.0434 to -0.0020) |
| C | -0.0245 (-0.0737 to +0.0001) | -0.0016 (-0.0202 to +0.0145) | -0.0053 (-0.0202 to +0.0084) |

Observations, not conclusions:

- Role alone identifies above chance (0.70 to 0.72) but adding it lowers the best set on all three tests,
  with intervals below zero, with or without sensitivity.
- Conditioning lowers the set on all and cross-match. Inspect gains from it, habits barely moves, and
  movement loses the most. On transfer the difference holds zero.
- The conditioned behaviour groups drop less after a move than the pooled ones, for all 46 players.
  Their AUC on the same-player pairs is lower too, so part of the smaller drop is a lower starting point.
- The players whose main class changed drop more in both versions. Seven players give wide intervals.

## What it does not cover

- The main class counts knife time in "other". Five of the seven "changed" players move to or from
  "other", and their sniper share changes less than the label suggests (transfer_roles.csv). A rule on
  the sniper share alone was not fixed before the run, so it is not reported.
- Sniper rounds are a proxy for sniper buys: a kept or picked-up sniper also counts.
- 79 % of the sniper cells fall back to pooled values, so the sniper class mostly repeats the pooled
  distance. Other thresholds, weights per class or a class-weighted mean were not tried.
- Only `ticks.weapon` is used; the weapon names of shot, hurt and kill events are not.
- Pros only. No held-out map is read.

## Reproduce

From the repo root, after `experiments/tick_features/run.py --full-dataset` has built its cache and
`experiments/mouse_sensitivity/run.py --full-dataset` has written its estimates:

```bash
uv run experiments/weapon_context/run.py inventory
uv run experiments/weapon_context/run.py extract --workers 3   # cells in data/weapon_context/, not committed
uv run experiments/weapon_context/run.py score
```
