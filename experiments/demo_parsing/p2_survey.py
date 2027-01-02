# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = []
# ///
"""Part 2: survey of the public Source 2 demo parsers that read CS2 (or could).

Usage: uv run experiments/demo_parsing/p2_survey.py

Shallow-clones each repository into data/demo_parsing/ext/survey/ (if not there), then records
the commit, its date, the license (from the license file's text) and the source size in lines
(code files only, test and example folders and generated protobuf code left out).
The language, games and what each decodes come from reading each repository's README and
source, and are written in this file (QUALITATIVE). Writes results/p2_survey.csv.
"""
import csv
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402

REPOS = {
    "demoparser": "https://github.com/LaihoE/demoparser",
    "demoinfocs-golang": "https://github.com/markus-wa/demoinfocs-golang",
    "demofile-net": "https://github.com/saul/demofile-net",
    "source2-demo": "https://github.com/Rupas1k/source2-demo",
    "pbdems2": "https://github.com/pnxenopoulos/pbdems2",
    "awpy": "https://github.com/pnxenopoulos/awpy",
    "haste": "https://github.com/blukai/haste",
    "clarity": "https://github.com/skadistats/clarity",
    "manta": "https://github.com/dotabuff/manta",
}

# From reading each project (README and source), at the commit recorded in the CSV.
QUALITATIVE = {
    "demoparser": ("Rust core; Python and JS bindings", "CS2", "header, events, entities, string tables, user commands; Polars / pandas output", "what ml/ticks uses today (0.42.2)"),
    "demoinfocs-golang": ("Go", "CS:GO and CS2", "events, entities, string tables, user commands", "event-driven API, no table output"),
    "demofile-net": ("C#", "CS2 and Deadlock", "events, entities, string tables, user commands", "large share of generated code"),
    "source2-demo": ("Rust", "Dota 2, Deadlock, CS2 (features)", "events, entities, string tables", "callback API"),
    "pbdems2": ("Rust", "any Source 2 game", "container, entities, string tables", "game-neutral core used by awpy"),
    "awpy": ("Rust core (pbdems2), Python API", "CS2", "events, ticks, Polars output", "analytics layer on pbdems2"),
    "haste": ("Rust", "Dota 2, Deadlock", "entities, string tables", "no CS2 support at this commit"),
    "clarity": ("Java", "Dota 2, CS2, Deadlock and Source 1 games", "events, entities, string tables", "JVM"),
    "manta": ("Go", "Dota 2", "events, entities, string tables", "reference for field path ops; no CS2"),
}

CODE = {".rs", ".go", ".cs", ".java", ".py", ".ts", ".js"}
SKIP_DIRS = {"test", "tests", "testdata", "examples", "example", "benches", "docs", "node_modules",
             "target", ".git", "vendor", "fixtures"}


def license_of(repo: Path) -> str:
    texts = []
    for f in sorted(repo.iterdir()):
        if f.is_file() and f.name.lower().startswith(("license", "licence", "copying")):
            texts.append(f.read_text(errors="replace"))
    found = []
    for t in texts:
        if "Permission is hereby granted, free of charge" in t:
            found.append("MIT")
        elif "Apache License" in t:
            found.append("Apache-2.0")
        elif "Redistribution and use in source and binary forms" in t:
            found.append("BSD-3-Clause" if "Neither the name" in t or "neither the name" in t else "BSD-2-Clause")
        elif t:
            found.append("other: " + t.strip().splitlines()[0][:40])
    return " or ".join(dict.fromkeys(found)) or "none found"


def lines_of(repo: Path) -> int:
    n = 0
    for f in repo.rglob("*"):
        if not f.is_file() or f.suffix not in CODE:
            continue
        rel = f.relative_to(repo).parts
        if any(p.lower() in SKIP_DIRS for p in rel[:-1]):
            continue
        name = f.name.lower()
        if "protobuf" in name or name.endswith((".pb.go", "_pb2.py")) or "generated" in str(f).lower() or "_test." in name:
            continue
        n += sum(1 for line in f.read_text(errors="replace").splitlines() if line.strip())
    return n


def main() -> None:
    root = common.SCRATCH / "ext" / "survey"
    root.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, url in REPOS.items():
        repo = root / name
        if not repo.exists():
            subprocess.run(["git", "clone", "-q", "--depth", "1", url, str(repo)], check=True)
        commit, date = subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%h %cs"],
                                      capture_output=True, text=True, check=True).stdout.split()
        lang, games, decodes, notes = QUALITATIVE[name]
        rows.append({"name": name, "url": url, "commit": commit, "commit_date": date,
                     "license": license_of(repo), "language": lang, "games": games,
                     "decodes": decodes, "source_lines": lines_of(repo), "notes": notes})
        print(rows[-1], flush=True)
    common.RESULTS.mkdir(exist_ok=True)
    with (common.RESULTS / "p2_survey.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
