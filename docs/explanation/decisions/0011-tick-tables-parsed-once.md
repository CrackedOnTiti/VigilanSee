# 0011. Parse each demo once into compact tick-level tables, with the demoparser library

Date: 2026-11-20 · Status: accepted · Deciders: Thierry Bungaroo

## Context and problem
The maximum level of investigation (0005) needs tick-level data: positions, view angles and inputs, every tick. That data lives in the demo files, which are large, and every time a demo is read it has to come out of quarantine and go through the parser again. Many different behaviour features are computed from the same demos. We also needed a parser that reads CS2 demos reliably.

## Summary
Re-reading large demos for every feature is slow and expensive; we chose to parse each demo once into small tables holding only the data we need, using the demoparser library, accepting the storage and runtime this costs.

## Options considered
For how to use the data:
- **Re-read the demo each time a feature needs something.** Every pass goes back through quarantine and over the whole demo file.
- **Parse each demo once and store only the data we need in tables.** The tables are a few megabytes instead of the whole demo, much faster to go through and cheaper to run on our machines.

For the parser:
- **demoparser** (the Rust core behind the Python package demoparser2). Established and known to be good for CS2.
- **source2-demo**, a Rust parser for Source 2 games. More recently maintained, but its CS2 support was young.
- **Writing our own.** Possible, and we may do it later: we only use part of demoparser. Not worth it now.

## Decision and why
Parse each demo once into tick-level tables with demoparser. Extracting only what we need is far more efficient than going back to the full demo every time. demoparser is the proven option for CS2, and its core is Rust. The research code uses it through its Python package; the production intake uses the same Rust library.

## Consequences accepted
- Parsing takes runtime and the tables take storage. Storage is the biggest issue today: the team has no synchronised storage that everyone can reach through an API.
- We depend on demoparser and its updates.
- Writing our own parser for just the parts we use stays an option for later, not a priority.
