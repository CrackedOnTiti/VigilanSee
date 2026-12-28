# ml/ticks: tick-level tables and behavioural features (issue #36)

Held buttons now prefer the player command on each tick. The previous signals remain in
`legacy_btn_*` for comparison. See [the schema](SCHEMA.md) for the fallback on missing commands.
The extractor skips a part when all three files exist and its staging directory is gone.
Rerun without `--force` to retry interrupted writes. If a forced refresh stopped before
writing began, the old files are still complete. Use `--force` again to refresh them.
Run one extractor per output folder. It can use multiple workers. Wait for the run to finish
before reading the tables.
A retry cannot detect mixed or damaged files from older runs. Use `--force` if in doubt.

Use a separate output folder for comparisons so the old tables remain available.
Rebuild all three tables together because the inspect and jump events use the held flags.
Files from the previous extractor remain readable with
`schema.read()`. The new fields come after the original columns. Old files lack these fields
and cannot pass the new write validation. Do not mix files from both versions in one experiment.
The storage figures in [SCHEMA.md](SCHEMA.md) predate the extra columns.

Groundwork for #37 (aim), #38 (motor habits) and #39 (movement matrix). Verified on 14 real HLTV maps
(5 matches, game patches 14141 to 14178, demoparser2 0.42.2): the checklist below records what the
demos actually contain.

| File | What | Verified? |
|---|---|---|
| `SCHEMA.md` | the three tables (`ticks`, `events`, `demo`), sources, size per demo | per-field status in the doc |
| `TIMINGS.md` | extraction time per map and peak memory, with the machine | measured on 14 real maps |
| `schema.py` | pyarrow schemas, validation, Parquet write / read | tested |
| `transform.py` | demoparser2-shaped DataFrames -> schema tables (pure) | tested on fakes shaped like the real output |
| `extract_ticks.py` | CLI + `parse_demo()`, the only code calling demoparser2 | run on 14 real maps |
| `features.py` | routes, movement matrix, habits, event responses, shrinkage (pure numpy) | tested on synthetic data |
| `tests/` | pytest suite | |

## Run

```bash
# Extract (needs a demo): writes data/ticks/<match_folder>/<map_game>/{ticks,events,demo}[-pN].parquet
uv run ml/ticks/extract_ticks.py data/demos/<match_folder>/<demo>.dem
uv run ml/ticks/extract_ticks.py data/demos --out data/ticks --workers 2 [--force]

# Tests (no demo, no demoparser2 needed)
uv run --with pytest --with numpy==2.5.5 --with pandas==3.1.1 --with pyarrow==26.0.1 pytest ml/ticks

# Lint (same config as the rest of ml/)
uvx ruff check --config ml/ruff.toml ml/ticks
```

The test command lists numpy / pandas / pyarrow because `pytest` does not read the inline script
metadata of the modules it imports.

The modules import each other by bare name (`import schema`), like the other `ml/` scripts. They do
not import `ml/common.py` because it imports demoparser2 at the top; `TICKRATE`, the team codes and
the `-pN` naming rule are repeated in `transform.py` instead.

`schema.read(path)` reads the full table. For a single feature, select the columns it needs
at read time. This keeps all rows and avoids loading the other columns.

```python
import schema
from features import player_states, round_bounds

bounds = round_bounds(schema.read(path, columns=["round", "tick", "phase"]))
movement = schema.read(path, columns=["steamid", "tick", "alive", "phase", "vx", "vy", "yaw"])
states = player_states(movement, steamid)
```

## Features (`features.py`)

All distributions are returned as **counts** so they add up across matches and can be shrunk toward
the player's global profile with `shrink_counts(c_cell, c_global, k) = (c + k p_global) / (n + k)`.

1. Opening routes: `opening_paths`, `resample_path`, `route_distance`, `route_templates`
   (average-linkage clustering with a distance threshold, medoid templates + usage counts),
   `nearest_template_distance`. Build templates per (player, map, side).
2. Movement matrix: `movement_states` (27 states: speed x turn x direction vs view),
   `player_states`, `transition_counts`, `transition_divergence`.
3. Habits: `pitch_histogram`, `inspect_rhythm`, `jump_bursts`, `switch_signature` (scroll vs number
   keys, see the caveat in its docstring).
4. Event responses: `event_responses` (counts, follow-up rate and latency histogram per
   trigger x action), `player_timeline` (reads triggers and actions from the tables).
5. `shrink_counts`.

Thresholds (`STILL_SPEED`, `WALK_SPEED`, `SLIGHT_TURN`, `SHARP_TURN`, bins, windows) are defaults to
tune on real data.

## Checked on real demos

The 15 assumptions listed before the first real run, checked on 14 HLTV maps (match 1 dust2 first,
then all), demoparser2 0.42.2, game patches 14141 to 14178.

| # | Assumption | Status | What is true |
|---|---|---|---|
| 1 | `parse_ticks` accepts `velocity_Z`, `FIRE`, `RIGHTCLICK`, `WALK`, `buttons` | wrong | demoparser2 never refuses a prop: an unknown one just returns no column (`WALK` does not exist). `buttons` is gone from patch 14172 on; `usercmd_buttonstate_1` replaces it (identical to the named props there). `extract_ticks.py` now checks the columns it gets. |
| 2 | `buttons` bits: attack `1<<0`, jump `1<<1`, duck `1<<2`, attack2 `1<<11`, speed `1<<16` | confirmed | Full layout checked bit by bit: also 3 forward, 4 back, 5 use, 9 / 10 move left / right, 13 reload, 33 scoreboard, 35 inspect. `btn_duck` matches the crouched state (`ducked`), not the `ducking` prop, which is the ~12-tick duck transition: the `ducking` column now reads `ducked`. |
| 3 | Scroll-wheel jumps show in the per-tick button state | wrong | They never show in the held state (`btn_jump` only sees the jump key). They are in the user command's scroll state, bit 1 of `usercmd_buttonstate_3`, one tick per input, 1 to 3 ticks apart: new column `btn_scroll_jump`, new event `scroll_jump`. Key press or scroll input precedes 99-100% of each player's take-offs; players split into spacebar-only, scroll-only and mixed. `player_jump` does not exist in these demos, so it is no fallback; the new derived `takeoff` event (airborne on + `vz` > 200 within 2 ticks) is the observable jump. |
| 4 | Tick rate is 64 | confirmed | Freeze time = 1280 ticks (20 s), round restart delay = 320 ticks (5 s), consecutive ticks with no gap. |
| 5 | `parse_header()` has `map_name` | confirmed | e.g. `de_dust2`; also `patch_version`, `server_name`. |
| 6 | When `total_rounds_played` increments | answered | On the `round_end` tick itself, so `post` ticks carried the next round's number: they are now moved back to the round that ended. Also found: a winner-less `round_end` at tick 1 (would have made round 0 all `post`, now dropped) and the freeze flag set on the last `round_end` tick (match-end intermission, now `post`, not a phantom extra round). |
| 7 | Event names and columns | confirmed | All as assumed. `round_end.winner` is `T` / `CT`, `reason` a string (`t_killed`, `bomb_exploded`...); bomb `site` is a numeric zone id. `bomb_beginplant` / `bomb_begindefuse` exist only in some demos. |
| 8 | Behaviour for an event absent from the demo | answered | Returns an empty list (no exception, no DataFrame); `transform.clean_events()` drops it. |
| 9 | World damage attacker SteamID encoding | answered | NaN (fall damage, `planted_c4` kills); becomes null. |
| 10 | `yaw` range | confirmed | -180..180. Pitch positive = looking down, checked against attacker / victim geometry at kills (correlation 0.91). |
| 11 | `active_weapon_name` strings, Zeus slot | confirmed | Every name of the 14 maps resolves to a slot (e.g. `USP-S`, `Five-SeveN`, `C4 Explosive`, `High Explosive Grenade`, `Zeus x27`, knife skins). |
| 12 | Fast weapon switch, intermediate slots, automatic switches | still unknown | Scroll-like chains are rare (3 to 22 per player per map, under 2% of switches), but the demo can't tell number-key use from fast switch off. Automatic switches are rare: 96% of switches have a client weapon-select command (`usercmd_weapon_select`) on the same tick. |
| 13 | Tick numbering in `-p2` files | still unknown | None of the 14 maps is split. |
| 14 | File sizes vs the synthetic estimate | answered | 18.8 to 36.6 MB of `ticks` per map, 16.6 to 24.4 MB per 40 minutes, against the 57 MB estimate (see SCHEMA.md). |
| 15 | Movement thresholds | confirmed | Shift-walk tops out at 112-130 u/s, running at 215-250 u/s; per-tick yaw change has median 0, 90th percentile 0.6, 99th 9.9 deg. The defaults fit. |

Also found on the way:

- A demo can hold a voided round before the real start (a pre-match round, then a restart): it
  announces `round_announce_match_start` twice. Everything before the freeze time ending at the last
  announcement is dropped.
- Some servers put coaches on a team slot (`Coach|name`, team 2 / 3, never alive): players never
  alive in the whole demo are now dropped.
- Players who disconnect after the last round (post-match tail) have fewer tick rows than the others;
  nothing is missing during play.
- `features.inspect_rhythm()` crashed for a player with no inspect in a map; fixed.
- The demos also carry per-tick mouse input (`usercmd_mouse_dx`, `usercmd_mouse_dy`) and sub-tick
  view angles (`usercmd_input_history`); not extracted here, worth a look for #37.
