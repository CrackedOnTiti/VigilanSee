# 0013. Keep player data consistent while parsing and scoring run at the same time

Date: 2026-12-10 · Status: proposed (open) · Deciders: Thierry Bungaroo; to be owned by Aalaaïddine

## Context and problem
Parsing and scoring run in parallel ([0012](0012-pipeline-concurrency.md)). Scoring reads a player's existing data as the baseline for an analysis, while the parser may be adding new data for the same player at the same moment, so the same demo could get a different score depending on timing. Scoring also writes back: at the end of an analysis, the core stores data that helps score that player in the future. Many updates to the same player rows at once risk conflicts and lost or inconsistent updates.

## Summary
Parallel parsing and scoring both touch the same player data; the direction is a component in the middle that owns writes to it and keeps it consistent while demos are processed; the design is not decided yet.

## Options considered
- **Let parsing and scoring write to the database directly.** Nothing extra to build, but this is the risk described above: concurrent updates to the same player data.
- **A component in the middle that owns reads and writes to player data** and keeps it consistent while demos are being processed, for example by applying changes as each piece of processing finishes. Its exact design is open.

Other options have not been weighed yet. They are to be added here before a decision.

## Decision and why
Not decided. Direction: the component in the middle. To be designed with Aalaaïddine, who builds the intake and the data layer.

## Consequences accepted
- Until this is decided, the first version of the scheduler keeps scoring and writes behind interfaces, so the chosen design can be plugged in without rewriting the pipeline.
- Scores computed before this is settled may depend on processing order.
