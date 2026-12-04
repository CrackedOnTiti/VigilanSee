---
title: Run the ML benchmark
status: current
last_reviewed: 2026-12-04
---

# Run the ML benchmark

Do this for every ML change, before asking for review. Why the protocol looks the way it does: [How we measure player identification](../explanation/evaluation-protocol.md).

## Before you start
- `uv` is installed. The scripts pin their own dependencies in inline metadata, so there's no environment to set up.
- The fingerprints are in `data/fingerprints/`, as flat `<match>__<demo>.csv` files (one per map). They are not in git. Get them from the team. Regenerating them from demos with `ml/extract.py` doesn't work as is yet (issue #97), see [known issues](../reference/ml-suite.md#known-issues).

## Steps
1. From the repo root, on your branch, run the full benchmark:
   ```bash
   uv run ml/benchmark.py
   ```
   It runs `habits,buy`, every row and every profile configuration. To test another feature set, pass it as the first argument (`uv run ml/benchmark.py habits,buy,strafe`).
2. While iterating, use `--fast` (fewer bootstrap resamples) or `--only lomo,xteam` for a quick check. These runs get a suffix and never replace a full run, but they don't count for review.
3. Commit the two files it writes with your change:
   - `experiments/benchmark/results/<date>_<features>.csv`
   - the `.json` next to it, which records the git commit, seed, versions and run times.
   The JSON flags a run made with uncommitted changes. Rerun after committing, so the run matches the code under review.
4. In the PR description, paste the table it printed next to the previous run's, and say which rows moved.

## Reading the result
- Look at the paired comparison, not at whether two intervals overlap. The benchmark shows one interval per method; for "is B better than A", see [Comparing two methods](../explanation/evaluation-protocol.md#confidence-intervals).
- `xteam` rests on few transfer players, so its intervals are wide. Don't claim a cross-team gain from it alone.

## If something fails
- **`ValueError: No objects to concatenate`:** `data/fingerprints/` is missing or empty, or you are not at the repo root. See "Before you start".
- **Numbers differ from the previous run on the same code:** check the JSON. The seed, the number of resamples (`--fast`) and the fingerprint files must all match.

Every option and every output column: [`experiments/benchmark/README.md`](../../experiments/benchmark/README.md).
