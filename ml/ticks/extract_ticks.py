# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Turn demos into tick-level Parquet tables (ticks, events, demo), see SCHEMA.md.

Usage: uv run ml/ticks/extract_ticks.py <demo.dem | folder> [--out data/ticks] [--force] [--workers N]

Writes data/ticks/<match_folder>/<map_game>/{ticks,events,demo}[-pN].parquet. Split files share a
folder and are submitted in numeric part order. Duplicate output paths stop the batch before parsing.
Complete parts are skipped unless --force. Retry interrupted writes on the next run.

parse_demo() is the only function touching demoparser2; everything it returns goes through
transform.py, which is tested on fake frames. Checked end to end on 14 real HLTV maps (README.md).
"""
import argparse
import contextlib
import datetime as dt
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

import schema
from transform import GAME_EVENTS, MATCH_START, OPTIONAL_PROPS, VERIFIED_PROPS, DemoId, transform

WORKERS = 2  # a full-tick parse of every prop is heavier than ml/extract.py's (~2 GB per worker there)

# The measured blocks of one extraction, in order (ml/perf/measure.py times each one).
BLOCKS = ("read", "parse", "transform", "validate", "write")
Step = Callable[[str], contextlib.AbstractContextManager]


def no_timing(_block: str) -> contextlib.AbstractContextManager:
    return contextlib.nullcontext()


def parse_demo(path: Path, step: Step = no_timing) -> tuple[pd.DataFrame, dict[str, pd.DataFrame], dict]:
    """The thin demoparser2 layer: raw per-tick props, raw game events, header. No transformation.

    Block "read": opening the file and the header pass. demoparser2 takes only a path and reads the
    file lazily, so the packets' decompression runs inside "parse" and cannot be timed apart."""
    from demoparser2 import DemoParser  # noqa: PLC0415  lazy: the rest of the module runs without it

    with step("read"):
        parser = DemoParser(str(path))
        header = parser.parse_header()
    with step("parse"):
        raw_ticks, raw_events = _parse_body(parser, path)
    return raw_ticks, raw_events, header


def _parse_body(parser, path: Path) -> tuple[pd.DataFrame, dict[str, list]]:
    raw_ticks = parser.parse_ticks(VERIFIED_PROPS + OPTIONAL_PROPS)
    # demoparser2 silently drops a prop it doesn't know instead of raising: check what came back.
    absent = [p for p in VERIFIED_PROPS if p not in raw_ticks]
    if absent:
        raise RuntimeError(f"{path.name}: demoparser2 returned no column for {absent}")
    event_names = [*GAME_EVENTS, MATCH_START]
    parsed_events = dict(parser.parse_events(event_names))
    # Keep the requested order and the single-event API's empty list for absent events.
    raw_events = {name: parsed_events.get(name, []) for name in event_names}
    return raw_ticks, raw_events


def played_on(path: Path) -> str:
    """Day the match was played = the .dem file's date (same rule as ml/common.py)."""
    return dt.datetime.fromtimestamp(path.stat().st_mtime, dt.UTC).date().isoformat()


def staging_dir(ident: DemoId, out: Path) -> Path:
    return ident.output_dir(out) / f".writing-{ident.part}"


def extract_one(dem: Path, out: Path, step: Step = no_timing) -> str:
    """Parse, transform, validate and write the three tables of one demo (runs in a worker).

    step(block) wraps each of BLOCKS; the default does nothing."""
    start, ident = time.time(), DemoId.of(dem)
    parsed = parse_demo(dem, step)
    with step("transform"):
        tables = transform(*parsed, ident, played_on(dem))
        del parsed
    missing = tables["demo"]["missing_buttons"].iloc[0] if len(tables["demo"]) else None
    # Validate every table before the first write. Reuse the converted buffers.
    with step("validate"):
        validated = {name: schema.to_arrow(frame, name) for name, frame in tables.items()}
        del tables
    # The directory marks this part incomplete even if a forced refresh leaves three files.
    with step("write"):
        staging = staging_dir(ident, out)
        staging.mkdir(parents=True, exist_ok=True)
        paths = {name: ident.output_path(out, name) for name in validated}
        for name, arrow in validated.items():
            schema.write_arrow(arrow, name, staging / f"{name}.tmp")
        for name, path in paths.items():
            (staging / f"{name}.tmp").replace(path)
        staging.rmdir()
    note = f", no source for buttons: {missing}" if missing else ""
    return (f"{dem.name}: {len(validated['ticks'])} tick rows, {len(validated['events'])} events, "
            f"{len(validated['demo'])} players{note}, {time.time() - start:.0f}s")


def demos_to_process(target: Path, out: Path, force: bool) -> list[Path]:
    demos = [target] if target.suffix == ".dem" else target.rglob("*.dem")
    sources: dict[tuple[Path, int], Path] = {}
    pending = []
    for demo in demos:
        ident = DemoId.of(demo)
        # All three tables use the same normalized part number (e.g. -p01 and -p1).
        key = (ident.output_dir(out), ident.part)
        if key in sources:
            raise ValueError(f"Duplicate output for {sources[key]} and {demo}: {key[0]}")
        sources[key] = demo
        if force or staging_dir(ident, out).exists() or not all(
            ident.output_path(out, name).is_file() for name in schema.TABLES
        ):
            pending.append(key)
    return [sources[key] for key in sorted(pending)]


def main(target: Path, out: Path, force: bool, workers: int) -> None:
    demos = demos_to_process(target, out, force)
    print(f"{len(demos)} demo(s) to process, {workers} at a time", flush=True)
    with ProcessPoolExecutor(workers) as pool:
        for line in pool.map(extract_one, demos, [out] * len(demos)):
            print(line, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Demos -> tick-level Parquet tables (see SCHEMA.md).")
    cli.add_argument("target", type=Path, help="a .dem file or a folder searched recursively")
    cli.add_argument("--out", type=Path, default=Path("data/ticks"))
    cli.add_argument("--force", action="store_true", help="redo demos already extracted")
    cli.add_argument("--workers", type=int, default=WORKERS)
    args = cli.parse_args()
    main(args.target, args.out, args.force, args.workers)
