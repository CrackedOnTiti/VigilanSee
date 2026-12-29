---
title: Demo parsing cost, a parser of our own, and untrusted demos
date: 2026-12-28
author: CrackedOnTiti
status: in progress
last_reviewed: 2026-12-29
---

# Demo parsing cost, a parser of our own, and untrusted demos

## Question

Where do the time and memory go when we parse a demo with demoparser2? Would a parser of our own be faster or lighter? And how safe is it to parse demos uploaded by people we don't control?

## Method

Profiling of demoparser2 0.42.2 on five development demos, alone and five at once. A Rust prototype parser that decodes frames, game events and player entities, checked value by value against demoparser2. Fuzzing and crafted files against both parsers, then the cost of cheap defences ([experiment summary](https://github.com/CrackedOnTiti/VigilanSee/blob/exp/demo-parsing/experiments/demo_parsing/SUMMARY.md)).

## Result

Today's full extraction takes 10.2 to 19.1 s per demo, and about 40 % of that is Python and DataFrame work after the parse ([p1_requests.csv](https://github.com/CrackedOnTiti/VigilanSee/blob/exp/demo-parsing/experiments/demo_parsing/results/p1_requests.csv)). The prototype matches demoparser2 on what it decodes, but a batch of five ends in 5.2 s against 4.9 s for demoparser2. Its one clear gain is memory: 37 to 46 % lower peak RSS ([p2_bench.csv](https://github.com/CrackedOnTiti/VigilanSee/blob/exp/demo-parsing/experiments/demo_parsing/results/p2_bench.csv)). The prototype had no failure in 5,979,395 fuzz runs ([p3_fuzz_vsdem.csv](https://github.com/CrackedOnTiti/VigilanSee/blob/exp/demo-parsing/experiments/demo_parsing/results/p3_fuzz_vsdem.csv)); demoparser2 had several, where a small file makes it hang, use gigabytes of memory, or panic ([p3_fuzz_dp2.csv](https://github.com/CrackedOnTiti/VigilanSee/blob/exp/demo-parsing/experiments/demo_parsing/results/p3_fuzz_dp2.csv)). We fixed those in demoparser itself, as pull requests from our fork.

## What it changed

We keep demoparser2 for now. The only benefit of our own parser is the memory it saves. It doesn't parse anything faster, and it would be one more tool to maintain: every big update to the demo format means reworking it, and keeping several versions for demos of different ages. That isn't realistic for our current research. We are still testing our own parser and will come back to it later. The prototype's frame check stays useful at intake, at 0.15 to 0.30 s per demo ([p3_defences_cost.csv](https://github.com/CrackedOnTiti/VigilanSee/blob/exp/demo-parsing/experiments/demo_parsing/results/p3_defences_cost.csv)).

## Caveats

Five demos, one machine. The prototype only decodes 7 of the 31 properties of today's request, so its speed on the full request is not measured. Fuzzing ran under 2 hours per target.

## Links

- Branch: `exp/demo-parsing`
- Full write-up: <https://github.com/CrackedOnTiti/VigilanSee/blob/exp/demo-parsing/experiments/demo_parsing/SUMMARY.md>
