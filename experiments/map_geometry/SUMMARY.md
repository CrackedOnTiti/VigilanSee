# Static sight lines on Dust II

Use the triangle index for event checks during research. Keep it out of scoring until we have independent in-game observations. This is the pilot for [#160](https://github.com/CrackedOnTiti/VigilanSee/issues/160).

## Source and licence

We used the simplified collision mesh from [Awpy-data release 2000955](https://github.com/pnxenopoulos/awpy-data/releases/tag/2000955), published on 17 December 2026 and checked on 3 January 2027. The [reader](awpy_mesh.py) pins the size and SHA-256 of `geometry.zip` and reads the requested mesh in memory, Dust II by default. The [MIT licence](https://github.com/pnxenopoulos/awpy-data#licensing) covers the scripts. Valve owns the map assets. Keep the archive, geometry, coordinates and labels outside Git.

## Results

- [Dust II](dust2.csv). The index blocked 592 of 1,587 segments. Reversing each segment gave the same answer. A full scan agreed on the 20 sampled segments. Both methods use the same triangles and intersection test. Neither proves that a player could see their opponent.
- [Eye height](dust2.csv). Moving each eye up or down by two units changed 44 answers in at least one combination. We need to check player pose and the exact map revision.
- [Cost](dust2.csv). Building the index took 2.77 seconds. A query took 434 microseconds on average in the median warm batch. This is wall time on a shared WSL machine. It excludes loading and building. See the [synthetic comparison](../../docs/explanation/map-geometry.md) for the grid and the full scan.

## Repeat the checks

Run from this directory with Python 3.12. The synthetic and Dust II checks use the standard library. The tests need pytest. The damage check below uses the existing tick extractor.

```sh
python -m pytest -q *.py
python los_prototype.py
python mesh_index.py
```

The commands above use synthetic inputs. For Dust II, pass a path outside the checkout. The reader downloads the pinned archive if missing. It refuses a different digest.

```sh
python awpy_mesh.py /private/geometry.zip
python bench_lines.py /private/geometry.zip < /private/segments.csv
```

Use the header `ax,ay,az,bx,by,bz` and one pair of eye positions in world units per row. The private sample comes from the three Dust II games of the [crosshair pilot](../tick_features/crosshair/SUMMARY.md), before the button correction. At each engagement start we joined the shooter and selected opponent to the same live tick. We added 46 units to the crouched origin or 64 to the standing origin. This is a fixed workload for timing. Rebuilding engagements with newer button labels can change it.

The [benchmark](bench_lines.py) checks both directions, samples up to ten segments per answer with seed 160 for a full scan and times seven batches. The raw inputs stay private. Use the [blind check procedure](HAND_CHECK.md) for the next step.

## Which tick can we use for a lethal hit?

The [damage sample](damage.csv) is separate from the Dust II timing sample. We used 27 public demos on six maps from [blanchon's OpenCS2 demo dataset](https://huggingface.co/datasets/blanchon/opencs2_dataset_demo/tree/912a363098feec3f220e41d68634d2f71676c28b) (CC BY 4.0). These are aggregate counts from the sensitivity pilot, on one patch. The sample excludes Singapore.

We counted each positive AK damage row with an AK shot by the attacker on that tick. A kill with the same attacker, victim and tick marks a lethal row. A usable pair needs two live, living opponents in the same round as the event, finite positions and a horizontal direction between them.

- At the damage tick none of the 1,429 lethal rows had a usable pair. One tick earlier, 1,417 did. This recovers positions. It does not tell us that the attacker saw the victim.
- At that earlier tick the mesh blocked all rays in 30 of those 1,417 cases. A bullet can pass through cover.
- Of 2,817 rows with usable positions at both ticks, 18 changed from clear to blocked or the reverse. These are separate, nonlethal cases. They cannot estimate the error on lethal hits.

The [probe](damage.py) casts up to 12 rays from the attacker's eye to the target. It samples the centre at full, three-quarter, half and quarter eye height, then three-quarter and half height at offsets of 4 and 8 units on both sides. It uses the same eye heights as the timing check. A clear ray ends the search. These points approximate a body. They are not hitboxes.

### Repeat the damage check

Use the [pinned manifest](https://github.com/CrackedOnTiti/VigilanSee/blob/c7038c669da447224173247432be2ca9a3fb7b47/experiments/full_dataset_all/manifest.csv) unchanged. For each zero-based data row in `ROWS` in [damage.py](damage.py), save the file at `file_path` from the dataset revision above as `/private/demos/<row>.dem`. The script verifies the manifest and each demo before parsing. All selected recordings are single files.

From the repository root, in the [tick extractor environment](../../ml/ticks/extract_ticks.py), run:

```sh
PYTHONPATH=ml/ticks python experiments/map_geometry/damage.py \
  /private/manifest.csv /private/demos /private/geometry.zip > /private/damage.csv
diff -u experiments/map_geometry/damage.csv /private/damage.csv
```

The script reads one demo at a time and prints only aggregate counts. Keep all inputs outside Git.
