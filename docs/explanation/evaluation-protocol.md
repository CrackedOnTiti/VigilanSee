---
title: How we measure player identification
status: current
last_reviewed: 2026-12-04
---

# How we measure player identification

Every ML result in this repo (the benchmark, the experiments, the [research log](research-log/README.md)) uses the same protocol. This page explains why it is built that way. How to run it: [Run the ML benchmark](../how-to/run-the-ml-benchmark.md). Options and output files: [`experiments/benchmark/README.md`](../../experiments/benchmark/README.md). The scripts and data behind it: [ML research suite](../reference/ml-suite.md).

## The question
VigilanSee has to tell whether the person playing an account is the account's usual player. So we measure verification: one new map from a player, compared with candidate profiles. The real player's profile should be the closest one, and impostors (other players' maps) should be far.

- **Observation:** one player on one map, described by a fingerprint (`data/fingerprints/`, written by `ml/extract.py`).
- **Profile:** a candidate's per-feature mean and spread over their other maps. It is global, or per map and shrunk toward the global profile (the `k2` and `straub` configurations; see the [per-map shrinkage entry](research-log/2026-11-05-per-map-shrinkage.md)).
- **Trial:** one query map, its distance to its own player's profile (genuine) and to every other candidate's (impostors).

## Metrics
- **detect@5%:** the share of impostors flagged when the threshold lets 5% of the real player's maps raise a false alarm. It is the product number: the false-alarm budget is what a studio would accept against honest players (`FALSE_ALARMS` in `ml/metrics.py`).
- **AUC:** the probability that a genuine distance is smaller than an impostor one. It summarises every threshold, not only the 5% one.
- **AP:** only in Zhang's tests, where the protocol fixes the ratio of positives to negatives, so that AP can be compared with his figures.

The detect@5% threshold is set on the same genuine trials it is scored on, so it is optimistic as an operating point. Use it to compare methods, not as a promise of live performance.

## Rules against leaks
A score is only meaningful if nothing from the query reaches the profile it is compared with.

- **Strict mode** (`--strict`): the query's whole match leaves every candidate's profile, and the z-scoring and the shrinkage prior are computed without it. Maps of the same match are played the same day, by the same team, often on related maps: leaving them in flatters the score.
- **Chronological:** profiles are built only from maps played before the query, as they would be in production.
- **Identity-disjoint fitting:** in Zhang's protocol and the pairwise experiments, anything fitted (scales, pooled variances, standardisation) comes from player folds that contain neither player of the pair being scored.

## Hard cases, measured on their own
- **Cross-team:** the true player's profile comes only from their maps with another team. It asks whether we identify the person or the team. Team transfers are the main known weakness.
- **Teammate impostor:** a placeholder row in the benchmark until issue #33 is done.
- **Zhang's protocol** (arXiv 2608.24893): Test A compares one map with one map, with no profile; Test B compares one map with K earlier maps. It makes our results comparable with published ones (see the [Zhang protocol entry](research-log/2026-11-06-zhang-protocol.md)).

## Confidence intervals
Every value comes with a 95% bootstrap interval, and the bootstrap redraws clusters, never single trials. The trials of one player, or of one match, are not independent: resampling them one by one gives intervals that are too narrow.

- Benchmark rows: clusters of query players (default) or of query matches (`metrics.cluster_bootstrap`).
- Zhang's tests: identity clusters, with each fold's ratio of positives to negatives held fixed (`zhang.measure`).

**Comparing two methods:** overlapping intervals do not mean "no difference", because both methods are scored on the same queries. Use a paired bootstrap: resample once, score both methods on the same draw, and take the interval of the difference. `experiments/shrinkage_k/` does this, as does `experiments/tick_features/` on `exp/tick-features`. A gain counts as established only when the paired interval excludes zero.

## What the protocol does not cover
- **Pro data only:** impostors are other professional players, not a friend playing on someone's account, and nothing here shows the results transfer to ranked play.
- **Multiple comparisons:** experiments report many intervals without correction, so treat one that only just excludes zero as weak evidence.
- **Profile uncertainty:** the bootstrap resamples queries, not profiles.

## The rule
Every ML change gets a full benchmark run before review, with its CSV and JSON committed and the table in the PR description next to the previous run's (`experiments/benchmark/README.md`).
