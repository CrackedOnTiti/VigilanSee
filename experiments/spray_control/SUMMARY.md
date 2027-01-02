# Spray control through the eighth shot (#161)

A pilot on the 14 development maps. Can we read mouse movement during a spray?
Does the same player's curve repeat across matches at similar settings?

## Results

[Counts by rifle](counts.csv). We found 833 sprays with at least eight shots
(442 AK-47, 196 M4A4, 195 M4A1-S). Of 61,935 nonzero pitch and yaw changes,
383 were more than 0.15 step from a whole number of steps. All misses came from
23 sprays on three player-map profiles where the angular step changed. A profile
can contribute to several weapons. The total counts it once.

With separate steps for each period, no change missed the grid. Using the periods
in reverse order gave 926 misses on those 23 sprays. This is a retrospective
check. It cannot tell us why the step changed. Recoil recorded on the same grid
would also pass. We still need a controlled recording in game.

[Four AK-47 comparisons](comparisons.csv). The same player's curve was closer
than the median replacement in two of four cases. Three cases had only one
replacement each. We need more repeat players and comparable duels before
testing whether spray adds information to the current features. No AUC here.

## Method

Take the first eight shots in a live round while the player is alive, holds
attack continuously with a command on each tick and keeps the same rifle.
Require one fewer round of ammunition at each shot and gaps of 1 to 10 ticks.
Wrap yaw at 180 degrees. Use the [whole-map steps](../mouse_sensitivity/estimates.csv)
as the baseline for both axes.

Compare the first and last 500 quiet changes on even rounds (zero-based),
separately per axis. Keep live, consecutive ticks away from shots by more
than 64 ticks, excluding scoped weapons, pitch near the clamp and changes
above two degrees. Flag a difference above 1% on either axis. For the three
flagged profiles, we chose breaks after inspecting quiet movement. New periods
start at round 8 on Cache, 10 and 11 on Inferno and 10 on Mirage (one-based).
Fit one step for both axes per period from the first 500 quiet changes
(pitch then yaw), rounded to five decimal places.

Exclude the flagged profiles for the AK comparison. Sum rounded pitch steps
between each pair of shots. Take the median of each of the seven coordinates
over at least three sprays per player and match. Compare two matches by mean
absolute difference. Replace either player with someone in that match whose
median step differs by a factor of at most 1.05 from the replaced player's.
Each row reports the number of replacements, the two distances in steps and
whether the original distance was strictly smaller. No random sampling.

## AK-47 with the same pitch step in both matches

The [matched comparison](matched.csv) uses a separate selection of 27 public
demos from six pairs of matches. We chose whole matches on build 14141 with
different dates, a shared arena and returning players. The pairs share no
players. This favours common sensitivity settings. It does not estimate how
often we could score a player in the full corpus.

Use the same eight-shot rule. Fit pitch and yaw on each map with the
[mouse sensitivity experiment](../mouse_sensitivity/sensitivity.py).
Drop sprays on maps where the step changed or could not be checked for that
player. This leaves 997 of 1,003 AK sprays. For the comparison, exclude the
player from the whole match pair if either map check failed anywhere in it.

The returning player must have one pitch step across both matches. A
replacement must have the same step on every map of their match, rounded
to six decimal places, and be absent from the opposite roster. Require at
least one replacement on each side. Replace one side at a time and compare
the original distance to the median of all replacement distances. Each
returning player counts once. We sum the seven absolute differences here.
Dividing every distance by seven would give the same ordering.

With three sprays per player per match, the original player was closer in
4 of 10 comparisons, with no ties. The same count was 4 of 12 with two
sprays, 4 of 9 with four and 4 of 8 with five. Players can share controls,
matches and teams. These comparisons are too few and too dependent to fit
a new feature or claim a gain over the current set. Matching the pitch
step addresses one confound. It does not isolate recoil or duel context.

## Reproduce

Use Python 3.12 with demoparser2 0.42.2, NumPy 2.5.5, pandas 3.1.1,
PyArrow 26.0.1 and pytest. Run from the repository root. Use a separate
directory containing only the five development matches and a fresh output
directory. The pilot checks the list of 14 map names against a fixed digest.
Keep demos, tick tables and individual estimates outside the repository.

```bash
python ml/ticks/extract_ticks.py /path/to/dev-demos --out /path/to/dev-ticks --workers 2
python -m experiments.spray_control.pilot /path/to/dev-ticks --out /tmp/rifle-pilot
python -m pytest -q experiments/spray_control
```

For the second check, use the [pinned manifest](https://github.com/CrackedOnTiti/VigilanSee/blob/c7038c669da447224173247432be2ca9a3fb7b47/experiments/full_dataset_all/manifest.csv)
and the [HLTV CS2 Demos Dataset by blanchon](https://huggingface.co/datasets/blanchon/opencs2_dataset_demo/tree/912a363098feec3f220e41d68634d2f71676c28b)
(CC BY 4.0). The aggregate counts and comparisons are derived from that
dataset. Use only the zero-based rows in MATCHES in [matched.py](matched.py).
Keep each demo under its manifest file_path relative to the local root.
The script checks the manifest and demo hashes before parsing. Neither
pilot uses the Singapore holdout. Both use fixed selections with no random
draws. Only the aggregate CSV is written.

```bash
PYTHONPATH=ml/ticks python -m experiments.spray_control.matched /path/to/manifest.csv /path/to/root > /tmp/matched.csv
cmp /tmp/matched.csv experiments/spray_control/matched.csv
```
