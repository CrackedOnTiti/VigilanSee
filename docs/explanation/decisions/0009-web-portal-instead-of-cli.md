# 0009. Drop the terminal client: one web portal for the team and for clients

Date: 2026-11-05 · Status: accepted · Deciders: Thierry Bungaroo

## Context and problem
The original plan included a terminal client (a full-screen TUI) for using VigilanSee. The idea came from an internship where I was building a TUI for another project and thought it would suit ours. During that internship I ran into all the friction it brings: it depends on the terminal's size, clients don't have or use terminals, the display can differ for countless reasons, and overall it's a pain to maintain and to impose on users. The client was started in March, but by November it was clear that it was costing more than it would ever give back.

## Summary
A terminal client turned out to be costly to maintain and unusable for clients; we weighed keeping it for the team next to a local portal, and dropped it for a single web portal that serves the team locally and clients through exposed routes.

## Options considered
- **Keep the terminal client for everyone.** Clients don't use terminals, and the client is fragile across terminals and displays.
- **Keep a terminal client for the team, and a web portal kept local until it's ready to be exposed to clients.** Two interfaces to build and maintain, for little benefit.
- **One web portal.** A locally hosted site the team works with, with some routes exposed for clients and beta testers. Easier to maintain, for us and for clients.

## Decision and why
Drop the terminal client and do everything in one web portal. It's objectively easier to maintain on both sides, and one interface instead of two removes work that wasn't worth doing.

## Consequences accepted
- The portal becomes the only user interface: for the team during development, and for clients and beta testers through the routes we expose.
- The team has no terminal tool; everything goes through the portal or the service's API.
- The terminal client's code is not continued. It stays in the repository's history, kept by an archive tag.
