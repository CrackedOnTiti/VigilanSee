# 0004. Build the service in Rust, keep the ML research in Python

Date: 2026-02-24 (project start) · Status: accepted · Deciders: Thierry Bungaroo and team

## Context and problem
At the start of the project we had to choose the language of the service. The anti-cheat analyses untrusted data and is meant to run for game studios, so security and reliability matter more than anything else. The market for this kind of software is mostly C++. Separately, the project needs machine learning, where the tooling lives mostly in Python.

## Summary
We debated C, C++, Zig and Rust for the service; we chose Rust for its security and reliability and because we believe it's the future, accepting slower development; the ML research stays in Python, the reference for ML, with a possible move to Rust later.

## Options considered
- **C.** The language we all learned to code with, and the one we were most comfortable in. We put that comfort aside for more objective criteria, and C lost for the same reasons as C++.
- **C++.** What the market mostly uses. Rust's security and reliability are unmatched, and we saw more potential in Rust.
- **Zig.** Abandoned: too young and not reliable enough. Rust, even though harder to write, covers everything Zig would, and better.
- **Rust.** Security and reliability, robustness, and the language we believe is the future. Few projects in our field use it yet, which makes it harder to implement, but being among the first to build on Rust from the start is also something we want to be known for. The team wanted to learn it.

For the ML part, the choice was between writing it in Rust from the start or in Python. Python is the reference for creating ML models, so we stayed in its domain.

## Decision and why
The service is written in Rust. The ML research is written in Python and stays outside the running service for now. Once everything works, and only if Rust's support for ML becomes comparable to Python's and we are ahead of schedule, we will try moving the ML part to Rust too.

## Consequences accepted
- Development in Rust is slower than in most languages, and the ecosystem for our use is thinner.
- Two languages in one project. We don't expect much friction: Python changes are quick to make, and the main cost is a CI that also has to check the Python side.
- ML code written in Python doesn't run in the service as is; connecting the two is part of the pipeline work.
- The Rust move for ML is a possibility, not a plan with a date.
