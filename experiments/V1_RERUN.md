# V1 rerun: every identity experiment on the fixed extraction

Fixed before any rerun. The published numbers were computed before the button-timing fix (#166): FIRE
and inspect arrived one tick late on the patch 14141 and 14160 maps. The extractor now reads held keys
from the command bits (#190, #191, #192, #194, #196). This rerun repeats the same research on the fixed
extraction. No method, threshold, seed, fold, feature set or protocol changes. If an experiment cannot
run unchanged, it is stopped and the reason is written in its SUMMARY and in the report.

## Scope

Rerun: every folder of [README.md](README.md) that runs on the 14 development maps.

- `tick_features` (with `robustness.py`, `scalar.py` and `crosshair/`)
- `behaviour_only`
- `per_map_norm`
- `learned_weights`
- `typicality`
- `mouse_sensitivity`
- `hardware_fingerprint`

Not rerun:

- `heldout_singapore`: the held-out set. Thierry decides separately when it is tested again.
- `benchmark`, `zhang_protocol`, `shrinkage_k`: they read `data/fingerprints/` from `ml/extract.py`, not
  the tick tables.

## Convention

- Inputs of the rerun live in `data/v1/`, never committed: `data/v1/ticks/` (tick tables),
  `data/v1/fingerprints/` (habits,buy with command buttons), `data/v1/tick_features/` (cache),
  `data/v1/crosshair/` (crosshair cache and private counts).
- Outputs go to a `v1/` folder inside each experiment folder, with the same file names as the committed
  results, so old and new compare row by row. Example: `experiments/typicality/v1/auc.csv` next to
  `experiments/typicality/auc.csv`.
- Each script that reads the default inputs gets a `--v1` flag. It switches the default inputs to
  `data/v1/` and writes to `<experiment>/v1/`. Without the flag every script reads and writes what it
  did before, so the old numbers stay reproducible from the old tables.
- The data caches that do not come from the tick tables are reused as they are:
  `data/mouse_sensitivity/` (mouse fields from `extract.py`) and `data/hardware_fingerprint/` (frame
  timestamps from `extract.py`).

## How the fixed signal is switched on

- Tick groups (inspect, jump, and the button columns every script reads from the tick tables): the
  tables are re-extracted with the current `ml/ticks/extract_ticks.py`, which reads held keys from the
  command bits.
- habits,buy: the fingerprints are recomputed with `fingerprints.py --command-buttons`, which reads the
  seven keys from the command mask. Buy reads no button.
- Crosshair: it already compares the command input and the stored attack flag inside one run. On the
  new tables it reads both from the same extraction (`btn_attack` and `legacy_btn_attack`).
- mouse_sensitivity: its sampling rule reads `btn_attack` from the tick tables, so it gets the command
  bits from the new tables. The rule itself (attack false on t-1, t and t+1) is kept as it is.

## Order and commands

From the repo root. An experiment that reads another's output runs after it.

```bash
uv run ml/ticks/extract_ticks.py data/demos --out data/v1/ticks
uv run experiments/tick_features/fingerprints.py data/demos --out data/v1/fingerprints --command-buttons
uv run experiments/tick_features/run.py --ticks data/v1/ticks --fingerprints data/v1/fingerprints \
  --cache data/v1/tick_features --out experiments/tick_features/v1
uv run experiments/tick_features/robustness.py --v1
uv run experiments/tick_features/scalar.py --v1
uv run experiments/tick_features/crosshair.py --ticks data/v1/ticks --fingerprints data/v1/fingerprints \
  --out data/v1/crosshair    # then scores.csv is copied to experiments/tick_features/crosshair/v1/
uv run experiments/behaviour_only/inspect_lag.py     # check only, see below
uv run experiments/behaviour_only/run.py --v1
uv run experiments/per_map_norm/run.py --v1
uv run experiments/learned_weights/run.py --v1
uv run experiments/learned_weights/run.py --v1 --prior-correction
uv run experiments/typicality/run.py --v1
uv run experiments/mouse_sensitivity/run.py --v1
uv run experiments/mouse_sensitivity/breakdown.py --v1
uv run experiments/hardware_fingerprint/run.py --v1   # reads mouse_sensitivity/v1/estimates.csv
```

`tables.py` in `learned_weights` and `typicality` also take `--v1` to print the tables from `v1/`.

## What does not depend on button timing

Rerun only as a check. A difference here is a finding to report, not to fix.

- `behaviour_only/inspect_lag.py` reads the demos directly and compares the named props with the
  command bits. Same demos, same output: `inspect_lag.csv` should not change. It is run with its
  default output.
- The pitch, movement and routes groups read positions, velocities and view angles, not buttons. Their
  single-group rows should not change, as long as the observations and pairs are the same.
- `mouse_sensitivity/coverage.csv` (share of ticks with mouse fields) and the frame-rate measures of
  `hardware_fingerprint` (`coverage.csv`, `stability.csv`) read no button.

Everything else reads habits, inspect, jump or the attack flag and is expected to move.

## Comparison

For each experiment: old number, V1 number and difference for the headline rows (all pairs,
cross-match, transfer with the player count). Every conclusion that changes direction is flagged. Each
SUMMARY.md gets the V1 numbers first and keeps the old ones in a short "before the button-timing fix"
note, only where numbers changed.

## How the run went

Added after the run.

- **Tick tables.** [v1_tick_tables.csv](v1_tick_tables.csv) compares the old and re-extracted tables of
  the 14 maps. Same rows and keys everywhere. The new extraction adds `has_command` and the
  `legacy_btn_*` columns, and `legacy_btn_*` equals the old `btn_*`. Button cells and inspect and jump
  events change only on the four maps of patches 14141 and 14160. `demo.parquet` does not change.
- **Checks.** `inspect_lag.csv` came out byte for byte the same. The pitch, movement and routes rows
  alone did not change. `mouse_sensitivity/v1/coverage.csv` and `hardware_fingerprint/v1/coverage.csv`
  and `stability.csv` are identical to the old ones.
- **Defaults.** `run.py` without flags still writes the committed `tick_features` CSVs byte for byte.
- **Deviations.** `crosshair.py` has no inline dependencies. It ran with
  `uv run --no-project --python 3.12` and demoparser2 0.42.2, pandas 3.1.1, numpy 2.5.5 and pyarrow
  26.0.1 pinned, the versions its summary names. It ran last instead of after `scalar.py`; no other step
  reads its output. Nothing else deviated from the plan.
- **Results.** Each SUMMARY.md has a "V1 rerun" section with the old and V1 numbers.
