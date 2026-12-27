"""Markdown tables for SUMMARY.md, read from this folder's CSVs (no number typed by hand).

Usage (repo root): python3 experiments/typicality/tables.py
"""
import csv
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(name: str) -> list[dict]:
    folder = HERE / "v1" if "--v1" in sys.argv[1:] else HERE  # --v1: the V1 rerun (experiments/V1_RERUN.md)
    with (folder / name).open() as stream:
        return list(csv.DictReader(stream))


def ci(r: dict, key: str, *, pct: bool = False, sign: bool = False) -> str:
    if not r[key]:
        return "unavailable"
    if not r[f"{key}_lo"] or not r[f"{key}_hi"]:
        return f"{float(r[key]):.1%}" if pct else f"{float(r[key]):.3f}"
    v, lo, hi = (float(r[k]) for k in (key, f"{key}_lo", f"{key}_hi"))
    if pct:
        return f"{v * 100:.1f}% ({lo * 100:.1f} to {hi * 100:.1f}%)"
    if sign:
        return f"{v:+.3f} ({lo:+.3f} to {hi:+.3f})"
    return f"{v:.3f} ({lo:.3f}-{hi:.3f})"


def table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return "\n".join(lines + ["| " + " | ".join(r) + " |" for r in rows])


def share_rows(rows: list[dict], key: str, keys: list[str]) -> list[list[str]]:
    """One line per (key value, cut-off): genuine and impostor shares above the cut-off."""
    by = {(r[key], r["class"], r["cut"]): r for r in rows}
    cuts = list(dict.fromkeys(r["cut"] for r in rows))
    out = []
    for value in keys:
        for cut in cuts:
            if (value, "genuine", cut) in by:
                expected = f"{(1 - float(cut)) * 100:.0f}%"
                out.append([value, cut, expected, ci(by[(value, "genuine", cut)], "share", pct=True),
                            ci(by[(value, "impostor", cut)], "share", pct=True)])
    return out


def main() -> None:
    auc = read("auc.csv")
    tests = list(dict.fromkeys(r["test"] for r in auc))
    scores = list(dict.fromkeys(r["score"] for r in auc))
    by = {(r["test"], r["score"]): r for r in auc}
    print("\nAUC (95% CI). Typicality rows: paired difference with the distance below each value.\n")
    rows = []
    for s in scores:
        cells = []
        for t in tests:
            cell = ci(by[(t, s)], "auc")
            if by[(t, s)]["d_auc"]:
                cell += f"<br>{ci(by[(t, s)], 'd_auc', sign=True)}"
            cells.append(cell)
        rows.append([s, *cells])
    print(table(["Score", *tests], rows))
    fields = ("pos", "neg", "pos_players")
    header = ["Genuine pairs", "Impostor pairs", "Players with a genuine pair"]
    counts = {(t, s): [by[t, s][k] for k in fields] for t in tests for s in scores}
    if all(counts[t, s] == counts[t, scores[0]] for t in tests for s in scores):
        print("\nPairs per test (the same for every score):\n")
        print(table(["Test", *header], [[t, *counts[t, scores[0]]] for t in tests]))
    else:
        print("\nPairs per test and score:\n")
        print(table(["Test", "Score", *header], [[t, s, *c] for (t, s), c in counts.items()]))

    shares = read("typicality.csv")
    for reference in dict.fromkeys(r["reference"] for r in shares):
        own = [r for r in shares if r["reference"] == reference]
        print(f"\nShare of pairs above each cut-off, reference {reference} (95% CI). Honesty: genuine near "
              "the expected share. Separation: impostors as high as possible.\n")
        print(table(["Test", "Cut-off", "Expected (genuine)", "Genuine", "Impostor"],
                    share_rows(own, "test", tests)))

    sizes = defaultdict(list)
    for r in read("references.csv"):
        sizes[(r["test"], r["reference"])].append(int(r["genuine_pairs"]))
    print("\nGenuine training pairs per reference, over the pairs of folds:\n")
    print(table(["Test", "Reference", "Smallest", "Largest"],
                [[t, ref, str(min(v)), str(max(v))] for (t, ref), v in sizes.items()]))

    curve = read("profiles.csv")
    print("\nProfile of k maps: AUC of the profile distance (95% CI), and what is left at each k:\n")
    print(table(["Variant", "k", "AUC", "Genuine queries", "Players with a genuine query", "Impostor trials",
                 "Smallest reference"],
                [[r["variant"], r["k"], ci(r, "auc"), *(r[k] for k in ("pos", "pos_players", "neg",
                                                                       "reference_min"))] for r in curve]))
    profile_shares = read("profile_shares.csv")
    for variant in dict.fromkeys(r["variant"] for r in profile_shares):
        own = [r for r in profile_shares if r["variant"] == variant]
        ks = list(dict.fromkeys(r["k"] for r in own))
        print(f"\nProfile typicality, variant {variant}: share above each cut-off (95% CI):\n")
        print(table(["k", "Cut-off", "Expected (genuine)", "Genuine", "Impostor"], share_rows(own, "k", ks)))


if __name__ == "__main__":
    main()
