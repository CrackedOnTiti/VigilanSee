# Full dataset: 250 public pro maps, and the comparisons rerun on them

The first comparisons ran on 14 maps, 40 players and 4 transfer players. The team then lost most of its
dataset. This folder rebuilds a larger set from public pro demos and reruns the comparisons on it. The
14-map results stay as they are, in their own folders. Nothing here decides which feature groups the core
uses: the numbers are for the team.

## Sources

Every candidate's dataset card was read at the revision below. Only a card that states a license allowing
research use was accepted.

| Dataset | License on the card | Revision | Used | Maps |
|---|---|---|---|---|
| `blanchon/opencs2_dataset_demo` (the old name `blanchon/cs2_dataset_demo` redirects to it) | CC BY 4.0 | `912a363098feec3f220e41d68634d2f71676c28b` | yes | 250 of 283 streamed |
| `cs2povarchive/cs2-demos` | Apache 2.0 (the card holds only the license line) | `fe6882d760d3946fd6a6734c29f9b7e0566b5cc8` | no: one source was enough, and its card says nothing of where the demos come from | 0 |
| `KEDevO/CounterQuant-CS2-Demos` | none readable: the Hub answers 404 (not public, or gone) | none | no | 0 |

Attribution, as the card asks: "HLTV CS2 Demos Dataset", by blanchon, CC BY 4.0, on Hugging Face. The
card says the demos are mirrored from HLTV's public demo download, provided by the tournament organisers,
that users must respect the tournaments' original terms, and that the dataset exists for research,
analytics and ML use. The dataset is public and not gated: nothing asked for a login.

Every map used is listed in [manifest.csv](manifest.csv): dataset, revision, license, file path in the
dataset, size, sha256 (checked against the Hub's LFS hash on download), map, patch, event, teams, HLTV
date and match id, the local names, the status, and the public player names HLTV lists. No SteamID is in
any committed file: `manifest.py` refuses to write one.

## Selection

[select.py](select.py) reads only the metadata Parquet of the dataset (no demo). Its rules, fixed before
any download:

- Pro matches only: every map comes from HLTV's results.
- No PGL Major Singapore 2026 map: any event whose name contains "Singapore" or "Major" is refused, and
  `fetch.py` refuses such a name again before a download. No such event is in the dataset anyway.
- Teams are rosters: two 5-player groups sharing 3 or more players are one team (the rule of
  `ml/evaluate.py`). A transfer player plays for two or more teams.
- Whole matches only. Greedy: each round takes the match that adds the most missing matches of a transfer
  player with one of his teams, up to 2 per team; ties go to the most recent match.

From [selection_counts.csv](selection_counts.csv): the dataset holds 1,988 demos, all on patch 14141 and
played from 2026-03-23 to 2026-04-20, so "recent" only orders the ties; it has no held-out event. Its
metadata shows 58 transfer players. The greedy phase stopped when every transfer player had 2 matches with
each team or no match left to give him: 283 maps in 130 matches, with all 58. The second phase (more
matches for players with few) added nothing: the first one already passed its 200-map cap.

## Streaming

[fetch.py](fetch.py), 3 workers: each downloads one demo, checks its sha256, sets its file date to the
HLTV match date (`played_on` is read from it), extracts its tick tables with `ml/ticks/extract_ticks.py`
and its habits,buy fingerprints with command buttons (`fingerprints.py --command-buttons`, as in the V1
rerun), checks both and deletes the demo. At most 3 demos were on disk at once. The tick tables, count
vectors and fingerprints stay in `data/full_dataset/`, never committed.

[manifest.py](manifest.py) then:

- names the rosters of the 37 demos that carry no team name, from the name the same roster has on other
  maps (3 or more shared players). 4 maps were fixed this way; 33 found no named roster and were set
  aside: 23 from PGL Astana 2026 qualifiers, 5 from European Pro League Series 6, 3 from United21 League
  Season 46 and 2 from CCT events (rows with status `failed` in [manifest.csv](manifest.csv));
- gives every row the player's HLTV name. In-game names change between matches (sponsor tags), and the
  experiments find transfer players by name: a player with two in-game names would be lost;
- writes the transfer list ([transfers.json](transfers.json), [transfer_counts.csv](transfer_counts.csv))
  and the counts below ([dataset_counts.csv](dataset_counts.csv)).

| | 14 maps (V1) | full dataset |
|---|---|---|
| maps | 14 | 250 |
| matches | 5 | 115 (of 130 streamed) |
| events | 5 | 35 |
| players | 40 | 629 |
| transfer players | 4 | 46 (58 in the metadata of the 283 maps chosen) |

The 14-map column comes from [tick_features/SUMMARY.md](../tick_features/SUMMARY.md) and
`../tick_features/v1/results.csv`.

## Reproduce

From the repo root. The metadata and file list come from the Hub at the pinned revision.

```bash
# 1. the dataset's metadata Parquet files (no demo) into data/full_dataset/meta/, from
#    https://huggingface.co/datasets/blanchon/opencs2_dataset_demo/tree/912a363098feec3f220e41d68634d2f71676c28b/data
uv run experiments/full_dataset/select.py        # data/full_dataset/selection.csv
uv run experiments/full_dataset/fetch.py         # streams the demos (131 GB in all, dataset_counts.csv); rerun to retry
uv run experiments/full_dataset/manifest.py      # names, set-asides, manifest, transfers
# 2. the comparisons, each on data/full_dataset/ (outputs in this folder)
uv run experiments/tick_features/run.py --ticks data/full_dataset/ticks \
  --fingerprints data/full_dataset/fingerprints --cache data/full_dataset/tick_features \
  --out experiments/full_dataset/tick_features --transfers experiments/full_dataset/transfers.json
uv run experiments/per_map_norm/run.py --full-dataset
uv run experiments/behaviour_only/run.py --full-dataset
uv run experiments/tick_features/robustness.py --full-dataset
uv run experiments/tick_features/scalar.py --full-dataset
uv run experiments/learned_weights/run.py --full-dataset
uv run experiments/learned_weights/run.py --full-dataset --prior-correction
uv run experiments/typicality/run.py --full-dataset   # needs more than 15.7 GiB, see below
uv run experiments/full_dataset/compare.py       # narrowing.csv
# 3. the benchmark, from branch feat/benchmark-distance-features
uv run ml/counts.py --ticks data/full_dataset/ticks --out data/full_dataset/counts
uv run ml/benchmark.py habits,buy --fingerprints data/full_dataset/fingerprints
uv run ml/benchmark.py habits,buy,jump,movement,inspect --fingerprints data/full_dataset/fingerprints \
  --counts data/full_dataset/counts
```

Run the experiments one or two at a time: on 15.7 GiB, four at once ran out of memory.

## Protocol

Every rerun is the committed script unchanged, pointed at the new data: same pair rules, folds (5),
seed (0) and bootstrap (1,000 draws over players), as in [V1_RERUN.md](../V1_RERUN.md). Each experiment's
`--full-dataset` flag reads `data/full_dataset/` and writes into this folder, under the experiment's
name. The tests keep their definitions: "all" is every pair of maps, "cross-match" pairs maps of
different matches, "transfer" pairs a transfer player's maps before and after his move (sides in
[transfers.json](transfers.json)). The machine: 4 vCPU Intel Xeon at 2.30 GHz, 15.7 GiB RAM, Linux.

## Results: tick features

From [tick_features/results.csv](tick_features/results.csv) against the 14-map V1 rows in
[../tick_features/v1/results.csv](../tick_features/v1/results.csv). AUC with its 95% interval over
players; "width" is the interval's width. Every row and its width ratio is in
[narrowing.csv](narrowing.csv), built by [compare.py](compare.py).

| Test | Set | 14 maps | width | 250 maps | width |
|---|---|---|---|---|---|
| all (5,417 genuine pairs, 620 players) | habits,buy | 0.9267 (0.8899 to 0.9610) | 0.0711 | 0.9209 (0.9105 to 0.9307) | 0.0202 |
| all | habits,buy + jump + movement + inspect | 0.9862 (0.9738 to 0.9958) | 0.0220 | 0.9868 (0.9825 to 0.9908) | 0.0083 |
| all | tick without routes | 0.9404 (0.9146 to 0.9655) | 0.0509 | 0.9566 (0.9493 to 0.9641) | 0.0148 |
| cross-match (3,750 pairs, 344 players) | habits,buy | 0.8909 (0.8165 to 0.9540) | 0.1375 | 0.9141 (0.9017 to 0.9268) | 0.0251 |
| cross-match | habits,buy + jump + movement + inspect | 0.9594 (0.9125 to 0.9930) | 0.0805 | 0.9845 (0.9788 to 0.9897) | 0.0109 |
| transfer (671 pairs, 46 players) | habits,buy | 0.9325 (0.8727 to 0.9911) | 0.1184 | 0.8818 (0.8454 to 0.9144) | 0.0690 |
| transfer | habits,buy + jump + movement + inspect | 0.9873 (0.9683 to 1.0000) | 0.0317 | 0.9671 (0.9487 to 0.9824) | 0.0337 |

- **Most intervals narrow by a factor of 1.3 to 15** (width ratios 0.066 to 0.765). Over the rows of the three tick-feature tests, the median
  width ratio (new over old) is 0.277 on all pairs, 0.121 cross-match and 0.462 transfer. The 14-map
  test had 202 genuine pairs on all, 62 cross-match and 26 transfer.
- **One row does not narrow.** Transfer, best set: 0.0317 before, 0.0337 now (ratio 1.063). The old
  interval was cut at 1.0, so its width understated the uncertainty.
- **Transfer is harder than the 14 maps showed.** habits,buy on transfer goes from 0.9325 to 0.8818,
  and the best set from 0.9873 to 0.9671. The new transfer intervals lie below the old point values.
- **Every group's sign against habits,buy, added to it** (the `d_auc` columns, paired on the same pairs),
  on all three tests: jump +0.060 to +0.083, movement +0.026 to +0.030, all with intervals above zero;
  inspect +0.029 on all pairs and +0.027 cross-match (above zero), +0.013 (-0.019 to +0.045) on transfer;
  pitch -0.040 on all pairs and -0.023 cross-match (below zero), -0.006 (-0.027 to +0.014) on transfer.

### Opening routes

Routes can only be compared on two maps of the same map name. On 14 maps there were 9 such genuine
pairs (3 on transfer); here there are 617 on all pairs (253 players) and 101 on transfer (41 players),
which is enough for intervals of width 0.046 and 0.147.

| Test | routes [same-map pairs], 14 maps | 250 maps |
|---|---|---|
| all | 0.6849 (0.4906 to 0.8458), 9 pairs | 0.8004 (0.7775 to 0.8236), 617 pairs |
| cross-match | 0.6701 (0.4234 to 0.8693), 9 pairs | 0.8006 (0.7775 to 0.8240), 617 pairs |
| transfer | 0.7891 (0.6562 to 0.9876), 3 pairs | 0.6938 (0.6179 to 0.7649), 101 pairs |

The rows "tick (all groups)" and "tick without routes" differ by +0.003 on all pairs (0.9595 against
0.9566) and -0.0002 on transfer (0.9462 against 0.9464), from
[per_map_norm/results.csv](per_map_norm/results.csv), which carries both. No paired difference between
those two rows is computed.

### Robustness

From [tick_features/results_match_ci.csv](tick_features/results_match_ci.csv) and
[tick_features/results_seeds.csv](tick_features/results_seeds.csv) (`robustness.py --full-dataset`). With
matches redrawn instead of players, the best set's interval on transfer is 0.9376 to 0.9861 (players:
0.9487 to 0.9824), and habits,buy's is 0.8271 to 0.9243 (players: 0.8454 to 0.9144). With the fold seed
redrawn (seeds 0 to 5), the AUC of either set moves by at most 0.0016 (habits,buy on transfer).

### Scalar summaries

From [tick_features/results_scalar.csv](tick_features/results_scalar.csv): replacing jump and inspect by
their scalar summaries loses AUC on every test, with intervals below zero. For the best set: -0.0236
(-0.0302 to -0.0173) on all pairs, -0.0250 cross-match, -0.0184 (-0.0298 to -0.0072) on transfer.

## Results: per-map normalisation

From [per_map_norm/results.csv](per_map_norm/results.csv). "vs current" pairs the per-map row with the
same set without normalisation; "vs pooled" with the same normalisation against one reference pooled over
all maps.

| Test | Set | vs current | vs pooled |
|---|---|---|---|
| all | movement [per map] | -0.1457 (-0.1643 to -0.1291) | +0.0265 (+0.0193 to +0.0339) |
| all | habits,buy + jump + movement + inspect [per map] | -0.0117 (-0.0144 to -0.0091) | +0.0019 (+0.0010 to +0.0028) |
| cross-match | movement [per map] | -0.1348 (-0.1580 to -0.1140) | +0.0303 (+0.0218 to +0.0392) |
| cross-match | habits,buy + jump + movement + inspect [per map] | -0.0116 (-0.0148 to -0.0086) | +0.0028 (+0.0017 to +0.0038) |
| transfer | movement [per map] | -0.1391 (-0.1880 to -0.0895) | +0.0316 (+0.0164 to +0.0492) |
| transfer | habits,buy + jump + movement + inspect [per map] | -0.0254 (-0.0361 to -0.0152) | +0.0026 (-0.0003 to +0.0053) |

- The per-map reference still beats the pooled one for movement, on all three tests, as on 14 maps.
- Against no normalisation, every per-map row with movement is below, with intervals below zero, on all
  three tests. On 14 maps the best set's "vs current" intervals held zero
  ([../per_map_norm/SUMMARY.md](../per_map_norm/SUMMARY.md)); here they exclude it.
- Pitch [per map] is above pitch on all pairs, +0.0376 (+0.0238 to +0.0512), and holds zero on
  cross-match and transfer.

## Results: behaviour only

From [behaviour_only/results.csv](behaviour_only/results.csv): the sets without the config-driven groups
(no buy, no jump), against the best set ("vs best").

| Test | habits + movement + inspect | vs habits,buy | vs best set |
|---|---|---|---|
| all | 0.9448 (0.9345 to 0.9545) | +0.0239 (+0.0135 to +0.0337) | -0.0421 (-0.0490 to -0.0356) |
| cross-match | 0.9363 (0.9227 to 0.9484) | +0.0222 (+0.0098 to +0.0340) | -0.0482 (-0.0570 to -0.0403) |
| transfer | 0.8983 (0.8648 to 0.9295) | +0.0165 (-0.0132 to +0.0455) | -0.0688 (-0.0904 to -0.0493) |

The behaviour-only set is above habits,buy on all pairs and cross-match, with intervals above zero; on
14 maps those intervals held zero ([../behaviour_only/SUMMARY.md](../behaviour_only/SUMMARY.md)). It
stays below the best set on all three tests. Adding pitch and routes to it lowers it on all pairs
(0.9298) and cross-match (0.9274).

## Results: learned weights

From [learned_weights/results.csv](learned_weights/results.csv): the logistic weights against equal
weights on the same groups differ by -0.0013 (-0.0023 to -0.0002) on all pairs, -0.0007 (-0.0021 to
+0.0010) cross-match and +0.0008 (-0.0026 to +0.0049) on transfer.
With the prior correction ([learned_weights/results_prior.csv](learned_weights/results_prior.csv),
`--prior-correction`), the best-set logistic row differs from equal weights by +0.0005 (-0.0007 to
+0.0017) on all pairs, +0.0012 (-0.0004 to +0.0031) cross-match and +0.0041 (+0.0002 to +0.0087) on
transfer.

## Results: benchmark

`ml/benchmark.py` (branch `feat/benchmark-distance-features`, commit `f764f7c`) on the new fingerprints
and count vectors. The files are in [benchmark/](benchmark/). The earlier benchmark ran on the team's old
fingerprint set, which is not the 14 maps above: 92 players and 1,311 leave-one-match-out queries, in
[../benchmark/results/2026-11-20_habits+buy.csv](../benchmark/results/2026-11-20_habits+buy.csv). Here:
344 players and 1,867 queries. AUC, Bühlmann-Straub profile ("any" for the rows without a profile).

| Evaluation | habits,buy, old set | habits,buy, 250 maps | habits,buy,jump,movement,inspect, 250 maps |
|---|---|---|---|
| Leave-one-match-out, strict | 0.9813 (0.9770 to 0.9852) | 0.9489 (0.9405 to 0.9563) | 0.9906 (0.9876 to 0.9931) |
| Chronological | 0.9672 (0.9596 to 0.9739) | 0.9405 (0.9308 to 0.9501) | 0.9870 (0.9828 to 0.9910) |
| Cross-team, strict | 0.9260 (0.9060 to 0.9561), 9 players | 0.9210 (0.8893 to 0.9478), 46 players | 0.9787 (0.9623 to 0.9905), 46 players |
| Zhang Test A | 0.9166 (0.9016 to 0.9332) | 0.9258 (0.9173 to 0.9346) | 0.9859 (0.9821 to 0.9897) |
| Zhang Test B, K = 5, our profile | 0.9723 (0.9609 to 0.9816) | 0.9633 (0.9460 to 0.9767) | 0.9957 (0.9922 to 0.9988) |

- On the same 250 maps, the count groups raise every AUC row, and every AUC interval of the mixed set
  lies above the habits,buy one.
- habits,buy is lower on the 250 maps than on the old set for the profile rows (leave-one-match-out
  0.9489 against 0.9813). The new set has 3.7 times as many players, so each query has more candidates.
- The intervals are not narrower than the old set's for habits,buy: the old set already had 1,311
  queries. Cross-team, the one row with few players before (9), now has 46.

## What this does not cover

- `mouse_sensitivity`, `hardware_fingerprint` and `tick_features/crosshair.py` were not rerun: they read
  raw demos at a fixed path, and every demo was deleted after extraction. Rerunning them needs a second
  pass over the demos.
- `typicality --full-dataset` wrote [typicality/auc.csv](typicality/auc.csv),
  [typicality/typicality.csv](typicality/typicality.csv) and
  [typicality/references.csv](typicality/references.csv). Its learning-curve step (`profiles.csv`,
  `profile_shares.csv`) was stopped by the kernel for lack of memory at 13.5 GB resident, on 15.7 GiB.
  It needs a larger machine, or fewer maps for that step.
- The teammate-impostor test of the benchmark is still pending, as before.
- One patch (14141) and four weeks of play: nothing here measures drift across patches.
- The demos are HLTV's, so every player is a pro. Nothing here says how the method does on other players.
