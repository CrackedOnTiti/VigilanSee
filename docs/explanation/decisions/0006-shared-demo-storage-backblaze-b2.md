# 0006. Keep the team's demos in one shared bucket, on Backblaze B2

Date: 2026-03-18 · Status: superseded by 0007 · Deciders: Thierry Bungaroo and team

## Context and problem
Each of us works on a different computer, and there was no single database shared by the whole team. We needed one place to store the demo files that everyone could pull from.

## Summary
We had no shared place for demos across our machines; we chose a remote S3-compatible bucket on Backblaze B2 that everyone could read from, instead of each keeping their own copy.

## Options considered
- **Each member keeps their own copy of the demos.** Nothing to set up, but the data drifts between machines and there is no reference copy.
- **One shared remote bucket.** Everyone pulls the same files from one place.

## Decision and why
A shared bucket on Backblaze B2, accessed from the Rust service through its S3-compatible API.

## Consequences accepted
- The service depends on an external storage provider and its credentials.
- How much we can download depends on the provider's limits. This is what made us change provider (0007).
