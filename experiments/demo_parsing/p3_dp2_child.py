"""Part 3: run demoparser2 on one file and report what happened, as one JSON line.

Usage (from p3_crafted.py, p3_defences.py; runs on their interpreter):
    python p3_dp2_child.py FILE [CALLS]
CALLS is a comma list of header, events, ticks (default all three, in that order). Each call is
a full parse in demoparser2. A Python exception (demoparser2's own error, or a Rust panic turned
into PanicException by PyO3) is reported and counts as a clean refusal. A signal, a timeout or
an out-of-memory kill is seen by the parent, which runs this under limits.
"""
import json
import sys
import time


def main() -> None:
    path = sys.argv[1]
    calls = (sys.argv[2] if len(sys.argv) > 2 else "header,events,ticks").split(",")
    from demoparser2 import DemoParser

    out = {"calls": {}}
    for call in calls:
        t0 = time.perf_counter()
        try:
            p = DemoParser(path)
            if call == "header":
                r = p.parse_header()
                n = len(r)
            elif call == "events":
                r = p.parse_events(["all"])
                n = sum(len(df) for _, df in r)
            elif call == "ticks":
                n = len(p.parse_ticks(["X", "Y", "Z", "health"]))
            else:
                raise SystemExit(f"unknown call {call}")
            out["calls"][call] = {"ok": True, "n": n, "s": round(time.perf_counter() - t0, 3)}
        except BaseException as e:  # noqa: BLE001  (a PanicException derives from BaseException)
            if isinstance(e, (KeyboardInterrupt, SystemExit)):
                raise
            msg = str(e).strip().splitlines()[0][:200] if str(e).strip() else ""
            out["calls"][call] = {"ok": False, "error": type(e).__name__, "message": msg,
                                  "s": round(time.perf_counter() - t0, 3)}
    print(json.dumps(out), flush=True)


if __name__ == "__main__":
    main()
