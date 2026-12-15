# 0007. Move the shared demo bucket from Backblaze B2 to Cloudflare R2

Date: 2026-04-22 · Status: superseded by 0008 · Deciders: Thierry Bungaroo and team

## Context and problem
After implementing the shared bucket on Backblaze B2 (0006), we found out too late that the amount we could download from it was limited. The project needs to pull demos repeatedly, by every member, so download limits are a blocker.

## Summary
B2's download limits didn't fit a project that pulls demos all the time; after trying alternatives, we moved to Cloudflare R2, which doesn't limit downloads, accepting less storage space.

## Options considered
- **Stay on Backblaze B2.** Already implemented, but its download limits block the way we use the data.
- **Cloudflare R2.** S3-compatible, so the client code barely changes, and downloads aren't limited. Storage space is limited.

We tried several other options before settling on R2.

## Decision and why
Move to Cloudflare R2. It removed the download limit, which was the blocking problem, and the S3-compatible API kept the change small.

## Consequences accepted
- Less storage space than we would like.
- The service still depends on an external provider for its data.

## What happened next
In December 2026 the bucket approach was dropped altogether: demos now enter through a local quarantine intake (0008), and the shared copy of the data is expected to live on Hugging Face (to be recorded in its own ADR).
