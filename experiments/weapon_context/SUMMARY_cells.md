# Weapon cells: a profile per weapon class and per map x side x class

**Rerun on 2 January 2027.** Two rules of Layer 1 changed (see "Rerun" below): a burst now needs shots
strictly under 0.5 s apart, and only shots on live, alive ticks count. Layer 2 does not use shots, and its
numbers are unchanged. Layer 1 moved by at most 0.0162 AUC. The conclusions hold, with one exception:
on transfer, best + Layer 1 SMG is no longer below zero (its interval now reaches +0.0008).

## Question

The first weapon-context test ([SUMMARY.md](SUMMARY.md)) compared weapon classes pooled over maps and
sides. Thierry's idea is narrower: a player plays each weapon in his own way on a given map and side, and
repeats it whatever his team. So a profile has two layers. Layer 1: how he acts with a class, across maps.
Layer 2: per cell (map x side x class), where he goes and where he fights. A game is compared only on
what it shares with the profile, with a fallback when a cell is thin. Does either layer add to the best
set, and does it hold after a team change?

## Method

The 250 maps, 629 players and 46 transfer players of `experiments/full_dataset/`
([../full_dataset/dataset_counts.csv](../full_dataset/dataset_counts.csv)). Same observations, pairs, folds,
seed 0 and 1,000 player draws as `experiments/tick_features/`. The best set comes out as published on all
three tests ([cells/check.csv](cells/check.csv)). Every rule is in the docstring of [cells.py](cells.py),
committed before the run. Positions, angles, weapons, buttons and events only.

- Classes: the table of the first test. Knife, grenades, C4 and Zeus ("other") make no cell and are never
  a main class.
- Layer 1, per class: distance to the victim at each damage dealt and taken, speed and crouch at each
  shot, shots per burst (shots less than 0.5 s apart: a gap of exactly 0.5 s starts a new burst), time
  from round start to first damage; for the sniper, still and moving time while holding it.
  Jensen-Shannon distance per block, averaged. Shots count only on live, alive ticks, the same ticks as
  the presence counts.
- Layer 2, per cell: occupancy and fight positions on a 256-unit x, y grid, and opening routes with the
  method of `tick_features`, kept per side and per round's main class. Only same-map pairs.
- A level needs 3 rounds and 30 s of its own ticks. Fallback chain: cell, then map x side, then map. Each
  used level is blended into its parent with w = n / (n + 2), n in rounds.
- Reading taken: the protocol compares one map with another, so a "profile" is one observation, and its
  "pooled" level is its whole map. Layer 1 falls back from the class to the five classes pooled.
- A pair is scored on the classes (Layer 1) or cells (Layer 2) both hold. A pair with none is scored on
  the pooled level only ([cells/no_shared.csv](cells/no_shared.csv): 42 of 54,170 pairs for Layer 1 on
  all pairs, 15 of 17,601 same-map pairs for Layer 2).
- Sniper players: at least 30% of their class time with a sniper. Per-class rows need 20 genuine pairs.

## Results

All AUCs in [cells/results.csv](cells/results.csv), paired gains in [cells/paired.csv](cells/paired.csv).
Tests: all pairs / cross-match / transfer.

| Set | Pairs (genuine, players) | AUC | Paired gain over the best set (95% interval) |
|---|---|---|---|
| Layer 1 alone | 5,417 / 3,750 / 671 (620 / 344 / 46) | 0.5800 / 0.6042 / 0.6205 | |
| best + L1 | same | | -0.0132 (-0.0160 to -0.0107) / -0.0121 (-0.0156 to -0.0090) / -0.0145 (-0.0239 to -0.0056) |
| best + L1, with sensitivity | same | | -0.0067 / -0.0063 / -0.0079, all intervals below zero |
| Layer 2 alone, same map | 617 / 617 / 101 (253 / 253 / 41) | 0.7987 / 0.8144 / 0.7093 | |
| best + L2, same map | same | | -0.0001 (-0.0019 to +0.0015) / +0.0003 (-0.0012 to +0.0019) / -0.0020 (-0.0066 to +0.0027) |
| best + L2, with sensitivity | same | | +0.0007 / +0.0009 / +0.0047, all intervals include zero |
| best + L1 + L2, same map | same | | -0.0140 (-0.0189 to -0.0096) / -0.0093 (-0.0133 to -0.0057) / -0.0178 (-0.0298 to -0.0067) |
| best + L1 + L2, with sensitivity | same | | -0.0066 / -0.0041 below zero; transfer -0.0028 (-0.0156 to +0.0139) |

- **Layer 1 does not identify** (AUC 0.5800 to 0.6205) and lowers the best set on every test, with and without
  sensitivity.
- **Layer 2 identifies on its own** on the same map. Routes are its strongest part (0.8234 / 0.8175 /
  0.7206), then occupancy (0.7910 / 0.7968 / 0.6894), then fight positions (0.6194 / 0.6507 / 0.5948).
  Added to the best set, it changes nothing measurable: every interval includes zero.
- **Per class** (rows "both pass": both observations pass the minimum at that class). Counts per class in
  [cells/class_counts.csv](cells/class_counts.csv).
  - Rifle, every player: best + Layer 1 rifle -0.0171 / -0.0170 / -0.0201, below zero; best + Layer 2
    rifle -0.0006 / -0.0004 / -0.0021, intervals include zero (583 / 583 / 98 genuine pairs).
  - Sniper players only (102 / 56 / 7 players in genuine pairs): best + Layer 1 sniper -0.0124 / -0.0123,
    below zero; transfer -0.0084 (-0.0234 to +0.0011) on 110 genuine pairs. Layer 2 sniper: +0.0025 (-0.0016 to +0.0080) / +0.0020
    (-0.0051 to +0.0085), on 104 genuine pairs and 39 players.
  - SMG: Layer 1 only (366 / 245 / 29 genuine pairs), below zero on all pairs and cross-match. On
    transfer -0.0367 (-0.0679 to +0.0008), on 29 genuine pairs: the interval includes zero. Pistol: Layer 1 below zero
    on all three; Layer 2 -0.0016 / -0.0005 / -0.0036, with intervals that reach or include zero.

### Cells and fallback

Per observation and class ([cells/fallback.csv](cells/fallback.csv), 2,501 observations). Layer 1:
observations holding the class, and how many pass at the class level. Layer 2: cells held on T and CT,
and how many use the cell, map x side or map level.

| Class | Layer 1 held, class level | Layer 2 T: held, cell / map x side / map | Layer 2 CT: held, cell / map x side / map |
|---|---|---|---|
| sniper | 1,146, 537 | 769: 297 / 469 / 3 | 878: 438 / 439 / 1 |
| rifle | 2,499, 2,472 | 2,463: 2,272 / 176 / 15 | 2,410: 2,107 / 295 / 8 |
| smg | 1,697, 551 | 954: 124 / 827 / 3 | 1,307: 242 / 1,058 / 7 |
| pistol | 2,500, 2,491 | 2,500: 2,099 / 371 / 30 | 2,499: 1,974 / 495 / 30 |
| heavy | 57, 3 | 3: 0 / 3 / 0 | 56: 2 / 53 / 1 |

### Team changes

[cells/team_change.csv](cells/team_change.csv), same rule as the follow-ups, Part 3: transfer pairs
against the same players' cross-match pairs inside one team. Drop = transfer AUC minus same-team AUC.

- Layer 1 (671 transfer genuine pairs from 46 players, 356 same-team ones from 39): +0.0123 (-0.0162 to
  +0.0481).
- Layer 2, same map (101 genuine pairs from 41 players, 61 from 28): 0.7093 against 0.8148, drop -0.1056
  (-0.1773 to -0.0315).
- Best set on the same pairs: -0.0165 (-0.0392 to +0.0035); same map -0.0045 (-0.0184 to +0.0082).
  The Layer 2 drop rests on 28 players on the same-team side.

## Rerun

The first run ([results.csv](https://github.com/CrackedOnTiti/VigilanSee/blob/41f0070d85402bb4ca3daf4bf05a0952af1f29f9/experiments/weapon_context/cells/results.csv), [paired.csv](https://github.com/CrackedOnTiti/VigilanSee/blob/41f0070d85402bb4ca3daf4bf05a0952af1f29f9/experiments/weapon_context/cells/paired.csv)) joined shots exactly
32 ticks (0.5 s) apart into one burst and counted shots after the round end. The rerun uses a strict
cut-off and only live, alive shots. Everything else is the same: pairs, folds, seed and draws. Each
row of [cells/results.csv](cells/results.csv) now has a layer: 1 or 2 on the per-class rows, none
elsewhere. All pairs / cross-match / transfer, AUC (95% interval), first run then rerun:

| Set | First run | Rerun |
|---|---|---|
| Layer 1 alone | 0.5815 (0.5679 to 0.5947) / 0.6056 (0.5893 to 0.6216) / 0.6182 (0.5795 to 0.6576) | 0.5800 (0.5663 to 0.5930) / 0.6042 (0.5883 to 0.6192) / 0.6205 (0.5805 to 0.6598) |
| Layer 2 alone, same map | 0.7987 (0.7753 to 0.8208) / 0.8144 (0.7921 to 0.8371) / 0.7093 (0.6387 to 0.7760) | unchanged |
| best + L2 minus best set, same map | -0.0001 (-0.0019 to +0.0015) / +0.0003 (-0.0012 to +0.0019) / -0.0020 (-0.0066 to +0.0027) | unchanged |
| best + L2 minus best set, with sensitivity | +0.0007 (-0.0009 to +0.0027) / +0.0009 (-0.0006 to +0.0028) / +0.0047 (-0.0027 to +0.0161) | unchanged |
| best + L2 sniper minus best set | +0.0025 (-0.0016 to +0.0080) / +0.0020 (-0.0051 to +0.0085) / under the floor | unchanged |

Best + Layer 2 stays within noise of the best set: every interval includes zero, before and after.
Of all the paired gains in [cells/paired.csv](cells/paired.csv), one interval changed side of zero:
best + Layer 1 SMG on transfer, from -0.0381 (-0.0688 to -0.0009) to -0.0367 (-0.0679 to +0.0008).

## What it does not cover

- **Too thin to say anything:** heavy (shotguns, machine guns): no pair passes the minimum at either layer.
  Layer 2 for SMG (11 / 11 / 2 genuine pairs) and Layer 2 sniper on transfer (17) are under the floor of 20.
  Sniper rows on transfer rest on 7 players.
- One map against one map: there is no multi-game profile, so the fallback never reaches other maps.
- No height: stacked floors share a grid bin. The shot events carry no target, so a burst is cut by time
  and weapon class only. No line of sight, map geometry, spray or recoil.
- Grid size, minimum, k and the burst gap were fixed before the run and not tuned. Other values may
  give other results.
