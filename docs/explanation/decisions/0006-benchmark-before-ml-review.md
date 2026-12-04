---
title: A full benchmark run before every ML review
status: proposed
date: 2026-11-20
---

# 0006. A full benchmark run before every ML review

- **Author:** CrackedOnTiti
- **Related:** PR #90 (`ml/benchmark.py`, closes #32), [ADR 0004](0004-two-level-fingerprints.md)

## Context
Each ML experiment had its own script and its own way of reporting: leave-one-match-out in `ml/evaluate.py`, per-map shrinkage in `experiments/shrinkage_k/`, Zhang's protocol in `experiments/zhang_protocol/`. Comparing a change with the previous state meant rerunning several scripts with matching settings by hand. A change that improved one evaluation could quietly worsen another, such as the cross-team row.

## Decision
`uv run ml/benchmark.py` runs every evaluation we have, for every profile configuration, and prints one table: AUC, detect@5% and, for Zhang's tests, AP, each with a 95% cluster-bootstrap interval. Every ML change gets a full run before review. The CSV and JSON it writes are committed with the change, and the PR description shows the table next to the previous run's.

## Alternatives considered
- **Keep one script per experiment:** nothing to build, but every comparison stays manual, and an evaluation nobody reran can't catch a regression.
- **Run the benchmark in CI:** the fingerprints are private and not in git, so CI can't run it today. Committing the results with the change is the substitute.

## Consequences
- Every ML PR carries a comparable before/after table, and the results folder becomes the history of the model's performance.
- The benchmark must reproduce the experiments it replaced: PR #90 checks the reference numbers and reproduces the committed experiment CSVs byte for byte.
- A new evaluation is added to the benchmark (`ROWS` in `ml/benchmark.py`), not as a separate script. The teammate-impostor row (#33) is a placeholder until it exists.
- Feature types the benchmark can't express yet need it extended first: distribution distances from the tick features (#96).
- Relies on discipline until the data can be shared with CI.

How the protocol works: `docs/explanation/evaluation-protocol.md` and `docs/how-to/run-the-ml-benchmark.md` (on `feature/benchmark`).
