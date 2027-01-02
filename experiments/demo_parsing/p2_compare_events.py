# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "polars==2.2.0"]
# ///
"""Part 2: check the prototype's game events (stage 2) against demoparser2 on the same demos.

Usage: uv run experiments/demo_parsing/p2_compare_events.py   (build rust/ first: cargo build --release)

For each demo of SET5: demoparser2 parse_events(["all"]) against `vsdem events --dump`.
1. Count per event name, on both sides.
2. Values: events of one name are matched in order within each tick. For every key both sides
   have under the same name, the share of equal values (floats to 1e-5 relative). demoparser2
   rewrites some keys (userid becomes user_name / user_steamid, winner becomes T / CT): those are
   compared only where the raw value is kept, and the rest are listed as not compared.
   hitgroup is the one key demoparser2 keeps under its name but turns from a number into a word
   (its maps.rs HIT_GROUP table): our number goes through the same table before the comparison.
Writes results/p2_events_counts.csv and results/p2_events_values.csv.
"""
import csv
import json
import math
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402

VSDEM = HERE / "rust" / "target" / "release" / "vsdem"


def same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool):
        return bool(a) == bool(b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if isinstance(a, float) and math.isnan(a):
            return isinstance(b, float) and math.isnan(b)
        return math.isclose(float(a), float(b), rel_tol=1e-5, abs_tol=1e-6)
    return str(a) == str(b)


HIT_GROUP = {0: "generic", 1: "head", 2: "chest", 3: "stomach", 4: "left_arm", 5: "right_arm",
             6: "left_leg", 7: "right_leg", 8: "neck", 10: "gear"}


def ours_value(key, v):
    v = vs_value(v)
    if key == "hitgroup" and isinstance(v, (int, float)):
        return HIT_GROUP.get(int(v), v)
    return v


def dp2_value(v):
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float) and v.is_integer() and abs(v) < 2**53:
        return v
    return v


def vs_value(v):
    if isinstance(v, str) and v.isdigit() and len(v) > 15:  # u64 is written as a string
        return int(v)
    return v


def main() -> None:
    from demoparser2 import DemoParser

    if not VSDEM.exists():
        raise SystemExit(f"build the prototype first: (cd {HERE / 'rust'} && cargo build --release)")
    counts_rows, value_rows = [], []
    for demo in common.set5():
        name = common.short_name(demo)
        dump = common.SCRATCH / "p2" / f"{name}.events.jsonl"
        dump.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(VSDEM), "events", str(demo), "--dump", str(dump)], check=True, capture_output=True)
        ours: dict[str, list[dict]] = defaultdict(list)
        for line in dump.read_text().splitlines():
            e = json.loads(line)
            ours[e["name"]].append(e)
        theirs = {ev: df for ev, df in DemoParser(str(demo)).parse_events(["all"])}
        for ev in sorted(set(ours) | set(theirs)):
            n_ours, n_theirs = len(ours.get(ev, [])), len(theirs[ev]) if ev in theirs else 0
            counts_rows.append({"demo": name, "event": ev, "prototype": n_ours, "demoparser2": n_theirs,
                                "equal": n_ours == n_theirs})
            if ev not in ours or ev not in theirs or not n_ours:
                continue
            df = theirs[ev]
            their_rows = df.to_dict("records")
            by_tick_ours, by_tick_theirs = defaultdict(list), defaultdict(list)
            for e in ours[ev]:
                by_tick_ours[e["tick"]].append(e)
            for r in their_rows:
                by_tick_theirs[int(r["tick"])].append(r)
            pairs = [(a, b) for t in by_tick_ours for a, b in zip(by_tick_ours[t], by_tick_theirs.get(t, []))]
            matched_ticks = len(pairs)
            keys = sorted(set(ours[ev][0]["keys"]) & set(df.columns))
            for key in keys:
                equal = sum(same(ours_value(key, a["keys"][key]), dp2_value(b[key])) for a, b in pairs)
                bad = next(((a["keys"][key], b[key]) for a, b in pairs
                            if not same(ours_value(key, a["keys"][key]), dp2_value(b[key]))), None)
                value_rows.append({"demo": name, "event": ev, "key": key, "pairs": matched_ticks,
                                   "equal": equal, "share": round(equal / matched_ticks, 6) if matched_ticks else "",
                                   "first_mismatch": "" if bad is None else f"{bad[0]!r} vs {bad[1]!r}"[:80]})
            not_compared = sorted(set(ours[ev][0]["keys"]) - set(df.columns))
            if not_compared:
                value_rows.append({"demo": name, "event": ev, "key": "(not compared: " + " ".join(not_compared) + ")",
                                   "pairs": matched_ticks, "equal": "", "share": "", "first_mismatch": ""})
        same_n = sum(r["equal"] for r in counts_rows if r["demo"] == name)
        total = sum(1 for r in counts_rows if r["demo"] == name)
        print(f"{name:30} event names with equal counts: {same_n}/{total}", flush=True)
    for fname, rows in (("p2_events_counts.csv", counts_rows), ("p2_events_values.csv", value_rows)):
        with open(common.RESULTS / fname, "w", newline="") as f:
            w = csv.DictWriter(f, list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    vals = [r for r in value_rows if r["equal"] != ""]
    print(f"key comparisons: {len(vals)}, all values equal in {sum(r['equal'] == r['pairs'] for r in vals)}")


if __name__ == "__main__":
    main()
