# Extraction timings and memory

Measured with `extract_ticks.py` on the 14 HLTV maps of the first real run (see `README.md`). The raw
logs are not committed (`tmp/` is ignored); this file is their record.

## Machine

| | |
|---|---|
| CPU | AMD Ryzen 5 PRO 5650U, 6 cores / 12 threads (laptop) |
| RAM | 14 GiB |
| OS | CachyOS, Linux 7.3.7 |
| Python | 3.13.16, via uv 0.13.1 |
| demoparser2 | 0.42.2 (pandas 3.1.1, numpy 2.5.5, pyarrow 26.0.1), as pinned in `extract_ticks.py` |

## Time per map

All 14 maps in one run, 2 maps at a time (`--workers 2`, the default), 2026-12-04, on the code then
committed as `5390281` (rerun on that commit, the largest map gives the same row count). Total wall time **358 s**. Per map: **29 to 65 s**. Each time is one map's own extraction
while another map runs next to it.

| Match | Map | Tick rows | Events | Time |
|---|---|---|---|---|
| fokus-vs-aurora | m1 cache | 2,245,442 | 26,636 | 63 s |
| fokus-vs-aurora | m2 nuke | 1,911,567 | 20,688 | 56 s |
| fokus-vs-aurora | m3 dust2 | 1,513,901 | 19,736 | 42 s |
| fut-vs-spirit | m1 cache | 2,191,200 | 25,576 | 60 s |
| fut-vs-spirit | m2 anubis | 2,354,420 | 27,473 | 63 s |
| fut-vs-spirit | m3 ancient | 2,478,060 | 27,925 | 65 s |
| fut-vs-spirit | m4 nuke | 1,503,870 | 15,973 | 35 s |
| 3dmax-vs-heroic | m1 cache | 1,974,380 | 22,420 | 55 s |
| 3dmax-vs-heroic | m2 inferno | 1,748,530 | 22,541 | 51 s |
| 3dmax-vs-heroic | m3 dust2 | 1,687,530 | 20,046 | 46 s |
| mouz-vs-aurora | m1 dust2 | 1,507,690 | 20,845 | 38 s |
| mouz-vs-aurora | m2 mirage | 1,811,980 | 23,180 | 44 s |
| heroic-vs-gentle-mates | m1 inferno | 1,428,920 | 18,567 | 40 s |
| heroic-vs-gentle-mates | m2 mirage | 1,449,800 | 20,412 | 29 s |

Every map has 10 players.

## Peak memory

The largest demo (fut-vs-spirit m3 ancient: 534 MB `.dem`, 2.48 M tick rows) alone, `--workers 1`,
`--force`, on `5390281`, run twice: peak RSS of the largest process **2,957,164 KB and 2,972,580 KB,
about 2.8 GiB**. The same run took 48 s alone, against 65 s next to another map.

Plan for about 3 GiB per worker: two workers need about 6 GiB.

How it was measured: GNU `time` is not installed on this machine, so the value is
`getrusage(RUSAGE_CHILDREN).ru_maxrss`, the counter `/usr/bin/time -v` prints as "Maximum resident set
size":

```bash
python3 -c 'import resource, subprocess, sys; subprocess.run(sys.argv[1:]);
print(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss, "KB")' \
  uv run ml/ticks/extract_ticks.py <ancient.dem> --out <scratch dir> --force --workers 1
```
