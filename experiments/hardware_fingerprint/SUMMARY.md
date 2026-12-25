# Client frame rate as a hardware fingerprint, on the 14 dev maps

Reproduce from the repo root (after `experiments/tick_features/run.py` and
`experiments/mouse_sensitivity/extract.py`, which build their caches):

```bash
uv run experiments/hardware_fingerprint/extract.py   # frame timestamps of the 14 maps into data/, a few minutes
uv run experiments/hardware_fingerprint/run.py       # estimates, stability, LAN check, identity test, under a minute
```

Same 14 maps (5 dev matches), 140 observations, pairs, seed-0 folds and 1,000 player bootstrap draws as
`experiments/tick_features/`. The measure and every choice are in the docstrings of `frames.py` and
`run.py`, committed before the full run. A second run wrote the same CSVs byte for byte.

**Button lag.** These numbers use the current extraction and will be rerun after the button timing fix
(#166).

## V1 rerun: fixed button timing

The rerun of [V1_RERUN.md](../V1_RERUN.md), on the tick tables re-extracted with command buttons, the
command-based habits and the V1 mouse sensitivity (`experiments/mouse_sensitivity/v1/estimates.csv`).
It lifts the button-lag caveat above. Same pairs, folds, seed and 1,000 bootstrap draws, and the same
frame timestamps in `data/` (not extracted again). `uv run experiments/hardware_fingerprint/run.py --v1`
writes the same file names in `v1/`.

| Test | Set | AUC before | AUC V1 | Change | vs without hardware before | vs without hardware V1 |
|---|---|---|---|---|---|---|
| all pairs (38 players) | hardware | 0.7080 (0.6270 to 0.7901) | 0.7080 (0.6270 to 0.7901) | +0.0000 |  |  |
| all pairs (40 players) | habits,buy + jump + movement + inspect + sensitivity | 0.9905 (0.9794 to 0.9984) | 0.9906 (0.9799 to 0.9985) | +0.0001 |  |  |
| all pairs (40 players) | habits,buy + jump + movement + inspect + sensitivity + hardware | 0.9822 (0.9688 to 0.9948) | 0.9822 (0.9689 to 0.9947) | +0.0000 | -0.0083 (-0.0176 to +0.0004) | -0.0085 (-0.0180 to +0.0003) |
| cross-match (10 players) | hardware | 0.4969 (0.3256 to 0.6685) | 0.4969 (0.3256 to 0.6685) | +0.0000 |  |  |
| cross-match (10 players) | habits,buy + jump + movement + inspect + sensitivity | 0.9772 (0.9475 to 0.9972) | 0.9767 (0.9465 to 0.9969) | -0.0005 |  |  |
| cross-match (10 players) | habits,buy + jump + movement + inspect + sensitivity + hardware | 0.9537 (0.9046 to 0.9929) | 0.9530 (0.9034 to 0.9929) | -0.0007 | -0.0235 (-0.0535 to -0.0015) | -0.0237 (-0.0536 to -0.0015) |
| transfer (4 players) | hardware | 0.4812 (0.1993 to 0.7572) | 0.4812 (0.1993 to 0.7572) | +0.0000 |  |  |
| transfer (4 players) | habits,buy + jump + movement + inspect + sensitivity | 0.9939 (0.9851 to 1.0000) | 0.9939 (0.9853 to 1.0000) | +0.0000 |  |  |
| transfer (4 players) | habits,buy + jump + movement + inspect + sensitivity + hardware | 0.9822 (0.9385 to 1.0000) | 0.9824 (0.9393 to 1.0000) | +0.0002 | -0.0116 (-0.0523 to +0.0022) | -0.0115 (-0.0514 to +0.0023) |

- **No conclusion changes.** The frame rate alone is identical (it reads no button), still at chance on
  cross-match and transfer, and adding it still lowers AUC in every set.
- **Files.** `v1/coverage.csv`, `v1/setups.csv` and `v1/stability.csv` are identical to the old ones,
  so the decision rule gives the same answer. `v1/estimates.csv` differs only in `counts_per_dx`,
  which comes from the mouse estimates. In `v1/lan.csv` only the Spearman correlation between frame rate
  and `counts_per_dx` moves (-0.2662 before, -0.2665 in V1).

**Before the button-timing fix.** Every other number in this summary comes from the old tables, in the
CSVs of this folder.

## Verdict

**On these demos the frame rate tracks the team's setup more than the player, so its identity value cannot
be judged here.** The decision rule fixed before the run says so: teammates on the same map differ less
(median change 0.052) than the same player across two matches (0.088). In the identity test it is at
chance on cross-match (AUC 0.497) and transfer (4 players, 0.481), and adding it lowers AUC in every set.
Judging it needs online demos, where each player brings their own PC: ordinary players, or our own
recorded games.

- **It describes the PC, not the player.** A player on a new PC changes it; a second person on the same
  PC keeps it. At LAN events the PC is often the organiser's.
- **Part of it is a setting.** 15 player-maps sit at exactly 400 frames per second, which looks like a
  frame cap (fps_max). A cap is a config value, like a key binding.

## The measure and why

Each user command carries `usercmd_input_history`: the last client frames before the command, each with
its client render time. Mechanics probes on a slice of one development map (iem-rio, mouz-vs-aurora
dust2), made before the choices were fixed and looking at no result, showed (details in the `frames.py`
docstring; the probes wrote no CSV, so no number is given here):

- At most 4 entries per command; almost always exactly 4 while alive, moving the mouse or not.
- Render times strictly increase; the gap between two entries of one command is a frame time. The gap to
  the next command is larger, because the cap drops the oldest frame or so of each command.
- The gaps cluster around a few values: frame pacing is uneven.
- `usercmd_mouse_dx` is not the count of the last frame (it matches on a minority of ticks). Its exact
  meaning is unknown, so the ratio of true counts to `mouse_dx` from `experiments/mouse_sensitivity/`
  rests on an unknown field.
- No command number, frame time or client tick field exists; ping is 0 at these LAN events.

So the measure is per-tick frames per second = 64 x (entries - 1) / (last render time - first render
time). It times frames directly. The #182 ratio is only compared: across player-maps its Spearman
correlation with the frame rate is -0.27 (`lan.csv`), weak and of the wrong sign for a frames-per-tick
count. The mouse polling rate is not estimated: no field times the mouse samples.

How sure: the timestamps are direct, and the reading "last frames of the command" fits every probe. It is
not confirmed against a game source. The estimate is a 75th percentile of per-tick values in quiet moments,
so it reads the top of the player's frame rate. A frame cap sets that top for some players.

## Coverage

Sampled ticks (every eighth tick, for memory) of alive players in the live phase (`coverage.csv`). The field
exists and is filled on every map and every build.

| Map | Build | Sampled live ticks | With a frame rate | With 4 entries |
|---|---|---|---|---|
| fokus-vs-aurora-m1-cache (blast-bounty) | 14172 | 141,899 | 100.0% | 97.2% |
| fokus-vs-aurora-m2-nuke (blast-bounty) | 14172 | 113,042 | 99.9% | 96.6% |
| fokus-vs-aurora-m3-dust2 (blast-bounty) | 14172 | 90,009 | 99.9% | 96.8% |
| fut-vs-spirit-m1-cache (esports-world-cup) | 14174 | 119,453 | 99.9% | 97.8% |
| fut-vs-spirit-m2-anubis (esports-world-cup) | 14174 | 167,059 | 100.0% | 97.5% |
| fut-vs-spirit-m3-ancient (esports-world-cup) | 14174 | 161,379 | 99.9% | 97.5% |
| fut-vs-spirit-m4-nuke (esports-world-cup) | 14174 | 100,089 | 99.9% | 95.2% |
| 3dmax-vs-heroic-m1-cache (iem-beijing) | 14178 | 117,141 | 99.9% | 94.7% |
| 3dmax-vs-heroic-m2-inferno (iem-beijing) | 14178 | 109,916 | 99.8% | 94.4% |
| 3dmax-vs-heroic-m3-dust2 (iem-beijing) | 14178 | 104,665 | 99.9% | 95.8% |
| mouz-vs-aurora-m1-dust2 (iem-rio) | 14141 | 107,299 | 99.9% | 92.1% |
| mouz-vs-aurora-m2-mirage (iem-rio) | 14141 | 120,039 | 99.8% | 96.1% |
| heroic-vs-gentle-mates-m1-inferno (pgl-astana) | 14160 | 105,865 | 100.0% | 98.4% |
| heroic-vs-gentle-mates-m2-mirage (pgl-astana) | 14160 | 105,254 | 100.0% | 98.3% |

Estimates (`estimates.csv`): 7,193 to 11,338 sampled live ticks per player-map (min and median). 21 of the
140 player-maps have fewer than the 300 quiet ticks the estimate needs, so they have none. The others range
from 240 to 400 frames per second (median 308). Within a player-map the frame rate is spread: the 75th
percentile is 1.20 times the 25th (median over player-maps).

## Scene dependence

Median per-tick frame rate by scene, per player-map, then the median over player-maps (`estimates.csv`).
quiet: nobody within 1,000 units and no shot or hurt event within 1 s. combat: a shot or hurt event within
1 s. freeze: freeze time.

| Scene | Player-maps with 100 ticks | Median of the per-map medians (fps) |
|---|---|---|
| quiet | 138 | 283 |
| other | 140 | 282 |
| combat | 140 | 282 |
| freeze | 140 | 283 |

The frame rate barely moves with the scene: the median of ln(combat / quiet) is 0.0008. It drops by more
than 5% in combat for 26 of 138 player-maps (10th percentile -0.223). The estimate uses quiet ticks only.
Smokes are not in the event tables and are not covered.

## Stability

Change between two player-maps = |ln(fps_a / fps_b)|; 0.02 is a 2% difference (`stability.csv`).

| Pairs of player-maps | Pairs | Median change | 95th percentile | Same value (under 0.02) |
|---|---|---|---|---|
| same player, same match | 96 | 0.014 | 0.148 | 59% |
| same player, different matches | 47 | 0.088 | 0.286 | 9% |
| teammates, same map | 210 | 0.052 | 0.266 | 26% |
| opponents, same map | 263 | 0.073 | 0.332 | 11% |
| different players, different matches | 5,527 | 0.106 | 0.305 | 12% |

The same player is close within one match (median 0.014), but not across matches (0.088). Across matches
the player moves more than two teammates on the same map differ (0.052).

## LAN check

`lan.csv` and `setups.csv`. Share of the variance of ln(frame rate) over player-maps explained by:

- the match: 0.142, so the values do not all move together between events;
- the team within the match: 0.481;
- the player: 0.652.

The player explains more than the team, but a player is nested in one team per match here, and the
decision rule (teammates no further apart than the same player across matches) is met. The values look
like a team's setup at an event: one team has a median of 400, so at least 3 of its 5 players sit at the cap.

| Match | Team | Players | Median fps | Min | Max |
|---|---|---|---|---|---|
| blast-bounty | Aurora Gaming | 5 | 317 | 304 | 330 |
| blast-bounty | FOKUS | 5 | 302 | 286 | 330 |
| esports-world-cup | FUT Esports | 5 | 290 | 279 | 294 |
| esports-world-cup | Team Spirit | 5 | 400 | 304 | 400 |
| iem-beijing | 3DMAX | 5 | 320 | 285 | 346 |
| iem-beijing | HEROIC | 5 | 306 | 289 | 320 |
| iem-rio | Aurora Gaming | 5 | 308 | 293 | 348 |
| iem-rio | MOUZ | 5 | 307 | 293 | 329 |
| pgl-astana | Gentle Mates | 5 | 331 | 328 | 376 |
| pgl-astana | HEROIC | 5 | 345 | 335 | 400 |

## Identity test

Protocol of `experiments/tick_features/run.py` (`results.csv`). Hardware distance: |ln(fps_a / fps_b)|. Config
groups, left out of the behaviour-only set: buy (buy binds), jump (jump binding), sensitivity (a game
setting) and habits (it holds jump and weapon-switch counts that depend on scroll-wheel bindings, and
habits,buy is one distance). Behaviour-only = movement + inspect. Hardware has fewer genuine pairs because
21 player-maps have no estimate.

| Test | Features | AUC (95% CI) | detect@5% | Genuine pairs | With hardware minus without, AUC (95% CI) |
|---|---|---|---|---|---|
| all pairs | hardware | 0.708 (0.627-0.790) | 11% | 143 |  |
| all pairs | habits,buy + jump + movement + inspect + sensitivity | 0.991 (0.979-0.998) | 99% | 202 |  |
| all pairs | habits,buy + jump + movement + inspect + sensitivity + hardware | 0.982 (0.969-0.995) | 91% | 202 | -0.008 (-0.018 to 0.000) |
| all pairs | movement + inspect | 0.918 (0.889-0.950) | 70% | 202 |  |
| all pairs | movement + inspect + hardware | 0.895 (0.856-0.939) | 46% | 202 | -0.023 (-0.056 to +0.005) |
| cross-match | hardware | 0.497 (0.326-0.668) | 6% | 47 |  |
| cross-match | habits,buy + jump + movement + inspect + sensitivity | 0.977 (0.948-0.997) | 91% | 62 |  |
| cross-match | habits,buy + jump + movement + inspect + sensitivity + hardware | 0.954 (0.905-0.993) | 65% | 62 | -0.024 (-0.053 to -0.002) |
| cross-match | movement + inspect | 0.853 (0.754-0.936) | 43% | 62 |  |
| cross-match | movement + inspect + hardware | 0.787 (0.659-0.920) | 18% | 62 | -0.065 (-0.153 to +0.008) |
| transfer (4 players) | hardware | 0.481 (0.199-0.757) | 16% | 21 |  |
| transfer (4 players) | habits,buy + jump + movement + inspect + sensitivity | 0.994 (0.985-1.000) | 99% | 26 |  |
| transfer (4 players) | habits,buy + jump + movement + inspect + sensitivity + hardware | 0.982 (0.939-1.000) | 93% | 26 | -0.012 (-0.052 to +0.002) |
| transfer (4 players) | movement + inspect | 0.899 (0.858-0.992) | 71% | 26 |  |
| transfer (4 players) | movement + inspect + hardware | 0.798 (0.588-0.987) | 41% | 26 | -0.101 (-0.294 to +0.020) |


- With the best set plus sensitivity, hardware lowers AUC on every test. The cross-match interval is
  below zero (-0.024, -0.053 to -0.002).
- Without config features, hardware lowers movement + inspect on every test. The intervals reach zero.
- Comparisons on these 14 maps keep adding up across experiments, with no correction.

## Caveats

- 40 players, 5 LAN matches, 10 teams. Cross-match and transfer rest on 10 and 4 players.
- The reading of the history field comes from probes, not from a documented game source.
- Every number uses the current extraction and will be rerun after the button timing fix (#166).
