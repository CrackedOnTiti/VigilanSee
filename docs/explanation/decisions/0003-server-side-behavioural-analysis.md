# 0003. Detect cheating from recorded matches on our servers, not with software on the player's machine

Date: 2026-02-24 (project start) · Status: accepted · Deciders: Thierry Bungaroo

## Context and problem
Cheaters can play blatantly, for example spraying through walls, and get no punishment, and the same goes for trolls and griefers. The industry answer is client-side anti-cheat that runs on the player's machine, often at kernel level (Easy Anti-Cheat, BattlEye, Vanguard). It ties games to one operating system: on Linux those games can't be played at all. It's a permanent burden on the player, a real security and privacy risk because it runs with deep access to their machine, and it's bloat. More broadly, companies impose their software on players instead of building around them so they get a good experience.

We wanted a product at least as good that handles cheating, griefing and trolling, which we can bring to game studios so that players no longer need kernel anti-cheat on their machines.

## Summary
Client-side and kernel anti-cheat force software onto players, lock them to one operating system and create a security and privacy problem; we chose to analyse players' behaviour from recorded matches on our side instead, accepting higher running costs, integration work for studios and slower detection.

## Options considered
- **Client-side anti-cheat on the player's machine, kernel level or not.** The usual route, and it detects cheats as they happen. But it's software imposed on every player, it locks games to one operating system, it's a permanent security and privacy risk on the player's machine, and it's bloat. These are exactly the problems we set out to remove.
- **Server-side analysis of recorded matches.** Nothing installed on the player's machine. Players have no access to the anti-cheat at all, which removes the attack surface a client exposes. It can also look at behaviour such as griefing and trolling, not only cheats.

No other approach was considered: the project exists to take a different path from the usual anti-cheat route.

## Decision and why
Analyse players' behaviour server-side, from recorded matches, away from the player. It's the only option that doesn't impose software on players, and keeping the analysis out of their reach is itself a security gain.

## Consequences accepted
- Running costs are higher from the start, since the analysis runs on our servers.
- Studios have to integrate VigilanSee into their information flow, so that match data reaches us.
- Detection is not instant: it comes from analysing real matches, not from catching a cheat as it runs.
- We expect detection to improve over time as player data accumulates and the models learn from it: slow during the first weeks, then faster, and eventually able to reduce repeat offending. This is a goal, not a measured result yet.
