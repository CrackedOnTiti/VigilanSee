"""One demoparser2 request on one demo, with a timer per stage. Run by p1_baseline.py in a fresh
process (same interpreter and pinned packages), which measures CPU time and peak RSS from outside.

Usage: python p1_worker.py <demo.dem> <request> [--out DIR] [--max-tick N]

Prints one JSON line. Requests:
  header                 parse_header()
  events_today           parse_events(today's 14 events)
  events_all             parse_events(["all"])
  minimal | today_ticks | wide | props:N | today_no_ducked
                         parse_ticks(props), then pyarrow Table.from_pandas, then Parquet (zstd)
  today_full             exactly extract_ticks.extract_one(): ticks, events, header, transform,
                         schema validation, three Parquet files
  ticks_every:K          today's props on every K-th tick only (parse_ticks(ticks=...))
  chunks:N               today's props in N tick ranges, one parse_ticks call each (needs --max-tick)
"""
import argparse
import json
import resource
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "ml" / "ticks"))

from common import check_not_heldout  # noqa: E402

T0 = time.perf_counter()
STAGES: dict[str, float] = {}


def stage(name: str, start: float) -> float:
    now = time.perf_counter()
    STAGES[name] = STAGES.get(name, 0.0) + now - start
    return now


def frame_rows(frames) -> int:
    return sum(len(f) for f in frames) if isinstance(frames, list) else len(frames)


def to_parquet(df, out: Path | None, name: str) -> int:
    """The generic Arrow + Parquet cost of a request (not today's schema)."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    t = time.perf_counter()
    table = pa.Table.from_pandas(df, preserve_index=False)
    t = stage("to_arrow", t)
    if out is None:
        return 0
    path = out / f"{name}.parquet"
    pq.write_table(table, path, compression="zstd")
    stage("write_parquet", t)
    return path.stat().st_size


def main() -> None:
    cli = argparse.ArgumentParser()
    cli.add_argument("demo", type=Path)
    cli.add_argument("request")
    cli.add_argument("--out", type=Path)
    cli.add_argument("--max-tick", type=int)
    args = cli.parse_args()
    demo = check_not_heldout(args.demo)
    requests = json.loads((HERE / "requests.json").read_text())
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)

    t = time.perf_counter()
    # demoparser2 imports polars, pyarrow and pandas inside its first call: import them here so
    # that cost is its own stage and not part of the first parse.
    import pandas  # noqa: F401
    import polars  # noqa: F401
    import pyarrow  # noqa: F401
    from demoparser2 import DemoParser
    t = stage("import", t)
    parser = DemoParser(str(demo))
    t = stage("open", t)

    result: dict = {"rows": 0, "cols": 0, "parquet_bytes": 0}
    req = args.request
    if req == "header":
        header = parser.parse_header()
        stage("parse_header", t)
        result["cols"] = len(header)
    elif req in ("events_today", "events_all"):
        names = requests["today_events"] if req == "events_today" else ["all"]
        events = parser.parse_events(names)
        stage("parse_events", t)
        result["rows"] = sum(len(df) for _, df in events)
        result["cols"] = len(events)
    elif req == "today_full":
        import extract_ticks
        import schema
        from transform import DemoId, transform

        ident = DemoId.of(demo)
        raw_ticks = parser.parse_ticks(requests["today_ticks"])
        t = stage("parse_ticks", t)
        parsed = dict(parser.parse_events(requests["today_events"]))
        raw_events = {name: parsed.get(name, []) for name in requests["today_events"]}
        t = stage("parse_events", t)
        header = parser.parse_header()
        t = stage("parse_header", t)
        result["max_tick"] = int(raw_ticks["tick"].max())
        result["raw_rows"] = len(raw_ticks)
        tables = transform(raw_ticks, raw_events, header, ident, extract_ticks.played_on(demo))
        del raw_ticks
        t = stage("transform", t)
        validated = {name: schema.to_arrow(frame, name) for name, frame in tables.items()}
        del tables
        t = stage("to_arrow", t)
        if args.out:
            for name, arrow in validated.items():
                schema.write_arrow(arrow, name, args.out / f"{name}.parquet")
                result["parquet_bytes"] += (args.out / f"{name}.parquet").stat().st_size
            stage("write_parquet", t)
        result["rows"] = len(validated["ticks"])
        result["cols"] = validated["ticks"].num_columns
        result["events"] = len(validated["events"])
    else:
        if req.startswith("props:"):
            props = requests["wide"][: int(req.split(":")[1])]
        elif req == "today_no_ducked":
            props = [p for p in requests["today_ticks"] if p != "ducked"]
        elif req.startswith(("ticks_every:", "chunks:")):
            props = requests["today_ticks"]
        else:
            props = requests[req]
        if req.startswith("ticks_every:"):
            k = int(req.split(":")[1])
            df = parser.parse_ticks(props, ticks=list(range(0, args.max_tick + 1, k)))
            t = stage("parse_ticks", t)
            result["parquet_bytes"] = to_parquet(df, args.out, "ticks")
        elif req.startswith("chunks:"):
            n = int(req.split(":")[1])
            edges = [round(i * (args.max_tick + 1) / n) for i in range(n + 1)]
            for i in range(n):
                df = parser.parse_ticks(props, ticks=list(range(edges[i], edges[i + 1])))
                t = stage("parse_ticks", t)
                result["rows"] += len(df)
                result["parquet_bytes"] += to_parquet(df, args.out, f"ticks_{i}")
                t = time.perf_counter()
                result["cols"] = df.shape[1]
                del df
            df = None
        else:
            df = parser.parse_ticks(props)
            t = stage("parse_ticks", t)
            result["parquet_bytes"] = to_parquet(df, args.out, "ticks")
        if df is not None:
            result["rows"], result["cols"] = df.shape
            result["requested_props"] = len(props)
            result["max_tick"] = int(df["tick"].max()) if len(df) else 0

    ru = resource.getrusage(resource.RUSAGE_SELF)
    print(json.dumps({"request": req, "demo": demo.stem, "stages": STAGES,
                      "total_s": time.perf_counter() - T0, "self_maxrss_kb": ru.ru_maxrss, **result}))


if __name__ == "__main__":
    main()
