# Tick-level schema (issue #36)

What one demo becomes. Three Parquet files per demo (zstd), written by `extract_ticks.py`:

```
data/ticks/<match_folder>/<map_game>/ticks.parquet
data/ticks/<match_folder>/<map_game>/events.parquet
data/ticks/<match_folder>/<map_game>/demo.parquet
```

`<match_folder>` and `<map_game>` follow `ml/extract.py` / `ml/common.py`: the parent folder of the
`.dem`, and the file stem without `-pN`. Split recordings write `ticks-p1.parquet`,
`ticks-p2.parquet`, etc. in the same folder. The extractor submits parts in numeric order and rejects
duplicate destinations before starting workers.
`demo_id` = `<match_folder>__<stem>`,
the same key as `data/fingerprints/<match_folder>__<stem>.csv`.

The column definitions live in `schema.py` (pyarrow schemas); this file explains them.
`schema.to_arrow()` validates every table before it is written: exact columns and order, types,
no nulls in non-nullable columns, allowed values (phase, side, event type), no duplicate
`(demo_id, tick, steamid)` rows.

**Status column.** `verified` = checked against real HLTV demos (14 maps, 5 matches, game patches
14141 to 14178, demoparser2 0.42.2; the checklist is in README.md). `derived` = computed by us from
other columns.

Two game-version facts shape the sources below. demoparser2 does not raise on an unknown prop: it
returns no column (`extract_ticks.py` checks every requested column). And the `buttons` bitmask is
gone from demos of patch 14172 and later; the user-command button state `usercmd_buttonstate_1`
exists on every patch checked. On older builds the named flags can lag behind the command.
The offset varies by action, so we do not shift ticks or events.

## `ticks`: one row per player per tick

Rows kept: players with `team_num` 2 (T) or 3 (CT), outside warmup (`is_warmup_period`), who are alive
at least once in the demo, from the start of the freeze time that ends at the last
`round_announce_match_start` event (one demo holds a voided first round and a restart before it; the
other 13 announce the start once, at the first freeze end). Coaches, casters and spectators are dropped, including coaches some servers
put on a team slot. Dead players keep their rows (`alive = false`). Players who disconnect after the
last round have no rows for the rest of the post-match tail.

| Column | Type | Unit / values | Source | Status |
|---|---|---|---|---|
| `demo_id` | dict string | `<match>__<stem>` | file path | derived |
| `tick` | int32 | server tick | `tick` column of `parse_ticks` | verified |
| `round` | int16 | 0 = first round | `total_rounds_played`, max over players on the tick, minus 1 on `post` ticks | verified (it increments on the `round_end` tick itself) |
| `phase` | dict string | `freeze` / `live` / `post` | `is_freeze_period` + `round_end` event ticks | verified |
| `steamid` | dict string | SteamID64 | `steamid` | verified |
| `side` | dict string | `T` / `CT` | `team_num` (2 / 3) | verified |
| `x`, `y`, `z` | float32 | game units | `X`, `Y`, `Z` | verified |
| `vx`, `vy` | float32 | units / s | `velocity_X`, `velocity_Y` | verified |
| `vz` | float32 | units / s | `velocity_Z`; still ~0 on the first airborne tick, the jump impulse (~285) shows 1-2 ticks later | verified |
| `pitch` | float32 | degrees, positive = looking down | `pitch` | verified |
| `yaw` | float32 | degrees, -180..180 (code wraps anyway) | `yaw` | verified |
| `btn_forward`, `btn_back`, `btn_left`, `btn_right` | bool | held | command bits 3, 4, 9, 10 | derived |
| `btn_reload`, `btn_use`, `btn_inspect` | bool | held | command bits 13, 5, 35 | derived |
| `btn_attack`, `btn_attack2` | bool | held | command bits 0, 11 | derived |
| `btn_walk`, `btn_jump`, `btn_duck` | bool | held keys | command bits 16, 1, 2 | derived |
| `btn_scroll_jump` | bool | a scroll-wheel jump input on this tick | bit `1<<1` of `usercmd_buttonstate_3` (the scroll state) | verified |
| `weapon` | dict string, nullable | e.g. `AK-47`, `Glock-18` | `active_weapon_name` | verified |
| `ammo` | int16, nullable | bullets in clip | `active_weapon_ammo` | verified |
| `alive` | bool | | `is_alive` | verified |
| `airborne` | bool | | `is_airborne` | verified |
| `ducking` | bool | crouched state (not the key) | `ducked` (demoparser2's own `ducking` is the ~12-tick duck transition, not the state) | verified |
| `walking` | bool | shift-walk state (not the key) | `is_walking` | verified |
| `legacy_btn_*` | bool | previous value for each held key | see below | derived |
| `has_command` | bool | held command present on this tick | non-null `usercmd_buttonstate_1` | derived |

Boolean props that come back as `None` (player disconnected / not spawned) become `false`, as in
`ml/common.py`. A button with no source in a demo is stored as all `false` and listed in
`demo.missing_buttons`, so feature code can refuse to use it.

Held keys use the bits of `usercmd_buttonstate_1`. A zero means all keys are released.
When the command is missing on a tick, each key keeps its `legacy_btn_*` value.
Read `has_command` from the same extraction. Asking demoparser2 for the command alone can
return more missing values than asking for the full set of tick properties. For comparison,
these columns follow the old priority across the whole demo. Directions, reload, use and inspect
use their named props. Attack and secondary attack use `FIRE` and `RIGHTCLICK`, then fall back to
`buttons` and finally the command if a column is absent. Walk, jump and duck use `buttons` when
available and the command otherwise. There is no separate legacy column for scroll.

Jumps come from two sources and only both together cover every jump: a scroll-wheel jump is a
sub-tick input that never shows in the held state, only in `usercmd_buttonstate_3`. On the checked
maps, a held-key press or a scroll input sits within 3 ticks before 99-100% of each player's take-offs,
and players split cleanly into spacebar jumpers (no scroll input at all), scroll jumpers and mixed.

Phase rule: `post` from a `round_end` event until the next freeze time starts; `freeze` while
`is_freeze_period`; `live` otherwise. `post` wins over the freeze flag because after the last round
the server sets it on the `round_end` tick itself (match-end intermission). Demos start with a
`round_end` without a winner at match start: it is dropped. Without `round_end` events there is no
`post` phase.

## `events`: one row per event

| Column | Type | Meaning |
|---|---|---|
| `demo_id` | dict string | as in `ticks` |
| `tick` | int32 | tick of the event |
| `round` | int16 | round of the last `ticks` tick at or before the event; events before the first kept tick (warmup) are dropped |
| `type` | dict string | see below |
| `steamid` | dict string, nullable | actor: shooter, attacker, killer, switcher, planter |
| `target_steamid` | dict string, nullable | victim (hurt, kill) |
| `weapon` | dict string, nullable | weapon used, or weapon switched to |
| `prev_weapon` | dict string, nullable | weapon switched from |
| `headshot` | bool, nullable | kill only |
| `hitgroup` | dict string, nullable | hurt only |
| `damage` | int16, nullable | hurt only, health damage |
| `detail` | dict string, nullable | `winner=..;reason=..` (round_end), `site=..` (bomb) |

| `type` | Source | Columns used | Status |
|---|---|---|---|
| `round_start` | event `round_start` (tick = first freeze tick) | | verified |
| `freeze_end` | event `round_freeze_end` (tick = first live tick) | | verified |
| `round_end` | event `round_end`, rows without a winner dropped | `winner` (`T` / `CT`), `reason` (e.g. `t_killed`, `bomb_exploded`) | verified |
| `shot` | event `weapon_fire` | `user_steamid`, `weapon` | verified |
| `hurt` | event `player_hurt` | `attacker_steamid`, `user_steamid`, `weapon`, `hitgroup`, `dmg_health` | verified |
| `kill` | event `player_death` | `attacker_steamid`, `user_steamid`, `weapon`, `headshot` | verified |
| `bomb_beginplant`, `bomb_planted`, `bomb_begindefuse`, `bomb_defused`, `bomb_exploded`, `bomb_dropped`, `bomb_pickup` | events of the same name | `user_steamid`, `site` (a numeric zone id, not `A` / `B`) | verified; `bomb_beginplant` / `bomb_begindefuse` only exist in some demos |
| `weapon_switch` | `ticks.weapon` changes between two ticks of a live player | `weapon`, `prev_weapon` | derived (same rule as `vectors/habits.py`) |
| `inspect` | rising edge of `ticks.btn_inspect` | | derived |
| `jump` | rising edge of `ticks.btn_jump` (jump key) | | derived |
| `scroll_jump` | every tick with `ticks.btn_scroll_jump` (several notches in one tick count once) | | derived |
| `takeoff` | `ticks.airborne` turns on and `vz` > 200 within 2 ticks (excludes ledge drops) | | derived |

`player_jump` does not exist in these demos (not in `list_game_events()`), so it can't back up the
jump buttons; `takeoff` is the observable jump. An event absent from a demo comes back from
demoparser2 as an empty list (not an empty DataFrame, no exception).

World damage / unknown attackers (fall damage, planted C4) come as NaN and become null. Weapon names
differ between sources and are kept as given: `weapon_fire` uses `weapon_ak47`, `player_hurt` /
`player_death` use `ak47`, `active_weapon_name` uses `AK-47`.

## `demo`: one row per player

| Column | Type | Source | Status |
|---|---|---|---|
| `demo_id`, `match`, `map_game` | dict string | file path | derived |
| `part` | int8 | `-pN` suffix, 0 if none | derived |
| `map` | dict string, nullable | `parse_header()["map_name"]`, e.g. `de_dust2` | verified |
| `tickrate` | int16 | constant 64 (as `ml/common.py`); the header has no tick rate field | verified: freeze time = 1280 ticks (20 s), restart delay = 320 ticks (5 s) |
| `played_on` | dict string | `.dem` mtime, ISO date (rule of `ml/common.py`) | verified rule |
| `n_ticks` | int32 | distinct ticks in `ticks` | derived |
| `steamid` | dict string | | verified |
| `name` | dict string | `name` at the player's last tick (of their own rows, so players who left before the end are kept) | verified |
| `team` | dict string | `team_clan_name` at the player's last tick | verified |
| `first_side` | dict string | `side` at the player's first tick | derived |
| `missing_buttons` | dict string, nullable | comma-separated buttons with no source | derived |

`name` is kept for parity with `data/fingerprints/`; it is not needed by any feature and can be
dropped if the privacy rules require it.

## Size per demo

Rows: 10 players x 64 ticks/s x 40 min = **1.54 M rows** per demo (a full 40 min map; warmup excluded).

**Measured on 14 real maps** (37 to 65 minutes, 1.43 to 2.48 M rows each): `ticks` is 18.8 to 36.6 MB
per map, **16.6 to 24.4 MB per 40 minutes** (median about 20), 341 MB for all 14. That is 2.5 to 3
times below the synthetic estimate below: real velocities are often exactly 0 or a constant max speed,
and dead players repeat their last values. `events` is 0.1 to 0.2 MB per map. Extraction takes **29 to
65 s per map** (2 maps at a time) with a peak of about 2.8 GiB of RAM per worker; machine and per-map
figures in [TIMINGS.md](TIMINGS.md).

The synthetic estimate made before the first real demo, kept for reference. Measured on a synthetic 1.54 M-row table with realistic shapes (smooth random-walk positions and view
angles, sparse button presses, weapon and round runs), zstd, via `schema.write()`:

| Columns | Parquet size |
|---|---|
| position `x`, `y`, `z` | 18.8 MB |
| velocity `vx`, `vy`, `vz` | 20.1 MB |
| `pitch`, `yaw` | 12.4 MB |
| 12 button columns | 1.0 MB |
| everything else (ids, round, phase, side, weapon, ammo, flags) | 5.0 MB |
| **total `ticks` per demo** | **57 MB** (253 MB in memory as pandas) |

The float columns are 90% of the file. Our random-walk floats barely compress; real velocities are
often exactly 0 or a constant max speed, and dead players repeat their last values, so a real demo
comes in lower (see above). If size matters later, Parquet's `BYTE_STREAM_SPLIT` encoding for the
float columns is the first thing to try. `events` is small (tens of thousands of rows, well under 1 MB) and `demo` is
negligible.

### Is every tick needed?

Yes for anything about aim and motor timing: view-angle speed / acceleration during flicks (#37),
key-tap durations and counter-strafe timing (#38), the movement matrix (#39) all live at tick
resolution, and some already lose information to sub-tick inputs. Buttons and flags cost almost
nothing (Parquet bit-packs and run-length encodes them). Only positions could be downsampled (routes
need about 8 Hz), but positions are also needed at full rate for velocity checks and aim geometry, and
the saving would be a few MB per demo. Recommendation: keep every tick for every column, and
downsample in the feature code where useful.
