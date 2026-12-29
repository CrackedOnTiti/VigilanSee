---
title: Performance axis and indicators
status: current
last_reviewed: 2026-12-27
---

# Performance axis and indicators

Date: 2026-12-27. Author: Thierry Bungaroo.

## The axis: memory

We chose memory as our priority performance axis.

The question that matters for the beta is how many demos VigilanSee can process at once without crashing, while it also scores the demos already parsed. Memory decides that number. It also decides which machine we need, and we do not plan to ask for bigger resources right away.

Time is not ignored. We will still optimise it, but it comes second for now.

## Where we start

Parsing the largest demo we measured (534 MB) peaks at about 2.8 GiB of memory, and one map takes 29 to 65 seconds ([extraction timings](../../ml/ticks/TIMINGS.md)). Uploads are capped at 1 GB for the beta, because the malware scan cannot go past 2 GB.

At 2.8 GiB per demo, five demos at once would need about 14 GiB for parsing alone, before the database and the scoring. Our target cannot be reached by adding machines only: we have to lower the memory each demo needs.

## Target

Five demos processed at the same time, each in under one minute.

## Indicators

- Peak memory and CPU of each block of the stack: core, database, parser, and later GPU.
- Peak memory per demo.
- Demos processed per hour.
- Cost per demo on the virtual machine.

## How we will see them

The local web page shows one tile per block of the stack, with its peak memory and CPU. Clicking a block opens its detail: for example the parser handling four demos, with the memory and CPU of each one, and the capacity left. This is why the local page exists: to debug the pipeline without running fifty commands.

## How we will improve it

Once the measurements are in place, the levers are the algorithm itself, the way the demo file is read, and skipping or reordering steps. Each change is measured again against the same indicators.
