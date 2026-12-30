---
title: Measure extraction performance
status: current
last_reviewed: 2026-12-29
---

# Measure extraction performance

How to measure the tick extraction (`ml/ticks/extract_ticks.py`) the same way every time, so that
two measurements, on two machines or before and after a change, can be compared. Source of truth:
[`ml/perf/measure.py`](../../ml/perf/measure.py) and [`ml/perf/dashboard.py`](../../ml/perf/dashboard.py).

## What is measured

One extraction turns a demo into its three Parquet tables. It is split into blocks, timed around the
production code itself (`extract_ticks.extract_one`):

| Block | What runs |
|---|---|
| start | the worker process starts and imports Python, pandas, pyarrow and demoparser2 |
| read and decompress | demoparser2 opens the file and reads the header and its tables |
| parse | demoparser2 reads the ticks and events |
| transform | `ml/ticks/transform.py` |
| validate | `ml/ticks/schema.py` checks and converts the tables |
| write | the three Parquet files |

demoparser2 takes only a file path and reads the file lazily. The decompression of the packets
therefore runs inside "parse" and cannot be timed apart from Python.

For each block: wall time, CPU time of the whole process (all its threads), and peak resident memory
during the block. For each demo: wall and CPU time from start to exit, the highest block peak, the
output rows, demos per hour and cost per demo.

- Peak memory is the kernel's high-water mark, reset before each block (`/proc/self/clear_refs`). The
  `*_mb` columns are in MiB (2^20 bytes).
- Demos per hour = demos in the batch x 3600 / wall time of the batch.
- Cost per demo = price of the machine per hour / demos per hour. It is written only when a price is
  given (`--price-per-hour`, `--currency`). The CPU seconds per demo are always written.
- Demos per hour and cost per demo stay empty for a batch where any extraction failed.
- A worker that exits with a non-zero code counts as failed, whatever status it printed.

## The demo set

Five public demos, named in [`ml/perf/demo_set.csv`](../../ml/perf/demo_set.csv) with their dataset,
revision, path in the dataset, size and sha256. They come from the Hugging Face dataset
`blanchon/opencs2_dataset_demo` (CC BY 4.0) at revision `912a363098feec3f220e41d68634d2f71676c28b`.
They are the maps at the 10th, 30th, 50th, 70th and 90th size percentiles of the 250 usable maps of
the rebuilt dataset, one per map name:

| Demo | MB |
|---|---|
| mindfreak-vs-time-waves-m2-dust2 | 320 |
| daluyong-vs-drama-m1-overpass | 392 |
| hyperspirit-vs-bond1e-m3-ancient | 456 |
| mana-vs-famalico-m3-inferno | 500 |
| algo-vs-minlate-m2-mirage | 648 |

None of them comes from the held-out PGL Major Singapore 2026 set. `measure.py` refuses any path or
event that names it. Never add a held-out demo to the set, not even to time it.

## The scenario

- **alone**: each demo of the set on its own, one after the other.
- **five**: the five demos started together, one process each.

Each extraction runs in a fresh Python process, so no run inherits the memory or caches of another.
Before the timed runs, `measure.py` checks the sha256 of every demo (which also loads the files into
the page cache) and runs one untimed extraction of the first demo. The outputs go to
`data/perf/out/` and are deleted after each batch.

Repetitions: 3 by default (`--repetitions`). One repetition runs the alone scenario, then the five
scenario. The dashboard and the summary give medians over the repetitions.

## The target

The team's target: 5 demos at once, each under 1 minute. It is met when every repetition of the
five scenario has exactly one successful total row for each of the five demos of the set, and the
slowest demo takes under 60 s. A missing or duplicated row fails it.

## Hardware and environment to record

`measure.py` writes these columns into every row, so they travel with the numbers: CPU model, logical
CPUs, RAM, the cgroup memory limit if there is one, OS and kernel, Python, demoparser2, the git commit
and whether the working tree had uncommitted changes. Write down as well, in the label (`--label`) or
next to the file:

- the kind of machine (laptop, desktop, cloud instance, and its type);
- whether it ran on battery or mains, and the power profile;
- what else was running. Measure with nothing else heavy running.

## When to measure

- Before and after each change that can touch the extraction's time or memory: a new demoparser2
  version, a change in `ml/ticks/`, a new Python or pandas version.
- On a commit, with no uncommitted change (`git_dirty` false). A run on uncommitted code is a trial:
  do not commit its file.
- On the same machine for a before and after pair. A comparison across machines compares the machines.

## Steps

1. Install uv (the version used is in the results file of the run you compare against).
2. Fetch the demo set, once. It is 2.3 GB, checked against `demo_set.csv`.
   ```bash
   uv run ml/perf/measure.py --download
   ```
3. Measure. It takes a few minutes.
   ```bash
   uv run ml/perf/measure.py --repetitions 3 --label <machine name>
   ```
   It prints medians per block and the target line, and writes `ml/perf/results/<date>_<label>.csv`.
4. Build the page and open `ml/perf/dashboard.html` in a browser. It needs no server and no network.
   ```bash
   uv run ml/perf/dashboard.py
   ```
5. Commit the CSV and the rebuilt page together, by name.

`measure.py` needs Linux: it reads `/proc` for memory.

## Where today stands

From [`ml/perf/results/2026-12-29_cloud-xeon-4vcpu.csv`](../../ml/perf/results/2026-12-29_cloud-xeon-4vcpu.csv),
commit `68cf182`, no uncommitted change. Machine: Intel Xeon @ 2.30GHz, 4 logical CPUs, 15.7 GiB RAM,
Linux 6.18.44, Python 3.13.18, demoparser2 0.42.2. A cloud container: no battery, nothing else heavy
running. Medians over 3 repetitions.

**Target met.** Five at once, the slowest demo took 17.0 s, 16.1 s and 17.0 s in the three
repetitions, and no extraction failed.

| Demo | alone, s | five at once, s |
|---|---|---|
| mindfreak-vs-time-waves-m2-dust2 | 6.7 | 9.6 |
| daluyong-vs-drama-m1-overpass | 8.4 | 11.7 |
| hyperspirit-vs-bond1e-m3-ancient | 9.5 | 13.2 |
| mana-vs-famalico-m3-inferno | 9.7 | 13.7 |
| algo-vs-minlate-m2-mirage | 12.9 | 17.0 |

Per block, median over demos and repetitions, five at once: parse 8.60 s, transform 2.70 s, write
0.61 s, start 0.44 s, validate 0.31 s, read and decompress 0.00 s. Parse is about two thirds of the
time of a demo (13.17 s).

Memory: one extraction peaks at 1,412 MiB (the smallest demo) to 2,292 MiB (the largest). Five at
once, the sum of the five processes' memory peaked at 6,379 to 6,482 MiB, on 15.7 GiB.

Throughput: five at once, 1,056 to 1,116 demos per hour over the three repetitions.

The earlier record in [`ml/ticks/TIMINGS.md`](../../ml/ticks/TIMINGS.md) was taken on another machine
(a laptop), on other demos, two at a time: the two cannot be compared number for number.
