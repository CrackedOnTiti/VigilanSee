# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "polars==2.2.0"]
# ///
"""Part 2: check the prototype's player props (stage 3) against demoparser2 on the same demos.

Usage: uv run experiments/demo_parsing/p2_compare_entities.py [EVERY]   (build rust/ first)

For each demo of SET5:
1. Rows: demoparser2 parse_ticks(PROPS) on every tick, against `vsdem entities`: total rows, and
   the set of (tick, player) keys.
2. Values: on every EVERYth tick (default 100), each prop of each (tick, player) row. Floats are
   equal when within 1e-4 absolute (the prototype and demoparser2 both compute in f32; the
   tolerance only absorbs the f32 to f64 round trip). NaN equals NaN.
The SteamID is used only to join rows. It is never written to results/.
Writes results/p2_entities_rows.csv and results/p2_entities_values.csv.
"""
import csv
import json
import math
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402

VSDEM = HERE / "rust" / "target" / "release" / "vsdem"
PROPS = ["X", "Y", "Z", "pitch", "yaw", "health", "team_num"]
TOL = 1e-4


def same(a, b) -> bool:
    a = None if a is None else float(a)
    b = None if b is None else float(b)
    if a is None or math.isnan(a):
        return b is None or math.isnan(b)
    if b is None or math.isnan(b):
        return False
    return abs(a - b) <= TOL


def main() -> None:
    from demoparser2 import DemoParser

    every = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    out = common.SCRATCH / "p2"
    out.mkdir(parents=True, exist_ok=True)
    rows_out, values_out = [], []
    for rel in common.SET5:
        demo = common.demo_path(rel)
        name = common.short_name(demo)
        dump = out / f"{name}_entities.jsonl"
        res = subprocess.run([str(VSDEM), "entities", str(demo), "--dump", str(dump), "--every", str(every)],
                             capture_output=True, text=True, check=True)
        vs_total = json.loads(res.stdout.strip().splitlines()[-1])["result"]["rows"]
        vs = {}
        for line in dump.open():
            r = json.loads(line)
            vs[(r["tick"], r["steamid"])] = r

        df = DemoParser(str(demo)).parse_ticks(PROPS)
        dp_total = len(df)
        sample = df[df["tick"] % every == 0]
        dp = {(int(t), str(s)): row for t, s, row in zip(sample["tick"], sample["steamid"],
                                                          sample[PROPS].to_dict("records"))}
        common_keys = vs.keys() & dp.keys()
        rows_out.append({
            "demo": name, "every": every,
            "rows_prototype": vs_total, "rows_demoparser2": dp_total,
            "sampled_keys_prototype": len(vs), "sampled_keys_demoparser2": len(dp),
            "sampled_keys_common": len(common_keys),
        })
        for prop in PROPS:
            eq, first, maxdiff = 0, "", 0.0
            for k in sorted(common_keys):
                a, b = vs[k][prop], dp[k][prop]
                if same(a, b):
                    eq += 1
                else:
                    if not first:
                        first = f"tick {k[0]}: prototype {a} demoparser2 {b}"
                    try:
                        d = abs(float(a) - float(b))
                        if not math.isnan(d):
                            maxdiff = max(maxdiff, d)
                    except TypeError:
                        pass
            n = len(common_keys)
            values_out.append({"demo": name, "prop": prop, "pairs": n, "equal": eq,
                               "share": round(eq / n, 6) if n else "", "max_abs_diff": round(maxdiff, 6),
                               "first_mismatch": first})
        print(name, rows_out[-1], flush=True)

    common.RESULTS.mkdir(exist_ok=True)
    for path, rows in [(common.RESULTS / "p2_entities_rows.csv", rows_out),
                       (common.RESULTS / "p2_entities_values.csv", values_out)]:
        with path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print("wrote", path)


if __name__ == "__main__":
    main()
