# Scoring reference

`reference-v1.json` is what the scoring engine scores against. It is fitted once, offline, on the local research corpus, and read at startup. Format and rules: [local store and scoring reference](../../docs/reference/local-store.md).

- `build.py` writes it. It reuses the research code of `experiments/tick_features/run.py` (observations, habits,buy baseline, pair sampling, tick distances, set distance) on every observation, with no folds.
- `golden.py` writes the engine's golden fixture, `../tests/fixtures/engine/golden.json`.

Both read `data/full_dataset`, as [`experiments/full_dataset_all/stream.py`](https://github.com/CrackedOnTiti/VigilanSee/blob/exp/full-dataset-all/experiments/full_dataset_all/stream.py) on `exp/full-dataset-all` writes it. That folder is not committed. Both refuse a held-out map.

```bash
uv run vigilansee-core/reference/build.py --corpus data/full_dataset
uv run vigilansee-core/reference/golden.py --corpus data/full_dataset
```

Built twice on the same corpus, `build.py` gave the same baseline, scales and genuine distances.

The file holds column statistics and distances only: no SteamID, no name, no map or match name.
