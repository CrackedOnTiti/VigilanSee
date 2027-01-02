# vigilansee-extract

Turns a CS2 demo into the three tick-level Parquet tables of [`ml/ticks/SCHEMA.md`](../ml/ticks/SCHEMA.md):
`ticks`, `events` and `demo`. It does what [`ml/ticks/extract_ticks.py`](../ml/ticks/extract_ticks.py) does, in
Rust, on the same parser: the `parser` crate of [LaihoE/demoparser](https://github.com/LaihoE/demoparser),
which is also the core of the `demoparser2` Python package. The Python extractor stays. The tables are the
same, so `ml/` reads either.

From the same parse it also writes a fourth file, `fingerprint[-pN].parquet`: each player's habits and buy
values, as [`experiments/tick_features/fingerprints.py`](../experiments/tick_features/fingerprints.py)
computes them with `--command-buttons`. These values need inputs the tables do not keep (the `ducking`
transition, the `item_pickup` event, the freeze flag outside the match), so they are a separate file. The
tables, `SCHEMA.md` and `extract_ticks.py` do not change.

How to build and run it: [docs/how-to/run-the-extractor.md](../docs/how-to/run-the-extractor.md). The
library and the options of the binary: [docs/reference/crates.md](../docs/reference/crates.md#vigilansee-extract).

## demoparser version

`parser` is pinned to tag `v0.42.2`, the latest tag, and the version of `demoparser2` the Python
extractor uses (`==0.42.2`). Three later fixes merged upstream (pull requests 398, 399 and 400) are in no
tag yet: `v0.42.2` is 17 commits behind the default branch. The pin moves when a tag includes them.

## Modules

| File | Does |
|---|---|
| [`src/parse.rs`](src/parse.rs) | The demoparser request: the same props and events as `extract_ticks.py`, single-threaded, panics caught |
| [`src/frame.rs`](src/frame.rs) | Columns as demoparser returns them, and the pandas conversions that change values |
| [`src/transform.rs`](src/transform.rs) | [`ml/ticks/transform.py`](../ml/ticks/transform.py), rule by rule |
| [`src/write.rs`](src/write.rs) | The Arrow schemas of [`ml/ticks/schema.py`](../ml/ticks/schema.py), Parquet encoding |
| [`src/fingerprint.rs`](src/fingerprint.rs) | The habits and buy values: [`ml/vectors/habits.py`](../ml/vectors/habits.py), [`ml/vectors/buy.py`](../ml/vectors/buy.py), the roster of `fingerprints.py` |
| [`src/ident.rs`](src/ident.rs) | Demo ids, output paths, match date, the held-out refusal |
| [`src/lib.rs`](src/lib.rs) | `extract(demo, out)`: parse, transform, check, write to a staging folder, rename |

Demos are untrusted input. No `unwrap` or `expect` touches data read from a demo. demoparser's errors and
panics become an `ExtractError`, and nothing is written for that demo. A stack overflow inside demoparser
is the one failure that still ends the process.

## Same output as extract_ticks.py

Both extractors ran on the same demos, the Python one with `--workers 1`. Then
[`check/compare.py`](check/compare.py) checked that both sides hold the same complete set of tables, then
compared every column of every table: row count, Arrow type and
nullability, null count, and every value (floats bit for bit, dictionaries decoded). It also checks the row
keys and order, the column order and the schema, and writes a sha256 per table over a canonical form
(columns in schema order, rows sorted by key, floats as their bits). It reads the three tables only.

| Demo set | Demos | Tables | Columns compared | Not equal | Result |
|---|---|---|---|---|---|
| Benchmark, [`ml/perf/demo_set.csv`](https://github.com/CrackedOnTiti/VigilanSee/blob/bf044543699a571668d804866e700e6c0c6891f6/ml/perf/demo_set.csv) | 5 | 15 | 355 | 0 | [check/comparison.csv](check/comparison.csv), [check/checksums.csv](check/checksums.csv) (15 of 15 equal) |
| Development demos in `data/demos/` | 14 | 42 | 994 | 0 | [check/comparison_dev.csv](check/comparison_dev.csv) |

No column needs a tolerance. The only difference between the files is metadata: pyarrow stores the pandas
index in the schema, the Rust files do not. The comparison ignores it. Two details matter for equality:
an integer column with a null goes through pandas as float64, and the Rust code does the same (for
example the `buttons` masks, and the text of event details). And both parses run single-threaded: the
Python binding parses events on several threads, and the results were the same on all 19 demos.

## Same fingerprint as fingerprints.py

`fingerprints.py --command-buttons` and the Rust extractor ran on the same demos. Then
[`check/compare_fingerprint.py`](check/compare_fingerprint.py) compared the rosters (same players, same
order), the names and teams, and every habits and buy value bit for bit. A missing value only equals a
missing value.

| Demo set | Demos | Rows compared | Not equal | Result |
|---|---|---|---|---|
| Benchmark | 5 | 115 | 0 | [check/fingerprint_comparison.csv](check/fingerprint_comparison.csv) |
| Development demos in `data/demos/` | 14 | 322 | 0 | [check/fingerprint_comparison_dev.csv](check/fingerprint_comparison_dev.csv) |

No value needs a tolerance. The pandas rules that change values are reproduced: a command mask read through
float64 when its column holds a null, means summed with compensation as pandas does, and players in the
order of their SteamID as text. After the change, the tables are still equal to the Python ones (the two
comparison files above were regenerated on the benchmark demos with 0 differences), and the 15 table files
are byte-identical to those of the previous build.

## Reading the tables with pandas

The Arrow types and values are the same, but pandas reads some columns with other types. pyarrow's
`to_pandas()` follows the pandas metadata that `extract_ticks.py` writes, even with
`preserve_index=False`. The Rust files have no pandas metadata, so pandas picks its default type for a
column with nulls. With pandas 3.1.1 and PyArrow 26.0.1, the versions pinned in
[`experiments/tick_features/run.py`](../experiments/tick_features/run.py):

| Column | Table | Arrow type | pandas, Python file | pandas, Rust file | A null reads as |
|---|---|---|---|---|---|
| `ammo` | ticks | int16 | Int16 | float64 | NaN |
| `damage` | events | int16 | Int16 | float64 | NaN |
| `headshot` | events | bool | boolean | object | None |

The nulls stay at the same rows and the other values are equal. Code that reads these columns must
accept both types: `fillna` before comparing, no `astype(bool)` on `headshot`. The only reader today,
`player_timeline` in [`ml/ticks/features.py`](../ml/ticks/features.py), uses `ammo.fillna(-1)`.
Tests: `nulls_in_ammo_damage_and_headshot_survive_the_round_trip` in
[`tests/extract.rs`](tests/extract.rs) (nulls stay nulls, no pandas metadata), and
`test_tables_without_pandas_metadata_keep_nulls_and_the_timeline` in
[`ml/ticks/tests/test_features.py`](../ml/ticks/tests/test_features.py) (pandas types, nulls and the
same timeline from both kinds of file).

## Before and after

Protocol of `ml/perf/measure.py` on the `perf/measurement-protocol` branch: the 5 benchmark demos, each
alone, then all 5 at once, 3 repetitions, after one warm-up. [`check/measure.py`](check/measure.py) imports
that script and replaces only its worker by one `vigilansee-extract` process per demo. Same machine, same
day: Intel Xeon at 2.10 GHz, 4 logical CPUs, 15.7 GiB. Sources:
[Python](check/results/2027-01-02_cloud-container_python.csv),
[Rust](check/results/2027-01-02_cloud-container_rust.csv).

| Per extraction, median over demos and repetitions | Python | Rust |
|---|---|---|
| Alone: wall | 11.83 s | 11.70 s |
| Alone: CPU | 14.05 s | 11.69 s |
| Alone: peak memory | 1,857 MB | 1,006 MB |
| 5 at once: wall | 18.56 s | 14.20 s |
| 5 at once: CPU | 15.50 s | 12.15 s |
| 5 at once: peak memory | 1,863 MB | 1,006 MB |
| 5 at once: whole batch, per repetition | 22.8, 23.1, 22.5 s | 19.7, 19.1, 19.8 s |
| 5 at once: sum of resident memory, peak per repetition | 6,361, 6,545, 6,343 MB | 4,471, 4,501, 4,429 MB |

Both meet the protocol's target (5 at once, each under 60 s) with no failed extraction. Alone, the wall
time is about the same: demoparser's parse is the same code in both. The split of the Rust time between
parse and the rest is not measured. Peak memory is measured differently: the Python worker reads its
high-water mark per block, the Rust run takes the process maximum from the kernel at exit. Both are the
highest resident size of the process.

## Cost of the fingerprint

Same protocol, same machine, same day, one run after the other: the binary of the previous build (tables
only), then this one (tables and fingerprint). Sources:
[before](check/results/2027-01-02_cloud-container_rust-before-fingerprint.csv),
[after](check/results/2027-01-02_cloud-container_rust-with-fingerprint.csv).

| Per extraction, median over demos and repetitions | Before | After |
|---|---|---|
| Alone: wall | 11.37 s | 12.05 s |
| Alone: CPU | 11.37 s | 12.04 s |
| Alone: peak memory | 1,006 MB | 1,008 MB |
| 5 at once: wall | 14.03 s | 14.58 s |
| 5 at once: CPU | 11.85 s | 12.46 s |
| 5 at once: peak memory | 1,006 MB | 1,008 MB |
| 5 at once: whole batch, per repetition | 17.9, 18.2, 20.3 s | 19.2, 19.4, 19.6 s |
| 5 at once: sum of resident memory, peak per repetition | 4,465, 4,477, 4,469 MB | 4,462, 4,543, 4,545 MB |

The fingerprint costs about 0.7 s of CPU per demo alone, and almost no memory: the extra prop and event are
small next to the per-tick columns. Both runs meet the protocol's target with no failed extraction. The
`git_commit` column shows the checkout, not the binary: both runs were made from the same checkout.

## Build needs

- `protoc`: demoparser's `csgoproto` build script generates its message code with `prost-build`.
- Network access to github.com at build time: that script clones `SteamDatabase/GameTracking-CS2` at its
  default branch (not pinned) to read the protocol files.
- demoparser's `parser` build script runs a second `cargo run` in `csgoproto`. With `CARGO_TARGET_DIR`
  set, that inner build waits on the outer build's lock. Without it, the inner build finishes.
- The Docker image builds `-p vigilansee` only. Cargo still fetches the demoparser source for the lockfile
  (so it needs github.com), but does not compile it, so it needs no `protoc`.

## Tests

`cargo test -p vigilansee-extract`, no network. No real demo is committed: the only small demo upstream is 60 MB and
holds real SteamIDs. So the tests use synthetic data.

- Unit tests in `ident.rs` and `frame.rs`: paths, parts, held-out names, pandas conversions.
- [`tests/transform.rs`](tests/transform.rs): the transformation on a synthetic demo (row filter and
  order, rounds and phases, match start, buttons and their fallback, derived events, world damage,
  duplicate rows, overflow, missing props, an empty demo).
- [`tests/fingerprint.rs`](tests/fingerprint.rs): the habits and buy values on a synthetic demo (roster,
  rates on playing ticks, the command mask, purchases in freeze time, a missing prop).
- [`tests/extract.rs`](tests/extract.rs): the schemas against `schema.py`, a Parquet round trip, nulls in
  `ammo`, `damage` and `headshot`, and the error paths (missing file, held-out path, empty, junk and
  header-only demos, with nothing written).
- [`check/tests/test_compare.py`](check/tests/test_compare.py): the inventory check of `compare.py` (empty
  or missing root, a table on one side only or missing on both, a part checked on its own, a leftover
  `.writing` marker) and a clean pass. Run it with
  `uv run --with pytest --with pyarrow==26.0.1 --with numpy==2.5.5 python -m pytest vigilansee-extract/check/tests`.

The comparison with `extract_ticks.py` on real demos is the acceptance check: it needs the demos, so it
runs by hand ([how to](../docs/how-to/run-the-extractor.md#check-the-output-against-the-python-extractor)).
