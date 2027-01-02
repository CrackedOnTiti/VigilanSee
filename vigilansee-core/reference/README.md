# Scoring reference

`reference-v2.json` is what the scoring engine scores against. It is fitted once, offline, on the local research corpus, and read at startup. Format and rules: [local store and scoring reference](../../docs/reference/local-store.md).

- `build.py` writes it. It reuses the research code of `experiments/tick_features/run.py` (observations, habits,buy baseline, pair sampling, tick distances, set distance) on every observation, with no folds.
- `golden.py` writes the engine's golden fixture, `../tests/fixtures/engine/golden.json`.
- `tick_vectors.py` computes the corpus tick vectors again when `run.tick_vectors` changes. The corpus keeps each map's vectors, not its ticks table, so it downloads each demo again at its recorded revision, checks its size and sha256, extracts it with `vigilansee-extract` and deletes it.

Both read `data/full_dataset`, as [`experiments/full_dataset_all/stream.py`](https://github.com/CrackedOnTiti/VigilanSee/blob/exp/full-dataset-all/experiments/full_dataset_all/stream.py) on `exp/full-dataset-all` writes it. That folder is not committed. Both refuse a held-out map.

```bash
cargo build --release -p vigilansee-extract
uv run vigilansee-core/reference/tick_vectors.py --corpus data/full_dataset --out data/full_dataset/tick_vectors_v3
uv run vigilansee-core/reference/build.py --corpus data/full_dataset --tick-vectors data/full_dataset/tick_vectors_v3
uv run vigilansee-core/reference/golden.py --corpus data/full_dataset --tick-vectors data/full_dataset/tick_vectors_v3
```

Built twice on the same corpus and vectors, `build.py` gave the same file, byte for byte.

## Versions

- `reference-v2.json`, the one in use. Built from the tick vectors recomputed after the movement fix of `run.py`: the row after a gap has no movement state, but the next row does, so the first transition after a gap is counted. Only the movement vectors changed: `jump` and `inspect` were equal to the old ones on all 1,777 maps, `movement` differed on 669 of them ([tick_vectors_v3_report.csv](tick_vectors_v3_report.csv), one row per map; the 4 failed rows of the first pass, early records without a size and sha256, were run again against the Hub listing). Same counts as v1 (see its `provenance` key). The habits,buy baseline and the jump, inspect and habits,buy scales are unchanged; the movement scale moved by under 1% (compare `scales` in the two files).
- `reference-v1.json`, superseded. Built from the tick vectors the corpus stream wrote before that fix. Kept to compare with v2; nothing reads it.

The file holds column statistics and distances only: no SteamID, no name, no map or match name.
