# Experiments

Each folder answers one question. Its SUMMARY.md gives the result, the choices and the full reproduce steps.
Run everything from the repo root. Scripts declare their dependencies inline and run with `uv run`.
Demo data, tick tables, fingerprints and caches live in `data/`, which is never committed.

Most folders after `tick_features` reuse its cache: run `experiments/tick_features/run.py` first.
Tick tables come from `ml/ticks/extract_ticks.py` (see [ml/ticks/README.md](../ml/ticks/README.md)).

| Folder | Question | Rerun | Write-up |
|---|---|---|---|
| `benchmark` | One command that measures the model the same way every time | `uv run ml/benchmark.py` | [README.md](benchmark/README.md) |
| `shrinkage_k` | Does per-map shrinkage in `ml/evaluate.py` help? | `uv run experiments/shrinkage_k/run.py` | [SUMMARY.md](shrinkage_k/SUMMARY.md) |
| `zhang_protocol` | How does our method do under Zhang's protocol? | `uv run experiments/zhang_protocol/run.py` | [SUMMARY.md](zhang_protocol/SUMMARY.md) |
| `tick_features` | Do the tick-level features improve identification? | `uv run experiments/tick_features/fingerprints.py`, then `uv run experiments/tick_features/run.py` | [SUMMARY.md](tick_features/SUMMARY.md) |
| `tick_features/crosshair` | Do placement and fire mode by distance improve identification? | `python experiments/tick_features/crosshair.py` | [SUMMARY.md](tick_features/crosshair/SUMMARY.md) |
| `behaviour_only` | How well does identification work without the config-driven groups? | `uv run experiments/behaviour_only/inspect_lag.py`, then `uv run experiments/behaviour_only/run.py` | [SUMMARY.md](behaviour_only/SUMMARY.md) |
| `per_map_norm` | Does per-map normalisation of movement and pitch help? | `uv run experiments/per_map_norm/run.py` | [SUMMARY.md](per_map_norm/SUMMARY.md) |
| `heldout_singapore` | How does the method do on the held-out PGL Major Singapore 2026 matches? | Several commands, see its Reproduce section | [SUMMARY.md](heldout_singapore/SUMMARY.md) |
| `learned_weights` | Do learned weights and a fold-fitted threshold beat equal weights? | `uv run experiments/learned_weights/run.py`, then `uv run experiments/learned_weights/run.py --prior-correction` | [SUMMARY.md](learned_weights/SUMMARY.md) |
| `typicality` | Typicality score, and how many maps a profile needs | `uv run experiments/typicality/run.py` | [SUMMARY.md](typicality/SUMMARY.md) |
| `mouse_sensitivity` | Is mouse sensitivity from raw mouse input an identity feature? | `uv run experiments/mouse_sensitivity/extract.py`, then `uv run experiments/mouse_sensitivity/run.py` | [SUMMARY.md](mouse_sensitivity/SUMMARY.md) |
| `hardware_fingerprint` | Is the client frame rate a hardware fingerprint? | `uv run experiments/hardware_fingerprint/extract.py`, then `uv run experiments/hardware_fingerprint/run.py` | [SUMMARY.md](hardware_fingerprint/SUMMARY.md) |
| `full_dataset` | Do the comparisons hold on 250 public pro maps, and how much do the intervals narrow? | Several commands, see its Reproduce section | [SUMMARY.md](full_dataset/SUMMARY.md) |
| `full_dataset/followups` | On the 250 maps: how many maps a profile needs, which flag cut-off, the removals, what drops after a team change, and the raw-demo experiments | Several commands, see its Reproduce section | [SUMMARY.md](full_dataset/followups/SUMMARY.md) |
| `weapon_context` | Is the role (weapons held) a fingerprint, do behaviour features identify better within one weapon class, and does a role change explain the drop after a team change? Then: does a profile per weapon class and per map x side x class add to the best set? | `uv run experiments/weapon_context/run.py inventory`, `extract`, `score`; `uv run experiments/weapon_context/cells.py extract`, `score` | [SUMMARY.md](weapon_context/SUMMARY.md), [SUMMARY_cells.md](weapon_context/SUMMARY_cells.md) |
| `full_dataset_all` | Do the main results hold on every usable map of the same dataset, and how much do the intervals narrow? | Several commands, see its Reproduce section | [SUMMARY.md](full_dataset_all/SUMMARY.md) |

Tests: each folder with a `tests/` directory runs with pytest and the versions pinned in its scripts, for example
`uv run --with pytest --with numpy==2.5.5 --with pandas==3.1.1 --with pyarrow==26.0.1 pytest -q experiments/tick_features/tests`.
