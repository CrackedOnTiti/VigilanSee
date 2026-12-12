---
title: Secure demo intake
status: proposed
date: 2026-11-24
---

# 0008. Secure demo intake

## Context

There are two kinds of demo files that we will use, the ones uploaded by us and the ones uploaded by the beta testers.
We need a way to check if a demo file sent by the beta testers is safe before using it for analysis.
This is the point of this sytem, making sure a demo file is safe before usage so it does not damage our servers, databases or models.

## Desicison

We put incoming files in a folder then run checks on those files to validate them. Once the files are validated we can begin extraction in rust with something like demoparser2. We then put the data we want from the files into a local databse. And finally we sync to huggingface.

## Alternatives considered

## Consequences
