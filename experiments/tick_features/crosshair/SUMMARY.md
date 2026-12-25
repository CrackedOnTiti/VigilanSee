# Do placement and fire mode by distance improve identification?

No gain on the five development matches. The primary test compares different matches.
The all-pairs test includes within-match pairs and is an upper bound. We keep the reference from [the tick experiment](../SUMMARY.md).
The reference combines habits and buy, jump, movement and inspect. We leave its inputs unchanged.
These results use the tables and fingerprints from before the input correction in #166.
Only the new shooting groups use command input in the main comparison.

## V1 rerun: fixed button timing

The rerun of [V1_RERUN.md](../../V1_RERUN.md), on the tick tables re-extracted with command buttons and
the fingerprints rebuilt with `--command-buttons`. The script took the #166 path: btn_attack and
has_command from the same extraction. Same seed, folds and 1,000 bootstrap draws. The script has no
inline dependencies, so it ran with the versions above pinned:

```bash
uv run --no-project --python 3.12 --with demoparser2==0.42.2 --with pandas==3.1.1 --with numpy==2.5.5 \
  --with pyarrow==26.0.1 python experiments/tick_features/crosshair.py --ticks data/v1/ticks \
  --fingerprints data/v1/fingerprints --out data/v1/crosshair
```

The aggregate is committed as [v1/scores.csv](v1/scores.csv); `support.csv` stays private. The old
`scores.csv` was never committed. The numbers in brackets and in the "Before" column are copied from the
tables below, not from a CSV.

| AUC, V1 (before) | All | Cross-match | Transfer |
| --- | ---: | ---: | ---: |
| Reference | 0.9862 (0.9864) | 0.9594 (0.9601) | 0.9873 (0.9871) |
| Placement alone | 0.5317 (0.5317) | 0.4505 (0.4505) | 0.3939 (0.3939) |
| Mode by distance alone | 0.5454 (0.5454) | 0.5199 (0.5199) | 0.5060 (0.5060) |
| Moving pitch alone | 0.6145 (0.6145) | 0.6335 (0.6335) | 0.6355 (0.6355) |
| Reference + placement | 0.9712 (0.9712) | 0.9338 (0.9344) | 0.9482 (0.9477) |
| Reference + mode | 0.9691 (0.9694) | 0.9374 (0.9381) | 0.9475 (0.9468) |
| Reference + moving pitch | 0.9780 (0.9782) | 0.9449 (0.9458) | 0.9820 (0.9820) |
| Reference + all three | 0.9431 (0.9434) | 0.9015 (0.9022) | 0.9086 (0.9080) |

| Paired AUC change with all three, V1 | Change | 95% interval |
| --- | ---: | ---: |
| All | -0.0431 | -0.0624 to -0.0264 |
| Cross-match | -0.0579 | -0.0938 to -0.0266 |
| Transfer | -0.0787 | -0.1130 to -0.0293 |

| Variant | Cross-match AUC, V1 | Before |
| --- | ---: | ---: |
| Command, 5 degrees, 375 ms, 600 and 1,200 units | 0.9015 | 0.9022 |
| Stored attack flag | 0.8901 | 0.8902 |
| Require the cone on each shot | 0.9107 | 0.9114 |
| Also allow the last live position on a confirmed kill | 0.9024 | 0.9027 |
| 3 degrees | 0.9178 | 0.9194 |
| 8 degrees | 0.9013 | 0.9016 |
| 250 ms | 0.9015 | 0.9022 |
| 500 ms | 0.9015 | 0.9022 |
| 500 and 1,000 units | 0.8797 | 0.8807 |
| 700 and 1,400 units | 0.9055 | 0.9060 |

- **No conclusion changes.** Each new group alone gives the same AUC as before. Every addition still
  lowers AUC, and all three together still lower it on every test with the interval below zero.
- **Smaller points.** Adding moving pitch on cross-match gives -0.0145 (-0.0273 to -0.0044), adding only
  mode -0.0220 (-0.0460 to +0.0039). Transfer first ranks still fall from 12 to 9 out of 13 queries.
- **Engagements.** The engagement counts of every variant are the same as before (checked on the private
  `support.csv`).

**Before the button-timing fix.** Every other number in this summary comes from the old tables.

## Reproduce

Use the same tick tables and fingerprints as the 14-map tick experiment. Keep the matching raw demos in
`data/demos/<match>/<map_game>.dem`. For tables from before #166 the script reads the command bit from the raw demo.
With #166 tables it uses btn_attack and has_command from the same extraction and compares them
with legacy_btn_attack. A missing command breaks the press. The script rejects mixed generations.
Use fingerprints from the matching input generation. The script checks
the sorted list of fingerprint filenames against the development list before opening a demo. It does
not verify file contents. Use the original, unsplit files and keep the inputs fixed during a run.

From the repository root with the ML dependencies installed (Python 3.12, demoparser2 0.42.2):

```bash
python experiments/tick_features/crosshair.py
python -m pytest -q experiments/tick_features/tests
```

Use `--ticks`, `--fingerprints`, `--demos` and `--out` to change directories. The default output is
`data/crosshair/`. Keep the cache and per-player counts in `support.csv` private. Each row counts
engagements by class and distance band and moving ticks by player and map, for one variant.
Map numbers start at zero in sorted fingerprint order. The aggregate `scores.csv` gives AUC, detection
at 5% false alarms, player bootstrap intervals and transfer ranks. Rows with `added=True` compare
against the reference on the same pairs. Other rows measure one group on its own.

## Method

- Start with live shots from living players. Use the closest enemy by angle within a 5 degree half-angle.
  Estimate eye height at 64 units standing and 46 crouched. We do not check visibility. The selected
  enemy may be behind a wall. The angle uses the recorded view at the shot tick.
- After acquisition, keep the target while the same weapon fires under one uninterrupted press.
  Stop on release, a missing tick, target change, death, round change or a gap over 24 ticks (375 ms).
  A shot without a confirmed press can start a tap but cannot extend a sequence. This can overcount taps.
  Use bit 0 of usercmd_buttonstate_1. Compare with the stored attack flag because their timing differs
  on four maps (#166). We do not shift the input by a fixed number of ticks.
- Compare first-shot angle by weapon class (median and interquartile range). Compare shares of taps
  (1 shot), bursts (2 to 4) and sprays (5 or more) by starting distance. The bands are below 600,
  600 to below 1,200 and 1,200 units or more. Weapon mechanics also affect these choices.
- For moving pitch, compare the median and interquartile range of vertical view angle at speeds of
  at least 25 units/s. Exclude attack ticks and the five ticks centred on each shot. Missing commands
  count as inactive for this comparison.
- Average root mean square differences over shared classes or bands. For additions, standardise each
  distance outside both evaluated player folds and give each available group equal weight.
  Use seed 0, five player folds and 1,000 paired player bootstrap draws as in run.py.
  Transfer uses the all-pairs reference for standardisation.

## Results

The five matches give 140 player-map profiles for 40 players. Of 31,200 live shots across 21 firearms,
the command variant gives 7,062 engagements. Near, middle and far account for 2,013, 3,166 and 1,883.
The median profile has 14, 22.5 and 11 engagements in those bands. Some profiles lack near or far shots.
Rifles account for 3,680 engagements, pistols 2,827, SMGs 298, sniper rifles 256 and heavy weapons one.
The moving pitch summaries cover 9,669,801 player ticks.

| AUC | All | Cross-match | Transfer |
| --- | ---: | ---: | ---: |
| Reference | 0.9864 | 0.9601 | 0.9871 |
| Placement alone | 0.5317 | 0.4505 | 0.3939 |
| Mode by distance alone | 0.5454 | 0.5199 | 0.5060 |
| Moving pitch alone | 0.6145 | 0.6335 | 0.6355 |
| Reference + placement | 0.9712 | 0.9344 | 0.9477 |
| Reference + mode | 0.9694 | 0.9381 | 0.9468 |
| Reference + moving pitch | 0.9782 | 0.9458 | 0.9820 |
| Reference + all three | 0.9434 | 0.9022 | 0.9080 |

| Paired AUC change with all three | Change | 95% interval |
| --- | ---: | ---: |
| All | -0.0430 | -0.0623 to -0.0261 |
| Cross-match | -0.0579 | -0.0929 to -0.0276 |
| Transfer | -0.0791 | -0.1135 to -0.0295 |

Moving pitch alone separates some pairs. Adding it to the reference changes cross-match AUC by
-0.0142 (-0.0270 to -0.0046). Adding only mode gives -0.0220 (-0.0456 to +0.0025).
Transfer first ranks fall from 12 to 9 out of 13 queries with all three groups. Only four players
contribute transfer queries. Only ten players contribute positive cross-match pairs.

## Sensitivity

Change one setting at a time. Each AUC below includes the reference and all three groups.

| Variant | Engagements | Cross-match AUC |
| --- | ---: | ---: |
| Command, 5 degrees, 375 ms, 600 and 1,200 units | 7,062 | 0.9022 |
| Stored attack flag | 7,613 | 0.8902 |
| Require the cone on each shot | 7,144 | 0.9114 |
| Also allow the last live position on a confirmed kill | 7,651 | 0.9027 |
| 3 degrees | 5,595 | 0.9194 |
| 8 degrees | 8,345 | 0.9016 |
| 250 ms or 500 ms | 7,062 | 0.9022 |
| 500 and 1,000 units | 7,062 | 0.8807 |
| 700 and 1,400 units | 7,062 | 0.9060 |

The last live position requires a kill by this shooter with the same weapon at this tick, a victim
already marked dead and a live position exactly one tick earlier. This check stays separate from the
main result.

The cone trades coverage for ambiguity. The central bands give observations at all three ranges.
The gap has little room to act once a continuous press is required. We did not tune these choices
on a final test set. Each of the 62 positive cross-match pairs spans older and newer builds, compared
with 273 of 558 negative pairs. Match and build effects cannot be separated here. The intervals do
not account for selecting matches or comparing many variants.
