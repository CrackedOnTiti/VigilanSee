"""Markdown tables for SUMMARY.md, read from this folder's CSVs (no number typed by hand).

Usage (repo root): python3 experiments/learned_weights/tables.py > /tmp/tables.md
"""
import csv
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
TESTS = ["all", "cross-match", "transfer"]


def read(name: str) -> list[dict]:
    folder = HERE / "v1" if "--v1" in sys.argv[1:] else HERE  # --v1: the V1 rerun (experiments/V1_RERUN.md)
    with (folder / name).open() as stream:
        return list(csv.DictReader(stream))


def ci(r: dict, key: str, pct: bool = False, sign: bool = False) -> str:
    v, lo, hi = (float(r[k]) for k in (key, f"{key}_lo", f"{key}_hi"))
    if pct:
        s = "+" if sign else ""
        return f"{v * 100:{s}.0f}% ({lo * 100:{s}.0f} to {hi * 100:{s}.0f}%)"
    if sign:
        return f"{v:+.3f} ({lo:+.3f} to {hi:+.3f})"
    return f"{v:.3f} ({lo:.3f}-{hi:.3f})"


def table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return "\n".join(lines + ["| " + " | ".join(r) + " |" for r in rows])


def main() -> None:
    results = read("results.csv")
    sets = list(dict.fromkeys(r["features"] for r in results))
    by = {(r["test"], r["features"]): r for r in results}
    for title, key, pct in (("AUC (95% CI)", "auc", False), ("detect@5% (95% CI)", "detect", True)):
        print(f"\n{title}:\n")
        print(table(["Set", *TESTS], [[s, *(ci(by[(t, s)], key, pct) for t in TESTS)] for s in sets]))
    for prefix, title, chosen in (("vs_equal_", "logistic minus equal weights", sets[2:]),
                                  ("d_", "minus habits,buy", sets[1:])):
        print(f"\nPaired difference, {title} (95% CI):\n")
        metrics = (("AUC", "auc", False), ("detect@5%", "detect", True))
        rows = [[s, metric, *(ci(by[(t, s)], prefix + key, pct, sign=True) for t in TESTS)]
                for s in chosen for metric, key, pct in metrics]
        print(table(["Set", "Metric", *TESTS], rows))

    ranks = defaultdict(list)
    for r in read("transfer_ranks.csv"):
        ranks[r["features"]].append(int(r["rank"]))
    print("\nTransfer: mean rank of the true player over the query maps:\n")
    rows = [[s, f"{mean(ranks[s]):.1f}", str(len(ranks[s]))] for s in sets]
    print(table(["Set", "Mean rank", "Query maps"], rows))

    weights = read("weights.csv")
    for test in ("all", "cross-match"):
        own = [w for w in weights if w["test"] == test]
        models = list(dict.fromkeys(w["model"] for w in own))
        meta = ("test", "fa", "fb", "model", "train_pairs", "train_positives")
        names = [k for k in own[0] if k not in meta and any(w.get(k) for w in own)]  # CSV column order
        print(f"\nWeights, {test} test: mean (min to max) over the {len(own) // len(models)} fold models "
              f"(standardised inputs; negative = a larger distance lowers the probability):\n")
        rows = []
        for name in names:
            cells = []
            for m in models:
                vals = [float(w[name]) for w in own if w["model"] == m and w.get(name)]
                cells.append(f"{mean(vals):.2f} ({min(vals):.2f} to {max(vals):.2f})" if vals else "")
            rows.append([name, *cells])
        print(table(["Input", *models], rows))

    fixed = {(r["test"], r["features"]): r for r in read("thresholds.csv")}
    print("\nThreshold fitted on training pairs, applied to held-out pairs (95% CI):\n")
    rows = [[s, t, f"{float(fixed[(t, s)]['detect_at_5']) * 100:.0f}%",
             ci(fixed[(t, s)], "false_alarms", True), ci(fixed[(t, s)], "detection", True)]
            for t in TESTS for s in sets]
    print(table(["Set", "Test", "detect@5% (same pairs)", "Real false alarms", "Real detection"], rows))
    print("\nBrier score of the probabilities, held-out pairs (95% CI):\n")
    print(table(["Model", *TESTS], [[s, *(ci(fixed[(t, s)], "brier") for t in TESTS)] for s in sets[2:]]))

    bins = read("reliability.csv")
    model = sets[2]
    print(f"\nReliability, {model}: predicted vs observed rate of genuine pairs per probability bin "
          "(held-out pairs):\n")
    rows = []
    for lower in sorted({r["lower"] for r in bins}, key=float):
        row = [f"{float(lower):.1f}-{float(lower) + 0.1:.1f}"]
        for t in TESTS:
            found = [r for r in bins if r["test"] == t and r["features"] == model and r["lower"] == lower]
            row.append(f"{float(found[0]['predicted']):.2f} / {float(found[0]['observed']):.2f} "
                       f"({found[0]['pairs']})" if found else "")
        rows.append(row)
    print(table(["Bin", *(f"{t}: predicted / observed (pairs)" for t in TESTS)], rows))


if __name__ == "__main__":
    main()
