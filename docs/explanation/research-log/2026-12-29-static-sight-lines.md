---
title: Static sight lines on Dust II
date: 2026-12-29
author: keynepekar
status: in progress
last_reviewed: 2027-01-03
---

# Static sight lines on Dust II

## Question

Can we check a static sight line at the start of an engagement? Which tick still has both players on a lethal hit?

## Method

We compared an indexed triangle mesh with a full scan and tested a grid on synthetic walls.
[Awpy-data release 2000955](https://github.com/pnxenopoulos/awpy-data/releases/tag/2000955) supplies the mesh.
The [MIT licence](https://github.com/pnxenopoulos/awpy-data#licensing) covers the scripts. Valve owns the map data.
We kept it outside Git.

## Result

On [Dust II](../../../experiments/map_geometry/dust2.csv) the index blocked 592 of 1,587 segments.
The scan agreed on 20 sampled segments. The [grid](../../../experiments/map_geometry/benchmark.txt)
closed gaps in the synthetic scene.

In a [separate sample of 27 demos](../../../experiments/map_geometry/damage.csv), the damage tick
gave no usable pairs on lethal AK hits. The previous tick gave 1,417 of 1,429.
Among the 2,817 nonlethal pairs usable at both ticks, 18 changed their obstruction result.

## What it changed

Use the index for event checks. Sample the previous tick for both players when studying lethal hits.
Leave missing pairs unknown.

## Caveats

The previous tick gives us positions. We still need independent in-game checks of visibility.
The map revision needs confirmation. Smoke and moving doors are outside this test.

## Links

- [Issue #160](https://github.com/CrackedOnTiti/VigilanSee/issues/160)
- [Source, timings and protocol](../../../experiments/map_geometry/SUMMARY.md)
- [Comparison](../map-geometry.md)
