# Demo parsing: where the cost goes, a parser of our own, and untrusted demos

Three questions:

1. Where do the time and memory go when we parse a demo with demoparser2 today?
2. Could we parse faster, or with less memory, with our own parser or a different use of existing parsers?
3. How safe is parsing a demo from someone we do not trust, and what would make it safer?

This is research, not a product change. Nothing under `vigilansee-*`, `src/`, `portal/` or `ml/` changed.

## Reproduce

From the repo root, with the five demos of `common.SET5` in `data/demos/` (get them as
[ml/ticks/README.md](../../ml/ticks/README.md) says). Rust parts need cargo; the fuzzer needs a
nightly toolchain and `cargo install cargo-fuzz --locked` (0.13.2).

```bash
bash experiments/demo_parsing/dp2_direct/build.sh && (cd experiments/demo_parsing/rust && cargo build --release)
uv run experiments/demo_parsing/p1_baseline.py            # Part 1 timings, about 2 hours
uv run experiments/demo_parsing/p1_profile.py             # Part 1 phase timers, perf and py-spy profiles
uv run experiments/demo_parsing/p2_survey.py              # Part 2 survey (clones into data/)
uv run experiments/demo_parsing/p2_compare_events.py      # Part 2 checks against demoparser2
uv run experiments/demo_parsing/p2_compare_entities.py
uv run experiments/demo_parsing/p2_bench.py               # Part 2 stage timings, alone and 5 at once
uv run experiments/demo_parsing/p2_other_parsers.py       # Part 2 awpy timing
uv run experiments/demo_parsing/p3_seeds.py               # Part 3 fuzz seeds into data/
uv run experiments/demo_parsing/p3_crafted.py             # Part 3 crafted files, both parsers
uv run experiments/demo_parsing/p3_defences.py            # Part 3 cost of the defences, memory limits
uv run experiments/demo_parsing/p3_fuzz_vsdem.py 110 frames entities sendtables   # minutes per target
uv run experiments/demo_parsing/p3_fuzz_dp2.py 100 2      # minutes, workers
uv run --with pytest==9.0.2 --with python-snappy==0.7.3 pytest -q experiments/demo_parsing/tests
```

## Setup and machine

Every timing ran on one machine: Intel Xeon @ 2.30GHz, 4 logical CPUs, 15.7 GiB RAM, no swap,
Linux 6.18.44, Python 3.13.18 ([machine_p1.json](results/machine_p1.json),
[machine_p2.json](results/machine_p2.json), [machine_p3.json](results/machine_p3.json)). The
session ran in a memory cgroup of about 13.9 GB that `/proc/meminfo` does not show: the kernel
log reported "Memory cgroup out of memory" when a parse went over it. The memory ceiling of every
run below is that cgroup, not the 15.7 GiB.

Five real HLTV demos, none from the held-out PGL Major Singapore 2026 set (`common.py` refuses
those paths):

| Demo | Event | Map | MB |
|---|---|---|---|
| fokus-vs-aurora-m3-dust2 | BLAST Bounty 2026 Season 2 | dust2 | 280 |
| heroic-vs-gentle-mates-m2-mirage | PGL Astana 2026 | mirage | 385 |
| 3dmax-vs-heroic-m2-inferno | IEM Beijing 2026 closed qualifier | inferno | 400 |
| mouz-vs-aurora-m2-mirage | IEM Rio 2026 | mirage | 489 |
| fut-vs-spirit-m3-ancient | Esports World Cup 2026 | ancient | 534 |

demoparser2 is pinned at 0.42.2, as in `ml/ticks/extract_ticks.py`. "python" means the Python
wheel. "dp2_direct" means the same demoparser 0.42.2 Rust code called from a small Rust binary
without Python ([dp2_direct/](dp2_direct/)), to split the Python cost from the parser's.
Requests are in [requests.json](requests.json): `today_ticks` (the 31 props `extract_ticks.py`
asks for), `today_events` (its 14 events), `today_full` (the whole of `extract_ticks.py` with its
transform and Parquet write; for dp2_direct, `today` is today's ticks and events parses only),
`minimal` (X, Y, Z), `wide` (164 props). Medians of 3 runs unless
said otherwise, each in a fresh process, page cache warm.

## Part 1: where the cost goes

### One parse

From [p1_requests.csv](results/p1_requests.csv), over the five demos (smallest to largest value):

| Request | python wall s | python peak RSS GB | dp2_direct wall s | dp2_direct peak RSS GB |
|---|---|---|---|---|
| header | 0.46 to 0.51 | 0.13 | 0.05 | 0.04 |
| today_events | 1.22 to 1.47 | 0.46 to 0.74 | 0.56 to 0.86 | 0.33 to 0.60 |
| minimal | 1.77 to 2.43 | 0.81 to 1.27 | 0.76 to 1.22 | 0.54 to 0.92 |
| today_ticks | 7.61 to 13.0 | 1.48 to 2.51 | 5.24 to 9.83 | 0.85 to 1.28 |
| today_full / today | 10.2 to 19.1 | 2.08 to 3.09 | 5.75 to 10.9 | 0.77 to 1.28 |
| wide | killed on 4 of 5; 35.2 on heroic | over 12 GB; 11.6 on heroic | 13.7 to 24.7 | 3.07 to 5.17 |

The python header row is mostly the import of demoparser2 and pandas.
The python `wide` parse was killed by the cgroup OOM killer, or by our 12 GiB guard in
`common.run_all`, on four demos. The same parse without Python fits in 5.2 GB: the extra memory
is the conversion of the parser's columns to a pandas DataFrame.

Reading the file is not the cost. [p1_io.csv](results/p1_io.csv): a warm read runs at 6 to 8 GB/s
(0.05 s for a demo), a cold read at 700 to 850 MB/s (under 1 s). The very first read of a file on
this virtual disk ran at about 50 MB/s (7 s), once per file.

### Inside a parse

demoparser2's own phase timers (`CS2_PROF=1`, heroic, [p1_phases.csv](results/p1_phases.csv)):
the first pass (header, send tables, string tables) takes 0.04 s; the second pass takes 5.48 s
for today's ticks, of which 2.14 s decode entity packets and 1.39 s collect rows.

perf on dp2_direct today_ticks, heroic ([p1_profile_native.csv](results/p1_profile_native.csv)),
share of CPU samples by kind of code:

| Kind | Share % |
|---|---|
| other (send-table lookups, Variant clone and drop, phf lookups...) | 21.0 |
| allocation and copying | 15.9 |
| row collection | 14.6 |
| protobuf decoding (prost, mostly user commands) | 12.9 |
| hash maps (one `HashMap<u32, Variant>` insert per decoded field) | 10.7 |
| field paths (Huffman ops) | 7.7 |
| value decoders | 6.1 |
| kernel | 3.5 |
| snappy decompression | 3.2 |
| bit reading | 2.4 |

Snappy, bit reading and the field-path walk, the parts any parser must do, are about 13 %
together. Most of the rest is how demoparser stores state (a hash map per entity, a `Variant` per
value) and builds rows.

py-spy on the whole of today's Python extraction, heroic
([p1_profile_python.csv](results/p1_profile_python.csv)): `parse_ticks` 61.5 %, the
`extract_ticks.py` transform 26.2 %, `parse_events` 4.6 %, import 3.0 %, Arrow conversion 1.9 %.
By leaf code: demoparser2 native 53.7 %, pandas and numpy 13.0 %, Arrow 12.7 %, allocation 12.2 %.
About 40 % of today's wall time is Python and DataFrame work after the parse.

### The cost of each property

[p1_props.csv](results/p1_props.csv) (3dmax, the first N props of the wide list) and
[p1_props_mt.csv](results/p1_props_mt.csv):

| Props | dp2_direct wall s | dp2_direct RSS GB | python wall s | python RSS GB | multi-threaded |
|---|---|---|---|---|---|
| 1 | 1.11 | 0.67 | 1.72 | 0.95 | yes |
| 8 | 1.24 | 0.84 | 1.95 | 1.35 | yes |
| 16 | 2.00 | 0.87 | 3.27 | 1.63 | yes |
| 32 | 7.64 | 1.05 | 9.48 | 2.19 | no |
| 64 | 13.3 | 2.55 | 30.7 | 12.1 | no |
| 164 | 20.1 | 4.15 | killed | over 12 | no |

The jump between 16 and 32 props is not the props: it is demoparser switching to a
single-threaded second pass. It does so when any requested prop is in its list of 17
`NON_MULTITHREADABLE_PROPS` (`maps.rs`). Today's request is single-threaded only because of
`ducked`.

### Cheaper uses of demoparser2

From [p1_ideas.csv](results/p1_ideas.csv) (fokus and fut-vs-spirit, 2 runs each):

| Use | fokus parse s | fut parse s | Note |
|---|---|---|---|
| today_ticks (python) | 6.33 | 11.1 | today |
| every 8th tick (python) | 4.38 | 7.91 | the parse still decodes every packet |
| every 64th tick (python) | 3.75 | 7.02 | |
| 4 chunks by tick range (python) | 20.9 | 36.2 | each chunk parses from the start |
| today without `ducked` (python) | 2.81 | 4.35 | multi-threaded, wrong values (below) |
| today_ticks (dp2_direct) | 5.21 | 9.37 | |
| `ducked` alone (dp2_direct) | 1.83 | 3.14 | |
| today, multi-threaded forced (dp2_direct) | 2.20 | 2.99 | wrong values (below) |
| ticks and events in one pass (dp2_direct) | 3.71 | 7.52 | 0 rows: props attach to events only |

Asking for every 64th tick saves only about 40 %, because the entity state must be decoded on every
packet anyway. Splitting by tick range is 3 times slower. The real gain is the multi-threaded mode
(2.4 to 3.1 times faster), and it is not usable today:

**Third-party bug, for Thierry.** demoparser2 0.42.2's multi-threaded second pass gives different
values from its single-threaded pass on the same demo ([p1_modes.csv](results/p1_modes.csv)).
The nine button columns and both `usercmd_buttonstate` columns differ on 12.0 to 12.6 % of rows in
3 of 5 demos; `velocity_X/Y/Z` differ on 0.05 % of rows in all 5. The first differing ticks are
3841, 3842, 7681, 7682...: every 3840 ticks, where the multi-threaded mode starts a new chunk at a
full packet without the previous state. Repro: `dp2_direct DEMO compare_modes` on any of the five
demos. Not reported upstream: that is Thierry's call.

**Dropping `ducked` changes rows, not only columns** (Keyne's check, reproduced here on the 14
development demos: [p1_ducked.py](p1_ducked.py), [p1_ducked.csv](results/p1_ducked.csv)). Without it,
the request runs multi-threaded and some rows come back empty. On the 13,304,441 rows of living players
during live play, 13,388 FIRE values, 13,388 command masks (`usercmd_buttonstate_1`) and 7,012
`velocity_X` values are missing where the full request has them. We keep the full request.

### Five at once

[p1_scaling.csv](results/p1_scaling.csv), five different demos started together, 2 runs:

| Tool | Slowest parse s | Sum of peak RSS GB | Lowest MemAvailable GB |
|---|---|---|---|
| python today_full | 23.3 | 12.1 | 8.3 |
| dp2_direct today | 15.5 | 5.0 | 13.2 |

Five at once, each under one minute: yes, with both. The limit is memory, not CPU. Today's Python
extraction uses 12.1 GB for five, close to the 13.9 GB cgroup; a sixth would not fit, and one
`wide`-like request kills the batch. Without Python the same work needs 5.0 GB. On 4 CPUs the
slowest parse grows from about 19 s alone to 23 s.

## Part 2: other parsers and our own

### Survey

[p2_survey.csv](results/p2_survey.csv), commits of 2026-10 to 2026-12. Licenses read in each
repository. The repo is AGPL-3.0 ([LICENSE.md](../../LICENSE.md)); all of these licenses allow
reuse in it with attribution.

| Parser | Language | License | CS2 | Decodes |
|---|---|---|---|---|
| demoparser | Rust, Python and JS bindings | MIT | yes | header, events, entities, string tables, user commands |
| demoinfocs-golang | Go | MIT | yes | events, entities, string tables, user commands |
| demofile-net | C# | MIT | yes | events, entities, string tables, user commands |
| source2-demo | Rust | Apache-2.0 or MIT | yes | events, entities, string tables |
| pbdems2 / awpy | Rust core, Python API | MIT | yes | entities, string tables; awpy adds events and ticks |
| clarity | Java | BSD-3-Clause | yes | events, entities, string tables |
| haste | Rust | BSD-3-Clause | no (Dota 2, Deadlock) | entities, string tables |
| manta | Go | MIT | no (Dota 2) | events, entities, string tables |

awpy 3.7.0 against demoparser2, the same 5 props on every tick
([p2_other_parsers.csv](results/p2_other_parsers.csv)): awpy parses in 0.52 to 1.82 s at 0.49 to
0.91 GB, demoparser2 in 1.11 to 1.69 s at 0.90 to 1.39 GB. awpy returns other row counts (1,565,121
against 1,609,650 on fokus, 3,221,478 against 2,478,060 on fut-vs-spirit): its row rule differs,
and its values were not compared.

### The prototype

`vsdem` ([rust/](rust/)), a Rust crate of its own (empty `[workspace]` table, so the root workspace
and CI do not build it), 2,674 lines without blank lines and comments, against about 12,300 for
demoparser's parser crate. It reads:

1. the header, frames and Snappy decompression;
2. game events (the list and each event);
3. send tables, string tables, instance baselines, and every entity update, with player rows for
   X, Y, Z, pitch, yaw, health and team on every tick.

The field-path Huffman ops and the value decoders follow manta and demoparser (both MIT, credited
in [rust/NOTICE.md](rust/NOTICE.md)). It has limits on every size it reads (entities, field paths,
string table entries, nesting, decompressed sizes) and no `unsafe`.

**Checked against demoparser2 0.42.2, on all five demos:**

- Entity rows ([p2_entities_rows.csv](results/p2_entities_rows.csv),
  [p2_entities_values.csv](results/p2_entities_values.csv)): the same row count on every demo
  (1,455,550 to 2,478,060). Values of X, Y, Z, pitch, yaw, health and team on every 100th tick,
  joined on tick and player: 661,542 of 661,542 values equal (tolerance 1e-4), every row present on
  both sides.
- Game events ([p2_events_counts.csv](results/p2_events_counts.csv),
  [p2_events_values.csv](results/p2_events_values.csv)): counts per event name agree on 197 of 240
  (demo, event) pairs. Values: events of one name matched in order within each tick, every key
  both sides have: 447,816 of 447,816 equal (519 (demo, event, key) rows; `hitgroup` mapped through
  demoparser's table of names). The 43 count differences are all events demoparser builds itself
  rather than reads from a game event message: `round_start`, `round_end`,
  `round_officially_ended`, `item_purchase`, `fire_bullets`, `player_first_connect` (from entity
  state), `chat_message`, `server_message` (user messages) and `server_cvar` (convars), all in
  `second_pass/game_events.rs`. `round_officially_ended` on 3dmax shows 17 against 34: the demo has
  17 real ones and demoparser adds 17 more. Two of today's 14 events, `round_start` and
  `round_end`, are such built events: our own parser would have to rebuild them.

Not compared: user commands (buttons, mouse input), and every prop outside the 7 above.

**Speed and memory** ([p2_bench.csv](results/p2_bench.csv), median of 3):

| Stage | vsdem wall s, alone | vsdem RSS GB | 5 at once, slowest s |
|---|---|---|---|
| frames (read, decompress) | 0.25 to 0.51 | 0.27 to 0.51 | 0.29 to 0.63 |
| messages (frames, plus every message split) | 0.96 to 1.87 | 0.27 to 0.51 | 1.13 to 2.73 |
| events | 0.96 to 1.87 | 0.27 to 0.51 | 1.26 to 2.28 |
| entities (7 props, every tick) | 2.27 to 4.19 | 0.33 to 0.61 | 3.32 to 5.04 |
| dp2_direct, same 7 props | 0.91 to 1.52 | 0.62 to 1.05 | 4.27 to 4.86 |
| dp2_direct, today's events | 0.66 to 1.06 | 0.33 to 0.60 | 2.69 to 3.39 |

vsdem is single-threaded; demoparser's second pass uses all cores for these 7 props. Over the
five demos vsdem's entity stage takes 15.1 CPU seconds against 18.7 for demoparser, and the whole
batch of five at once ends in 5.2 s against 4.9 s. Peak RSS is 37 to 46 % lower. vsdem's RSS is
about the file size, because it reads the whole file into memory; demoparser maps it.

### Conclusion on our own parser

- **Gain.** For the props where demoparser stays multi-threaded, none in wall time and about
  20 % in CPU; about 40 % less memory. For today's request, which demoparser parses on one thread,
  the gain would be larger, but we did not build the 24 other props (buttons, user commands,
  weapons, game rules) to measure it. The cheaper win is outside the parser: today's Python and
  DataFrame work is about 40 % of the wall time and most of the memory (Part 1).
- **What is left.** User commands (a protobuf per player per tick, 12.9 % of demoparser's CPU),
  the 24 other props of today's request, the events demoparser builds (round_start, round_end and
  others), output to Arrow, then multi-threading. Roughly as much code again as the prototype.
- **Main risk.** Correctness drift with each CS2 update: Valve changes send tables and protobufs
  without notice, and demoparser has a maintainer who follows that. A parser of our own would be
  ours to follow. The prototype matches demoparser today on what it decodes; that says nothing about
  next month.
- **Where it does pay now.** As an intake check. Its `precheck` reads every frame's stored and
  claimed decompressed size without decompressing, in 0.15 to 0.30 s
  ([p3_defences_cost.csv](results/p3_defences_cost.csv)), and vsdem refuses every crafted file of
  Part 3 in under 0.1 s.

Our recommendation: keep demoparser2 for the parse, do not build our own full parser now, and use
vsdem's precheck (or the same few hundred lines) at intake.

## Part 3: untrusted demos

### Threat model

A demo comes from a studio or a player we do not trust. It reaches a parser written in Rust
(demoparser, through Python today) that runs on the same machine as the scheduler, the database
and the other jobs. What a hostile demo can try:

| Goal | How | Who suffers |
|---|---|---|
| Use all memory | a large claimed size (Snappy, string tables, entity counts), or a request that makes a huge DataFrame | every job on the host (cgroup or host OOM) |
| Use CPU forever | an input that loops or is quadratic | one worker, then all workers |
| Crash the worker | a panic, an abort, a stack overflow | the batch (`ProcessPoolExecutor` breaks when a worker dies) |
| Corrupt memory, run code | `unsafe` code, a native library | the host |
| Read or send data | only after a code-execution bug: the parser itself opens no network and reads one file | the host and our data |
| Plant false data | a valid demo with edited values | the scores (out of scope here: a parser cannot detect it) |

demoparser has 3 `unsafe` blocks in the parser crate: the file mmap, a Huffman table lookup
guarded by a 17-bit mask, and a field-path write checked just before. None reads an index taken
from the file without a check. The build of the demoparser crate git-clones the latest
GameTracking-CS2 at build time, unpinned; `dp2_direct/build.sh` pins it at commit 82e2b9d6.

### Crafted files

[p3_crafted.csv](results/p3_crafted.csv), each case run on demoparser2 (python, header, events and
ticks in a child) and on vsdem, with no limits (120 s timeout) and with limits (RLIMIT_AS 6 GiB,
RLIMIT_CPU 60 s, 60 s timeout). Built by [p3_crafted.py](p3_crafted.py) from the 16-packet cut of
fokus:

| Case | Bytes | demoparser2 | vsdem |
|---|---|---|---|
| frame_snappy_4gb: a frame claims 4 GB decompressed | 182,840 | allocates 3.8 GB, then a clean DecompressionFailure | refused in 0.05 s |
| stringtable_snappy_4gb: a string table claims 4 GB | 182,866 | clean MalformedMessage | refused |
| nested_type_20000: a field type nested 20,000 deep | 480,583 | runs 85 to 96 s, then SIGSEGV (stack overflow); killed by the CPU limit at 60 s | refused |
| qfloat_wide_range: a quantized float over a range of 2^40 | 240,597 | never ends (timeout 120 s; killed at 60 s) | refused |
| many_empty_frames: 50 MB of empty frames | 50,182,813 | ok, 0.9 s | ok, 0.2 s |
| truncated: a cut at 60 % of its bytes | 944,344 | ok, partial result, no error | refused (file info offset past the end) |
| min_qfloat_wide_range: the same field, smallest file | 94 | never ends | refused |
| min_nested_type_20000: the same, smallest file | 240,086 | SIGSEGV after 72 s; timeout with limits | refused |

**Third-party bugs, for Thierry** (demoparser 0.42.2, the parser crate; not reported upstream):

1. *Infinite loop, 94-byte file.* `QuantalizedFloat::new` (`second_pass/decoder.rs`, lines 381 to
   387) grows `bit_count` until `1 << bit_count` is over the range. With a range that needs 32 bits
   or more, the shift wraps in a release build and the loop never ends. perf shows 99.95 % of the
   time on those lines. Effect: one worker at 100 % CPU forever. Not a memory-safety bug.
   Regenerate: `uv run experiments/demo_parsing/p3_crafted.py --build`, file
   `data/demo_parsing/fuzz/crafted/min_qfloat_wide_range.dem` (header, one SendTables frame with
   one field `float32` of low 0, high 2^40, bit count 8, an empty ClassInfo frame, Stop, FileInfo).
2. *Stack overflow, 240 KB file.* A field type nested 20,000 deep (`A<A<A<...>>>`) takes 72 to
   96 s in the type regex (`find_field_type`, `first_pass/sendtables.rs`: 72 % of samples in the
   regex PikeVM), then the recursion overflows the stack. Rust's guard page turns that into
   SIGSEGV: the process dies, no Python exception, no memory corruption. Same file, same command,
   `min_nested_type_20000.dem`.
3. *Memory amplification.* A frame whose Snappy header claims 4 GB makes the parser allocate it
   before it finds the data is short: 3.8 GB of RSS from a 183 KB file, then a clean error. Five at
   once would pass the 13.9 GB cgroup.
4. *Panic on a file under 16 bytes.* `first_pass/parser.rs:82` slices `demo_bytes[..16]` before
   checking the length: "range end index 16 out of range for slice of length 8". In Python this is
   a `pyo3_runtime.PanicException`, whose base class is `BaseException`, not `Exception`: an
   `except Exception` around the parse does not catch it. Repro: any file of 0 to 15 bytes, for
   example `printf 'PBDEMS2\0' > short.dem`. Low severity: the process survives if the caller
   catches `BaseException`.

vsdem refuses all three on purpose: it bounds the nesting depth (8), refuses ranges that need 32
bits or more, and checks claimed sizes against limits before it allocates.

### Fuzzing

Seeds ([p3_seeds.csv](results/p3_seeds.csv), built by [p3_seeds.py](p3_seeds.py) into `data/`):
the two smallest demos cut after 0, 16, 128 and 1024 packets (116 KB to 2.7 MB), their send-table
payloads, and 7 generated files (empty, magic only, header only, wrong magic, a frame claiming
4 GiB, a Snappy block claiming 1 GiB...). Corpora and crash files stay in `data/` and
`rust/fuzz/`, never committed.

**vsdem, cargo-fuzz 0.13.2 (libFuzzer), nightly Rust**, three targets at once for 110 minutes
each, with `-rss_limit_mb=2048`, `-timeout=10` and `-max_len=4000000`
([p3_fuzz_vsdem.csv](results/p3_fuzz_vsdem.csv),
[p3_fuzz_vsdem_findings.csv](results/p3_fuzz_vsdem_findings.csv),
[machine_p3_fuzz.json](results/machine_p3_fuzz.json)):

| Target | Runs | Runs per s | Coverage (edges) | Corpus | Peak RSS MB | Findings |
|---|---|---|---|---|---|---|
| frames (header, frames, Snappy, messages, game events) | 741,914 | 112 | 1,084 | 766 | 892 | 0 |
| entities (send tables, string tables, baselines, entity updates) | 123,850 | 18 | 2,022 | 942 | 1,717 | 0 |
| sendtables (the send tables alone) | 5,113,631 | 774 | 870 | 1,122 | 622 | 0 |

No crash, panic, timeout or allocation over 2 GB in 5,979,395 runs. The entities target is slow
(18 runs per second) because its seeds are whole demo cuts up to 2.7 MB; its peak RSS is mostly
libFuzzer's corpus held in memory (1.3 GB on disk).

**demoparser2 0.42.2 through Python**, [p3_fuzz_dp2.py](p3_fuzz_dp2.py): 2 workers for 100
minutes, each input in a forked child with RLIMIT_AS 4 GiB, RLIMIT_CPU 20 s and a 20 s wall limit;
half the mutations on raw bytes, half inside decompressed frames
([p3_fuzz_dp2.csv](results/p3_fuzz_dp2.csv),
[p3_fuzz_dp2_summary.json](results/p3_fuzz_dp2_summary.json)). 271,728 runs, 45 per second:
38,820 parsed, 173,560 clean exceptions (22 distinct kinds: MalformedMessage, UnknownDemoCmd,
DecompressionFailure, OutOfBytesError...), and four kinds of failure, each replayed once more
without the fork server to confirm it:

| Failure | Runs | Smallest input | Effect | Memory safety |
|---|---|---|---|---|
| panic `first_pass/parser.rs:82` (file under 16 bytes) | 59,261 | 14 bytes | PanicException, which `except Exception` does not catch | safe (bounds check) |
| panic `first_pass/parser.rs:400` (class id from the file used as an index) | 21 | 198,876 bytes (`frame5:delete` on the heroic p0 cut) | PanicException | safe (bounds check) |
| SIGABRT | 25 | 116,086 bytes (`frame8:truncate+bitflip+varint_grow+bitflip` on the fokus p0 cut) | a length read from the file asks for 4,261,412,862 bytes; with no limit the allocation is lazy and a clean FailedByteRead follows; under RLIMIT_AS 4 GiB "memory allocation of 4261412862 bytes failed" aborts the whole process | safe (Rust aborts on a failed allocation) |
| over 20 s | 41 | 182,815 bytes (one bit flipped in frame 8 of the fokus p16 cut) | the parse ends normally after 28.1 s (events 16.6 s, ticks 11.3 s) where the seed takes 0.5 s; perf: the time is in `read_n_bytes` and `parse_packet` of the first pass | safe |

One sample of each kind was analysed by hand; the 41 slow inputs share a signature, not
necessarily one cause. The inputs are regenerated by running the fuzzer again (they depend on the
seeds and the random mutations, so not byte for byte); the analysed ones are kept only in
`data/demo_parsing/fuzz/findings/dp2/`. Neither the infinite loop nor the stack overflow of the
crafted files came out of random fuzzing: they need a valid send-table message with one field
changed, which random mutation of protobuf bytes rarely builds.

Severity, for our intake: the infinite loop (one 94-byte file holds a worker forever) and the memory
amplification (gigabytes from a small file) are the serious ones; both are stopped by limits in a
child process. The stack overflow, the abort and the panics kill or fail one parse. None is a
memory-safety bug: every failure is a Rust check, a guard page or a refused allocation.

### Defences

What each costs ([p3_defences_cost.csv](results/p3_defences_cost.csv), medians of 3 per demo) and
what it stops (crafted cases above and fuzz findings):

| Defence | Cost per demo | Stops |
|---|---|---|
| 1 GB size cap | under 0.1 ms | huge files; the five real demos are 280 to 534 MB |
| header check (magic, file info offset inside the file, FileInfo frame) | under 0.1 ms | wrong files, empty or short files (the demoparser panic on files under 16 bytes), truncated files |
| precheck: every frame size and claimed decompressed size, nothing decompressed (vsdem) | 0.15 to 0.30 s | frame_snappy_4gb and any frame that claims more than a limit (64 MiB per frame, 256 MiB in all here) |
| separate process per parse | none measured; today's `ProcessPoolExecutor` already forks | a crash (the stack overflow's SIGSEGV, the SIGABRT, the panics) ends one parse, not the batch, if the parent treats a dead child as a failed demo |
| wall and CPU limit (RLIMIT_CPU, timeout) | none | the infinite loop, the slow regex and the 28 s fuzz input: killed at the limit |
| memory limit | none | memory amplification and OOM of the host; with RLIMIT_AS the 4.26 GB request becomes an abort of that child, which the separate process contains |
| no network, file read-only (`unshare --net --map-root-user --mount`, read-only bind mount) | 0.0 to 0.1 s on 0.7 to 1.1 s | data leaving the host after a code-execution bug; inside it a TCP connect fails with "Network is unreachable" and writes to the demo are refused ([machine_p3.json](results/machine_p3.json)) |

Not stopped by any of these: the nested-type and wide-range send tables, other than by the time
limit. The send tables are inside the file; only a parser that bounds them (as vsdem does) refuses
them up front.

**Memory limit: which kind.** [p3_defences_aslimit.csv](results/p3_defences_aslimit.csv), the
largest demo (fut-vs-spirit, 534 MB): today's Python extraction aborts (SIGABRT) under RLIMIT_AS
of 2, 3 and 4 GiB even though its peak RSS is 1.8 GB, and passes at 6 GiB (peak RSS 3.1 GB).
RLIMIT_AS counts address space (the mapped file, thread stacks, allocator arenas), not memory in
use. dp2_direct passes at 2 GiB with 1.3 GB of RSS. RLIMIT_AS 6 GiB still lets frame_snappy_4gb
allocate its 3.8 GB. A cgroup limit on memory in use (for example `systemd-run --scope -p
MemoryMax=4G`) is the better tool; it was not available in this session to test.

### Intake steps, in order

1. Size cap at 1 GB, before anything is read.
2. Header check: magic `PBDEMS2\0`, file info offset inside the file, a FileInfo frame there.
3. Precheck of every frame's size and claimed decompressed size against limits (64 MiB per frame,
   256 MiB in all). 0.15 to 0.30 s on a real demo.
4. Parse in a child process that has no network, reads the demo through a read-only mount, and
   writes only its output: `unshare --net --map-root-user --mount` works without root and cost
   under 0.1 s here.
5. In that child: a wall-clock timeout and RLIMIT_CPU (60 s covered every real parse here with
   room: the slowest today_full was 23.3 s with five at once), and a memory limit on memory in use
   (cgroup), or RLIMIT_AS 6 GiB if only rlimits are available.
6. The parent treats any non-zero exit, signal or timeout as a failed demo, quarantines the file
   with its hash and the reason, and goes on.

Steps 1 to 3 refuse a bad file in well under a second, before the parser sees it. Steps 4 to 6
contain what gets past them. The two send-table bugs above are only contained, not refused, until
demoparser is fixed or a send-table check is added to step 3.

## What was not tested

- User commands, buttons and the 24 other props of today's request in vsdem: not built, so the
  prototype's speed on today's request is not known.
- awpy's values: only timed; its rows follow another rule.
- demoinfocs-golang, demofile-net, source2-demo and clarity: surveyed, not timed.
- A cgroup memory limit and seccomp: no cgroup delegation or seccomp tool in this session.
- Demos from other sources than HLTV (FACEIT, matchmaking, community servers): none available.
- Other machines: every timing is from the one 4-CPU machine above.
- Fuzzing ran for 110 minutes per vsdem target and 100 minutes for demoparser2, all at the same
  time on the one 4-CPU machine (5 busy processes). Longer runs may find more.
