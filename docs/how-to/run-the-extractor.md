---
title: Run the tick extractor
status: current
last_reviewed: 2027-01-02
---

# Run the tick extractor

Turns demos into the three tick-level Parquet tables (`ticks`, `events`, `demo`) described in
[`ml/ticks/SCHEMA.md`](../../ml/ticks/SCHEMA.md), with the `vigilansee-extract` binary. Source of truth:
[`vigilansee-extract/src/bin/vigilansee-extract.rs`](../../vigilansee-extract/src/bin/vigilansee-extract.rs)
and [`vigilansee-extract/src/lib.rs`](../../vigilansee-extract/src/lib.rs). It writes the same tables as
`ml/ticks/extract_ticks.py`, which is still there. The `ml/` code reads either output. From the same
parse it also writes each player's habits and buy values, as
`experiments/tick_features/fingerprints.py --command-buttons` computes them.

## Before you start
- Rust (the workspace toolchain) and `protoc`, the Protocol Buffers compiler: demoparser's
  `csgoproto` crate generates its message code with it at build time.
- Network access to github.com for the first build: Cargo fetches demoparser at its tag, and the
  `csgoproto` build script clones `SteamDatabase/GameTracking-CS2` for the protocol files.
- Do not set `CARGO_TARGET_DIR` for the first build. demoparser's `parser` build script starts a
  second `cargo run`, which inherits the variable and then waits forever on the build folder's lock.
  Without the variable it uses its own folder and finishes.
- Demos laid out as `<match folder>/<map_game>[-pN].dem`. The match folder and the file name become
  the output path and the `demo_id`.
- The file's modification date is the match date (`played_on`). Keep the original dates when you copy
  demos.

## Steps
1. Build the binary.
   ```bash
   cargo build --release -p vigilansee-extract
   ```
2. Extract one demo, or every `.dem` under a folder.
   ```bash
   target/release/vigilansee-extract data/demos --out data/ticks
   ```
   Each demo writes `data/ticks/<match folder>/<map_game>/{ticks,events,demo,fingerprint}.parquet`
   (`ticks-pN.parquet` and so on for a split map). `fingerprint.parquet` holds SteamIDs, as the
   tables do: keep it in `data/`. It prints one line per demo: tick rows, events,
   players, the buttons with no source in that demo (if any) and the seconds it took.
3. Run it again after an interruption. Complete demos (all four files) are skipped. A demo whose
   `.writing-<part>` folder is still there is redone. Add `--force` to redo every demo.

## If something fails
- `refusing a held-out demo`: the path names the PGL Major Singapore 2026 set (`singapore`,
  `heldout` or `held_out`, any case). The extractor never reads those files.
- `demoparser error` or `demoparser panicked`: the demo could not be parsed. Nothing is written for it,
  and the other demos go on. The exit code is 1.
- `duplicate output`: two demos would write to the same files (for example `-p01` and `-p1`). Nothing
  is parsed until one of them is moved.
- A stack overflow inside demoparser ends the whole process. Extract untrusted demos one process per
  demo.

## Check the output against the Python extractor
Run both extractors into two folders, then compare them table by table and column by column:
```bash
uv run ml/ticks/extract_ticks.py <demos> --out <python out> --workers 1
target/release/vigilansee-extract <demos> --out <rust out>
uv run vigilansee-extract/check/compare.py --python <python out> --rust <rust out> \
  --out <comparison.csv> --checksums <checksums.csv>
```
The script writes one row per column (row counts, types, nulls, differing values) and one per table,
and exits with 1 when anything differs. It reads the three tables only.

For the habits and buy values, run `fingerprints.py` with command buttons into a third folder, then
compare it with the Rust output:
```bash
uv run experiments/tick_features/fingerprints.py <demos> --command-buttons --out <python csvs>
uv run vigilansee-extract/check/compare_fingerprint.py --python <python csvs> --rust <rust out> \
  --out <fingerprint_comparison.csv>
```
Results on the benchmark and development demos are in
[`vigilansee-extract/README.md`](../../vigilansee-extract/README.md).
