# 0012. Parse and score demos in parallel with a fixed worker pool

Date: 2026-12-10 · Status: proposed · Deciders: Thierry Bungaroo

## Context and problem
The core service has to take every demo dropped in `incoming/`, run it through the intake (quarantine, validation, sandboxed parse), store the result and score the players. Running one demo at a time was only meant for the first test phase. In the long run the service handles a large volume of demos, and one parse takes tens of seconds per map (see the research log entry on the tick extractor), so a single queue would fall behind.

The intake and the sandbox are libraries the scheduler calls directly, and each sandboxed parse already runs in its own container with its own memory and CPU limits. The question is how many demos to process at once, and whether scoring waits for parsing.

## Summary
We had a pipeline that would fall behind with one job at a time; we weighed keeping one job, a fixed pool and an adaptive pool; we chose a fixed pool sized at startup, with parsing and scoring running at the same time, because it scales now and keeps the core simple until the foundation is built. Adaptive sizing comes after.

## Options considered
- **One job at a time.** Simplest and safest, and enough for testing. Doesn't scale to the volume the service is meant for.
- **Fixed pool, sized at startup.** The number of workers is computed once from the machine (free memory and cores divided by what one sandboxed parse is allowed) and the number of demos waiting. Predictable and easy to test. Doesn't react if the load changes during a session.
- **Adaptive pool, recalculated while running.** Uses the machine best, but needs the core foundation and real measurements first.

## Decision and why
A fixed pool now, recalculated adaptively once the core foundation works. Parsing and scoring run at the same time rather than one after the other, so the pipeline stays smooth. When no parsing is going on, scoring can use the capacity parsing would have used.

## Consequences accepted
- Several demos are processed at once, so the data written by parsing and read by scoring can change while a score is computed. How to keep that consistent is a separate decision ([0013](0013-data-consistency-during-scoring.md)).
- The pool size depends on the machine; it has to be logged with every run so performance measurements are comparable.
- Adaptive sizing is postponed. It will be introduced as a measured change (before and after), not assumed to be better.
