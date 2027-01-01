---
title: Typicality score
status: current
last_reviewed: 2026-12-27
---

# Typicality score

The scoring layer in `vigilansee-core`, module [`score`](../../vigilansee-core/src/score/mod.rs). It turns distances between maps into a score. It does not extract features, read files or touch the database. For the full API, run `cargo doc -p vigilansee-core --open`.

The Python reference implementation is on the `exp/tick-features` branch: `experiments/typicality/run.py` (`typicality`), `experiments/typicality/profile.py` (profiles), `experiments/tick_features/run.py` (`set_distance`) and `experiments/learned_weights/run.py` (`fold_frames`, the standardisation). The spec is the section "The score, as built" of `experiments/typicality/SUMMARY.md` on that branch.

## Formula

1. **Distance of a pair of maps.** Each group of the best set (habits,buy, jump, movement, inspect) is standardised: `z = (x - mean) / std`, with the mean and sample standard deviation (n - 1) of that group over the reference pairs. The distance `d` is the mean of the `z` of the groups present, with equal weights.
2. **Reference.** A sorted list of genuine distances (two maps of the same player) from other players. One pooled list by default. A list per context (same map name, different map names) is possible.
3. **Typicality.** `t = (number of reference values strictly smaller than d) / (size of the list)`.
4. **Shown value.** `1 - t`. It is not a probability.
5. **Profile.** Against a profile of `k` maps, `d` is the mean of the `k` map-to-map distances. Its reference holds genuine profile distances built with the same `k`. The distances are sorted before they are summed, so the order of the maps never changes `d` or `t`.

## Inputs and outputs

| Type | Input | Output |
|---|---|---|
| `GroupDistances` | four raw distances, `None` for a missing group | checked distances |
| `Standardiser` | reference pairs (`fit`) or given scales (`from_scales`) | `d` for a pair |
| `Reference` | genuine distances | `Typicality` for a `d` |
| `References` | one pooled list, or one list per `Context` | `Typicality` for a `d` and its context |
| `ProfileDistance` | the `k` map-to-map distances | profile `d` and `k` |
| `ProfileReference` | `k` and a `Reference` | `Typicality` for a profile `d` |
| `Typicality` | | `value()` is `t`, `shown()` is `1 - t` |

Every failure is a `ScoreError`. No function returns a default score.

## Edge cases

| Case | Behaviour |
|---|---|
| Empty reference | `Reference::new` fails with `EmptyReference`: no score. |
| One-element reference | `t` is 0 or 1. |
| `d` equal to reference values | Not counted: strictly smaller only. |
| Same profile distances in another order | Same `d`, bit for bit, and the same `t`: ties are decided on the order-independent mean. |
| `d` below or above every value | `t` is 0 or 1. |
| A group with zero spread: all its present reference values are equal | `ZeroSpread`: refused whatever the number of values, checked on the values themselves, so rounding cannot turn a constant group into a tiny spread. Never divided by zero. |
| A group with fewer than two reference values | `TooFewValues`. |
| A missing group in a pair | Left out of the mean. No group at all gives `NoGroup`. |
| NaN or infinity anywhere | `NonFinite`. A missing group is `None`, never NaN. |
| No list for a pair's context | `NoReferenceForContext`: no fallback to the other list. |
| Profile with no map, or `k = 0` | `EmptyProfile`. |
| Profile `k` differs from its reference's `k` | `ProfileSizeMismatch`. |

Three points differ from the Python code on purpose. Python treats a NaN distance as missing and drops non-finite reference values without a word; here they are errors. Python divides by a zero spread; here it is refused. Python sums a profile's distances in input order, so its mean can be one rounding step away from the sorted sum used here; at an exact tie with a reference value, the two can then count one reference value differently. The golden fixtures have no such tie.

## Tests

- [Golden test](../../vigilansee-core/tests/typicality_golden.rs): the Python functions run on [synthetic fixtures](../../vigilansee-core/tests/fixtures/typicality/) (300 reference pairs, 200 pairs to score, 160 profiles with k = 1, 2, 3 and 5). Distances and scales must match within `1e-12`; every `t` must match exactly. The command that rebuilds the fixtures is at the top of the test.
- [Edge cases](../../vigilansee-core/tests/typicality_edges.rs): one test per row of the table above.
- [Map order](../../vigilansee-core/tests/typicality_order.rs): every permutation of random profiles (fixed seed, k = 1 to 6) gives the same `d` and `t`, against a reference that holds the order-dependent means, and Keyne's case (k = 3, references 1/100 to 100/100) as a named regression test.

## Not done

- No feature extraction: the group distances come from elsewhere.
- Not wired into the scheduler's Score stage, and nothing is read from or written to the database.
- No choice of which maps make a profile, and no fitting of references by fold: callers give the lists.
- The context split exists in the types but is not the default.
