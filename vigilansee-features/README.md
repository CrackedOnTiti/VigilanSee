# vigilansee-features

Reads what [`vigilansee-extract`](../vigilansee-extract/README.md) writes for one map and gives, per player,
the feature vectors of the best set: habits,buy, jump, movement and inspect. It also gives the raw group
distance between two players for each group. The score module of `vigilansee-core` takes these raw
distances, standardises them and turns them into a typicality.

Every vector and distance follows the research code: `tick_vectors`, `js`, `tick_distance` and `Baseline`
in [`experiments/tick_features/run.py`](../experiments/tick_features/run.py), and the functions of
[`ml/ticks/features.py`](../ml/ticks/features.py) they call.

## Why a crate of its own

- The score module reads no files, by design. Reading Parquet needs `arrow` and `parquet`, so the reading
  goes here.
- It does not depend on `vigilansee-extract`, so it does not pull in demoparser. It only needs the files.
- It is checked against Python on its own, with its own comparison.
- The scheduler's store stage will call it. No other crate calls it yet.

## Modules

| File | Does |
|---|---|
| [`src/lib.rs`](src/lib.rs) | `map_vectors(ticks, fingerprint)`, `group_distances(a, b, baseline)`, the fingerprint columns |
| [`src/read.rs`](src/read.rs) | Reads columns from a Parquet file, with typed errors on a missing column, a wrong type or a null |
| [`src/tick.rs`](src/tick.rs) | The jump, movement and inspect count vectors from the ticks table |
| [`src/distance.rs`](src/distance.rs) | Jensen-Shannon, the transition divergence, and the habits,buy baseline distance |
| [`src/numpy.rs`](src/numpy.rs) | numpy's pairwise summation and float remainder, whose order shows in the last bits |
| [`src/bin/vigilansee-features-check.rs`](src/bin/vigilansee-features-check.rs) | Dumps the vectors and distances of an extraction folder, for the comparison |

The habits and buy values are computed by `vigilansee-extract`, because they need inputs the tables do
not keep. This crate reads them from `fingerprint[-pN].parquet`.

The habits,buy distance needs a baseline: the means, standard deviations and pooled within-player
variances of reference players (`Baseline.fit` in `run.py`). It is an input. The product reads it from
the offline reference file.

Pitch and routes are not in the best set and are not computed.

## Same vectors and distances as Python

[`check/compare.py`](check/compare.py) runs the Python side on the Python extractor's tables and
`fingerprints.py --command-buttons` CSVs: the observations as `run.py` keeps them, a habits,buy baseline
fitted with `Baseline.fit`, and every pair's raw distance per group. It runs the Rust side with the
same baseline on the Rust extractor's output. Then it compares every vector value bit for bit and every
distance.

The benchmark demos have one map per player, so there is no within-player variance to fit there. Both
sets use the baseline fitted on the development demos.

| Demo set | Maps | Players | Vector values | Differ | Pairs | Results |
|---|---|---|---|---|---|---|
| Benchmark | 5 | 50 | 39,350 | 0 | 1,225 | [vectors](check/vectors_benchmark.csv), [distances](check/distances_benchmark.csv) |
| Development demos in `data/demos/` | 14 | 140 | 110,180 | 0 | 9,730 | [vectors](check/vectors_dev.csv), [distances](check/distances_dev.csv) |

The files were regenerated after the movement fix of `run.py` (the row after a gap has no state,
the next row does), ported to `movement_states` in [`src/tick.rs`](src/tick.rs).

Distances, per group (from the two distance files):

| Group | Pairs defined on one side only | Bit-equal, benchmark | Bit-equal, development | Largest relative difference |
|---|---|---|---|---|
| habits,buy | 0 | 1,225 of 1,225 | 9,730 of 9,730 | 0 |
| jump | 0 | 1,221 of 1,225 | 9,709 of 9,730 | 2.1e-16 |
| movement | 0 | 1,168 of 1,225 | 9,215 of 9,730 | 4.3e-16 |
| inspect | 0 | 1,221 of 1,225 | 9,701 of 9,730 | 2.7e-16 |

The vectors are equal. habits,buy is bit for bit. The other three groups take a logarithm, and numpy's
`log` and `log2` are its own vectorised code on this CPU: on some inputs they differ from the C library
in the last bit. The Rust code uses the C library. The stated tolerance is a relative difference of
1e-12, and the largest seen is 4.3e-16. A typicality counts the
reference distances strictly smaller than a distance, so a difference this small can only change a
score if a distance falls exactly on a reference distance.

To reproduce (demos in `data/`, both extractions in a scratch folder):

```bash
uv run ml/ticks/extract_ticks.py data/demos --out <python tables> --workers 1
uv run experiments/tick_features/fingerprints.py data/demos --command-buttons --out <python csvs>
cargo build --release -p vigilansee-extract -p vigilansee-features
target/release/vigilansee-extract data/demos --out <rust extraction>
uv run vigilansee-features/check/compare.py --ticks <python tables> --fingerprints <python csvs> \
    --rust <rust extraction> --label dev --work <scratch folder>
```

For the benchmark set, add `--baseline <scratch folder>/dev/baseline.json`.

## Tests

`cargo test -p vigilansee-features`, no network, no demo.

- Unit tests in `numpy.rs`, `tick.rs` and `distance.rs`.
- [`tests/golden.rs`](tests/golden.rs): the three log-based distances on fixed vectors against values
  computed once with the Python code, within the tolerance above.
- [`tests/read.rs`](tests/read.rs): the vectors of a synthetic map, and the errors on a missing file, a
  file that is not Parquet, a missing column and a column of the wrong type.
