# Profile size and flag threshold for the beta, on the 14 dev maps

Reproduce from the repo root, after the V1 runs of `tick_features` and `mouse_sensitivity`
([V1_RERUN.md](../V1_RERUN.md)):

```bash
uv run experiments/profile_size_threshold/run.py   # about 15 s; a second run wrote the same CSVs
```

Files: [population.csv](population.csv), [profile_curve.csv](profile_curve.csv),
[thresholds.csv](thresholds.csv), [distance_check.csv](distance_check.csv). Aggregates only, no player.

## Question

1. How many past maps must a player's profile hold before the typicality score is reliable?
2. At which typicality score should the beta flag a game as "probably not the account owner", and how
   many genuine games from another match does that flag?

## Fixed choices

All are in the `run.py` docstring, committed before the run. Only the map counts per player and match were
looked at first.

- **Data and distance.** V1 inputs. The equal-weight best set plus sensitivity (habits,buy, jump,
  movement, inspect, sensitivity), standardised per pair of folds as in `experiments/typicality/`. On the
  sampled pairs it gives the AUC of `mouse_sensitivity/v1/results.csv` exactly (`distance_check.csv`).
- **Profiles.** Profile distance = mean of the distances from the scored game to k of the player's maps.
  Cross-match first: profile maps from other matches only. All second: any other map. Profiles are
  nested: k + 1 adds one map to the profile of size k.
- **Constant population.** K_max is the largest k with at least 20 genuine scored games. Only games whose
  player has K_max eligible maps are scored, against their own player and every other selected player
  with K_max eligible maps. Every k uses the same trials and the same reference population.
- **Score.** Typicality t against a pooled reference of genuine profiles of players outside the trial's
  folds. Shown value 1 - t. A game is flagged when t is above 0.90, 0.95 or 0.99, that is when the shown
  value is below 0.10, 0.05 or 0.01. I read "0.90 on the shown value scale" as these cut-offs of
  `typicality/typicality.csv`, which are on t; on 1 - t itself, a flag below 0.90 would flag most genuine
  games.
- **Protocol.** Seed 0, 5 player folds, 1,000 player bootstrap draws, 95% intervals.
- **Answer rules.** Profile size: the smallest k whose cross-match AUC gain over k = 1 has an interval
  above zero. Threshold: the lowest cut-off whose cross-match false-alarm interval ends at or below 10%.

## Population

`population.csv`: cross-match keeps K_max = 3, with 20 scored games and 180 impostor trials from 10
players (only 2 games reach k = 4). All keeps K_max = 4, with 51 scored games and 459 impostor trials
also from 10 players (6 games reach k = 5). The pooled reference holds 10 to 18 genuine
profiles per pair of folds on cross-match and 25 to 46 on all (`profile_curve.csv`).

## Profile size

AUC and detect@5% of the typicality score, the paired AUC difference against k = 1 on the same trials,
and the AUC of the profile distance (95% intervals):

| Variant | k | Typicality AUC | detect@5% | AUC vs k = 1 | Distance AUC |
|---|---|---|---|---|---|
| cross-match | 1 | 0.957 (0.887 to 1.000) | 0.928 (0.000 to 1.000) |  | 0.978 (0.943 to 1.000) |
| cross-match | 2 | 0.970 (0.907 to 1.000) | 0.944 (0.000 to 1.000) | +0.013 (+0.000 to +0.037) | 0.992 (0.976 to 1.000) |
| cross-match | 3 | 0.967 (0.909 to 1.000) | 0.906 (0.000 to 1.000) | +0.010 (-0.014 to +0.039) | 0.991 (0.975 to 1.000) |
| all | 1 | 0.969 (0.914 to 1.000) | 0.832 (0.000 to 1.000) |  | 0.984 (0.950 to 1.000) |
| all | 2 | 0.989 (0.966 to 1.000) | 0.985 (0.942 to 1.000) | +0.020 (+0.000 to +0.054) | 0.999 (0.997 to 1.000) |
| all | 3 | 0.988 (0.965 to 1.000) | 0.994 (0.853 to 1.000) | +0.019 (-0.000 to +0.053) | 0.999 (0.995 to 1.000) |
| all | 4 | 0.989 (0.967 to 1.000) | 0.996 (0.943 to 1.000) | +0.020 (-0.000 to +0.054) | 0.999 (0.998 to 1.000) |

**Answer: not established on this data.** On cross-match the gain of k = 2 over k = 1 (+0.013) has an
interval that starts at exactly zero, and k = 3 crosses zero. On all, every gain over k = 1 also reaches
zero. The rows are now the same games, so this is not a change of population. With 20 genuine games
from 10 players, the intervals are too wide to show a gain of this size. A one-map profile from another
match already gives a typicality AUC of 0.957.

## Flag threshold

Cross-match, same population: share of genuine scored games flagged (false alarms) and of impostor
trials flagged (detection), with 95% intervals (`thresholds.csv`):

| k | Flag when t > | Shown value below | False alarms, genuine (20 games) | Detection, impostors (180 trials) |
|---|---|---|---|---|
| 1 | 0.90 | 0.10 | 5.0% (0.0 to 16.7%) | 90.0% (74.0 to 100.0%) |
| 1 | 0.95 | 0.05 | 5.0% (0.0 to 16.7%) | 80.0% (57.1 to 100.0%) |
| 1 | 0.99 | 0.01 | 5.0% (0.0 to 16.7%) | 80.0% (57.1 to 100.0%) |
| 2 | 0.90 | 0.10 | 10.0% (0.0 to 33.3%) | 99.4% (96.6 to 100.0%) |
| 2 | 0.95 | 0.05 | 5.0% (0.0 to 16.7%) | 94.4% (83.1 to 100.0%) |
| 2 | 0.99 | 0.01 | 5.0% (0.0 to 16.7%) | 94.4% (83.1 to 100.0%) |
| 3 | 0.90 | 0.10 | 10.0% (0.0 to 25.0%) | 99.4% (96.6 to 100.0%) |
| 3 | 0.95 | 0.05 | 5.0% (0.0 to 16.7%) | 90.6% (73.4 to 100.0%) |
| 3 | 0.99 | 0.01 | 5.0% (0.0 to 16.7%) | 90.6% (73.4 to 100.0%) |

**Answer: not established on this data.** At k = 1, every cut-off flags 5.0% of genuine games, one
game of 20, with an interval up to 16.7%. No cut-off has an upper limit at or below 10%. 0.95 and 0.99
flag the same games at every k: with at most 18 reference profiles, t steps by at least 1/18, so both mean
t = 1, "further than every reference profile". With n reference profiles, 0.95 and 0.99 only differ once
n is above 20, and 0.99 only differs from t = 1 once n is above 100.

**Same-day references.** The distances are standardised on the 'all' sampled pairs, which are mostly
pairs of the same match, so the same day (`experiments/tick_features/SUMMARY.md`). The cross-match
reference holds profiles from other matches, but only from 10 players of these 5 matches. False alarms
on games from other days and other players may be higher than these numbers.

## Limits

10 players and 5 matches. The bootstrap resamples the 40 players; only the 10 selected carry weight.
Many impostors tie at t = 1, the top of the scale, so detect@5% of the typicality score is unstable: its
interval runs from 0 to 1 on cross-match. The profile distance, which has no ties at the top, does not
show this.
