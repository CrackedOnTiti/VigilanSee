# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = []
# ///
"""Part 3: coverage-guided fuzzing of the prototype with cargo-fuzz (libFuzzer).

Usage: uv run experiments/demo_parsing/p3_fuzz_vsdem.py MINUTES TARGET [TARGET ...]
Needs a nightly toolchain and cargo-fuzz 0.13.2 (`cargo install cargo-fuzz --locked`), and the
seeds from p3_seeds.py. Targets (rust/fuzz/fuzz_targets/):
  frames      header, frames, decompression, messages, game events (seeds: cut demos)
  entities    send tables, string tables, baselines, entity updates (seeds: cut demos)
  sendtables  the send tables alone (seeds: send-table payloads)
All targets run at once, one libFuzzer process each, with -rss_limit_mb=2048 (a larger
allocation is a finding), -timeout=10 (an input slower than 10 s is a finding) and
-max_len=4000000 (the largest seed is 2.7 MB).
The corpus grows in rust/fuzz/corpus/ and crash files land in rust/fuzz/artifacts/, both never
committed. Writes results/p3_fuzz_vsdem.csv (one row per target: runs, seconds, coverage,
corpus, findings) and results/p3_fuzz_vsdem_findings.csv (one row per crash file).
"""
import csv
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402

FUZZ = HERE / "rust" / "fuzz"
SEEDS = {"frames": "demo", "entities": "demo", "sendtables": "sendtables"}


def main() -> None:
    minutes = float(sys.argv[1])
    targets = sys.argv[2:] or ["frames", "entities"]
    logs = common.SCRATCH / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    procs = {}
    t0 = time.time()
    for t in targets:
        corpus = FUZZ / "corpus" / t
        corpus.mkdir(parents=True, exist_ok=True)
        seeds = common.SCRATCH / "fuzz" / "seeds" / SEEDS[t]
        for s in seeds.iterdir():
            if not (corpus / s.name).exists():
                shutil.copy(s, corpus / s.name)
        log = (logs / f"fuzz_vsdem_{t}.log").open("w")
        cmd = ["cargo", "+nightly", "fuzz", "run", "-O", t, str(corpus), "--",
               f"-max_total_time={int(minutes * 60)}", "-rss_limit_mb=2048", "-timeout=10",
               "-max_len=4000000", "-print_final_stats=1"]
        procs[t] = (subprocess.Popen(cmd, cwd=FUZZ.parent, stdout=log, stderr=subprocess.STDOUT), log)
    for t, (p, log) in procs.items():
        p.wait()
        log.close()
    rows, findings = [], []
    for t in targets:
        text = (logs / f"fuzz_vsdem_{t}.log").read_text(errors="replace")
        stat = {k: v for k, v in re.findall(r"^stat::(\w+):\s+(\d+)", text, re.M)}
        last = re.findall(r"#(\d+)\s+\w+\s+cov: (\d+) ft: (\d+) corp: (\d+)/(\S+)", text)
        arts = sorted((FUZZ / "artifacts" / t).glob("*")) if (FUZZ / "artifacts" / t).exists() else []
        kinds = re.findall(r"==\d+== ERROR: libFuzzer: (\S+)|^(thread '.*' panicked at [^\n]+)", text, re.M)
        rows.append({"target": t, "minutes": minutes, "runs": stat.get("number_of_executed_units", ""),
                     "execs_per_s": stat.get("average_exec_per_sec", ""),
                     "peak_rss_mb": stat.get("peak_rss_mb", ""),
                     "cov": last[-1][1] if last else "", "features": last[-1][2] if last else "",
                     "corpus_units": last[-1][3] if last else "", "findings": len(arts),
                     "exit": procs[t][0].returncode})
        for a in arts:
            findings.append({"target": t, "file": a.name, "bytes": a.stat().st_size,
                             "kind": a.name.split("-")[0]})
        if kinds:
            findings.append({"target": t, "file": "(log)", "bytes": "",
                             "kind": "; ".join(sorted({k[0] or k[1][:160] for k in kinds}))})
    common.RESULTS.mkdir(exist_ok=True)
    with (common.RESULTS / "p3_fuzz_vsdem.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with (common.RESULTS / "p3_fuzz_vsdem_findings.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["target", "file", "bytes", "kind"])
        w.writeheader()
        w.writerows(findings)
    common.write_machine("p3_fuzz", {"cargo_fuzz": "0.13.2", "toolchain": subprocess.run(
        ["rustc", "+nightly", "--version"], capture_output=True, text=True).stdout.strip(),
        "wall_s": round(time.time() - t0)})
    for r in rows:
        print(r)
    for f_ in findings:
        print(f_)


if __name__ == "__main__":
    main()
