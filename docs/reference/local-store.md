---
title: Local store and scoring reference
status: current
last_reviewed: 2027-01-02
---

# Local store and scoring reference

What the scoring engine keeps, and the reference file it scores against. Source of truth: `vigilansee-store/src/sqlite.rs` (schema), `vigilansee-core/src/engine.rs` (engine) and `vigilansee-core/reference/build.py` (reference).

The store is one SQLite file. It is temporary: the intended database is Postgres, behind the same `Storage` trait. The target tables are in the [data model](data-model.md).

## Identities

- **Demo:** the SHA-256 of the file's bytes, 64 lowercase hex digits. Every row carries it.
- **Player:** HMAC-SHA256 of the SteamID text, keyed with `VIGILANSEE_ID_KEY` (at least 32 bytes). No raw SteamID is stored. The in-game name is stored next to the hash, for display only.
- The key is not stored with the data. A program that needs it refuses to start without it.

## File

`<data folder>/vigilansee.sqlite3`, in WAL mode so that a reader (the API) can read while the scheduler writes. `meta.schema_version` is `1`; another version is refused.

| Table | One row per | Columns |
|---|---|---|
| `meta` | setting | `key`, `value` |
| `demos` | stored demo | `seq` (storage order), `hash` (unique), `map` |
| `players` | player of a stored demo | `demo`, `player` (hash), `name`, `vectors` (JSON: 20 habits,buy values, then the inspect, jump and movement counts) |
| `scores` | player of a scored demo | `demo`, `player`, `reference` (version), `status` (`scored` or `no_history`), `earlier_maps` (for `no_history`), `distance`, `typicality`, `score`, `flagged` |
| `score_profile` | map of a score's profile | `demo`, `player`, `profile_demo`, `position` (0 = most recent) |

- Storing a demo twice changes nothing.
- "Earlier" means stored before, by `seq`.
- Scoring a demo replaces all of its scores in one transaction.

## Status record

`<data folder>/status/<hash>.json`, one small file per demo: `stage` (`incoming`, `admitted`, `parsed`, `stored`, `scored` or `rejected`), `reason` and `updated` (seconds since 1970-01-01 UTC). The API writes `incoming` when it takes an upload; the scheduler's local stages write the later stages. Each file is replaced through a temporary file and a rename. Temporary, like the SQLite file.

## Purge

`Storage::purge(demo)` removes, in one transaction: the demo's row, its players' vectors, its scores, and every row of another demo that was computed with this demo in its history. That is:

- a score whose profile used this demo;
- a `no_history` row of one of this demo's players on a later demo. Its `earlier_maps` counted this demo, so it would be out of date.

It returns the demos whose rows were removed that way, so they can be scored again. Scoring them again computes `earlier_maps` from the history that is left, so the count always reflects retained history. Nothing calls it during the testing phase: nothing is cleared, and the demos stay in quarantine.

## Scoring

For each player of a stored demo:

1. The profile is the player's 2 most recent maps stored before this demo. With fewer, the status is `no_history` and there is no score.
2. Each profile map gives the four raw group distances to this map (habits,buy, jump, movement, inspect), each standardised with the reference's mean and spread, then averaged over the groups present.
3. The profile distance is the mean of the 2 map distances.
4. `typicality` is the share of the reference's genuine profile distances strictly smaller than it. `score` is `1 - typicality`, the value shown. `flagged` is `typicality > 0.95`.

Profile size 2 and the cut of 0.95 are the rules of [SUMMARY.md, "Profile size and flag threshold"](https://github.com/CrackedOnTiti/VigilanSee/blob/exp/full-dataset-all/experiments/full_dataset_all/SUMMARY.md#profile-size-and-flag-threshold) ([answers.csv](https://github.com/CrackedOnTiti/VigilanSee/blob/exp/full-dataset-all/experiments/full_dataset_all/followups/profile_size/answers.csv)), for K_max 4 to 8. K_max 10 gives 3; the engine uses 2.

## Reference file

`vigilansee-core/reference/reference-v2.json`, read at startup. Without it, or with an invalid one, nothing is scored. It holds:

| Key | What |
|---|---|
| `format`, `version` | file format (1) and build date with the commit of the builder |
| `provenance` | corpus folder, tick vectors folder and counts, builder, commit, date |
| `baseline` | the 20 habits,buy columns: mean, standard deviation and pooled within-player variance |
| `scales` | mean and standard deviation of each group's raw distance over the sampled pairs |
| `profile` | `k` = 2, variant `all`, the sorted genuine profile distances |
| `flag_cut` | 0.95 |

It has no SteamID, no name and no map or match name, so it is committed. Its counts are in its `provenance` key. It is built from the local research corpus (`data/full_dataset`, not committed) with the research code of `experiments/tick_features/run.py`:

```bash
uv run vigilansee-core/reference/build.py --corpus data/full_dataset --tick-vectors data/full_dataset/tick_vectors_v3
```

v2 replaces v1 after the movement fix of `run.py`. What changed and how it was rebuilt: [the reference README](../../vigilansee-core/reference/README.md#versions).

The engine's golden fixture (`vigilansee-core/tests/fixtures/engine/golden.json`) comes from `vigilansee-core/reference/golden.py`: maps of 4 players under anonymous labels, scored by the research code.
