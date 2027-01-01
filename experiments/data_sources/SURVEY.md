# Data sources for per-player profiles over many games

The weapon-cell idea builds one profile per player, map, side and weapon class over many games. On the
250 maps of the full dataset, players have about 4 maps each, so it could not be tested. This survey looks
for data where the same player appears in many games, ideally 10 or more on one map, with an identity
label we can grade against. It is a search only: no experiment was run on any of the data.

All counts below come from [candidates.csv](candidates.csv), one row per candidate. The repeat counts
were made with [repeats.py](repeats.py) on small metadata files, which were then deleted. No SteamID,
ordinary player name or match id is committed.

## What was searched, and where

- Hugging Face: dataset search for cs2, csgo, counter-strike, demo, hltv, faceit; dataset cards, file
  lists and sha256 of every candidate; the other revisions and sister sets of `blanchon/opencs2_dataset_demo`.
- GitHub: repository search for CS2 demo datasets and player identification code.
- Kaggle: one dataset page, for its license. Kaggle downloads need an account, so none were made.
- Zenodo: the public records API, two queries before it stopped answering.
- Papers on arXiv: same-player verification in CS2, CounterStrike-25K, AntiCheatPT.
- Platforms: PureSkill.gg data docs (read). FACEIT developer docs answer with a Cloudflare challenge, so
  they were not read; the Data API needs a key and an account, so it was not used.
- HLTV was not used: it is behind Cloudflare and our rules forbid bypassing it.

Readings taken where something was unclear:

- "Same map" counts one player on one map name, both sides together. The data cannot split sides without
  the tick tables.
- Counts are per map (one demo or one map folder), not per series, unless a column says matches.
- A license on a card that describes something else (screenshots, renders) was not taken to cover the demos.

## Ranking

Ranked by how well each would let us test per-player, per-map, per-weapon profiles over many games.

| Rank | Candidate | Players with 10+ maps on one map | Verdict |
|---|---|---|---|
| 1 | cs2-s-tier-demos (GitHub mirror of Kaggle) | 263 | Usable with limits: Parquet tables, not demos; terms forbid profiling outside the public pro role |
| 2 | opencs2_dataset_demo, all demos (our current source) | 59 | Usable with limits: four weeks of one patch, nobody reaches 20 on one map |
| 3 | cs2dem (PriceWang) | not countable | Not usable now: gated, needs an access request; license unknown |
| 4 | cs2-movement-identification registry | not countable | Not usable: HLTV links only, no license |
| 5 | CounterStrike-25K | none | Not usable: player slots reset per match |
| 6 | chimera-cs2 demos | not counted | Usable with limits: 555 demos, terms of the demos unclear |
| 7 | cs2povarchive demos | not counted | Usable with limits: two events, no provenance |
| 8 | CQ-AVATAR | none | Not usable: SteamID kept but no match column; card bans profiling |
| 9 | PureSkill.gg CSDS | none | Not usable: IDs reset per match; terms forbid identification |
| 10 | CS2CD | none | Not usable: labels reset per match |
| 11 to 17 | aldigobbler, CounterQuant, POV renders, verification paper, faceit-matches, FACEIT API, other sets | none | Not usable: no license, not public, no ID, or no data released |
| 18, 19 | ESTA, Counter-Strike Deathmatch (CS:GO) | not counted | CS:GO last resort, kept apart: demoparser2 reads CS2 only |

No matchmaking, Premier or FACEIT source was found with tick data and IDs that persist across matches.
Every public one replaces the IDs per match (PureSkill.gg, CS2CD) or keeps only aggregates.

Two findings matter beyond the ranking:

- The full `opencs2_dataset_demo` is much richer than the 250 maps we used: 873 players have 10 or more
  maps in it. But it covers four weeks, so only 59 players have 10 or more maps on one map, and none have 20.
- The S-tier set covers 2023 to 2026 and patches 13961 to 14191. There, 263 players have 10 or more maps on
  one map, and 184 have 20 or more. 58 of its maps are the same matches as maps in `opencs2_dataset_demo`,
  which has the raw demos: an adapter can be checked on them.

## Using the best candidates

### cs2-s-tier-demos

- Size: 133.7 GB raw in 74 release assets of 0.51 to 1.9 GB (median 1.87 GB). The cleaned tables are
  1.7 GB and already give line-ups and the counts above.
- Disk: the whole set does not fit our allowance. Streamed one asset at a time, it needs about 2 GB of
  scratch plus whatever we keep. The `ticks` table is about 84 % of the bytes (the set's README); keeping
  only kills, shots, damages and a reduced tick table should be far smaller. Not measured.
- Download: anonymous from GitHub releases, no account. The time depends on the link and was not measured.
- What the `experiments/full_dataset/` scripts need:
  - `fetch.py` downloads `.dem` from Hugging Face and runs `ml/ticks/extract_ticks.py` (demoparser2). Here
    there is no `.dem`: it needs a new source (release assets, size and hash from the set's manifests) and
    no parse step.
  - An adapter from the awpy 2.0.2 tables to our tick schema. The README lists position, view angles,
    health, armour and weapon per tick. Button and command columns are probably absent, so the mouse and
    command features would not be computable. The 58 shared maps allow a direct comparison with our own
    extraction.
  - `select.py` and `manifest.py` can read line-ups from `maps.parquet` in place of the Hugging Face
    metadata. Pro names come from `players.parquet`.
- Terms: research and teaching only, no commercial use, and no identifying or profiling players "outside
  their public professional role". Our use profiles pros on their public matches, which seems inside that
  role, but Thierry should decide. The Kaggle original only says "Other (specified in description)".

### opencs2_dataset_demo, all demos

- Size: 935.4 GB, 1,988 demos, CC BY 4.0. The existing scripts work as they are; `select.py` only needs a
  higher `TARGET_MAPS`.
- Disk: `fetch.py` keeps at most 3 demos at once and then only tick tables and fingerprints.
- Time: about eight times the bytes of the 283-map stream (see `dataset_counts.csv` on the full-dataset
  branch). It raises maps per player, but not maps per player on one map: it cannot test the cell idea at
  20 games.

## Terms that stay unclear

- cs2-s-tier-demos: the profiling clause, for an anti-cheat.
- CQ-AVATAR: CC BY 4.0, yet the card lists profiling and cheat detection as out of scope.
- cs2dem: license "unknown", gated.
- chimera-cs2: the MIT license is written for screenshots, not the demos.
- cs2povarchive: Apache 2.0 with no source or provenance.
- FACEIT: developer terms not read (Cloudflare challenge).

## Checks and one mistake

The small checks downloaded at most three small files per candidate and deleted them. One mistake: a
shallow clone of ESTA fetched 7.5 GB, because its data sits in git, not in LFS. Only its license, README
and file list were read, and it was deleted at once. Nothing from it was opened or used.
