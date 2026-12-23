"""Pure transformations: demoparser2-shaped DataFrames -> the schema tables (SCHEMA.md).

No demoparser2 import here: everything takes plain DataFrames, so it is tested on fakes.
Checked against real HLTV demos (demoparser2 0.42.2, December 2026), see the checklist in README.md.
"""
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from schema import BUTTONS, DEMO, EVENTS, TICKS

TICKRATE = 64  # same constant as ml/common.py. Header has no tick rate field; checked on real demos:
# freeze time = 1280 ticks (20 s), round restart delay = 320 ticks (5 s).
PLAYING_TEAMS = {2: "T", 3: "CT"}  # team_num; 0/1 = unassigned / spectators (coaches, casters)

# Per-tick props requested from demoparser2, all checked on real demos. demoparser2 does NOT raise on
# an unknown prop name: it silently returns no column (e.g. `WALK`), so the extractor checks columns.
VERIFIED_PROPS = [
    "X", "Y", "Z", "velocity_X", "velocity_Y", "velocity_Z", "pitch", "yaw",
    "FORWARD", "BACK", "LEFT", "RIGHT", "RELOAD", "INSPECT", "USE", "FIRE", "RIGHTCLICK",
    "is_walking", "is_airborne", "ducked", "is_alive", "is_freeze_period", "is_warmup_period",
    "active_weapon_name", "active_weapon_ammo", "total_rounds_played", "team_num", "team_clan_name",
]
# Bitmasks that depend on the game version: `buttons` (held keys) is gone from demos of patch 14172 and
# later; there demoparser2 derives the named props (FORWARD...) from `usercmd_buttonstate_1` instead,
# which matches them exactly. A button with none of its sources is stored as all False and listed in
# demo.missing_buttons.
OPTIONAL_PROPS = ["buttons", "usercmd_buttonstate_1", "usercmd_buttonstate_3"]

# CS2 input bitmask (InputBitMask_t). Checked bit by bit against the named props on a real demo:
# 0 attack (= FIRE), 1 jump, 2 duck, 3 forward, 4 back, 5 use, 9 / 10 move left / right,
# 11 attack2 (= RIGHTCLICK), 13 reload, 16 speed (walk key), 33 scoreboard, 35 inspect.
IN_ATTACK, IN_JUMP, IN_DUCK, IN_ATTACK2, IN_SPEED = 1 << 0, 1 << 1, 1 << 2, 1 << 11, 1 << 16

# Schema button -> ordered sources: a named boolean prop, or (bitmask column, bit).
# The first source present in the parsed frame wins; none present = column all False + reported.
# `buttons` (old patches) and `usercmd_buttonstate_1` (all patches) are the held state per tick; on a
# demo that has both they agree (same jump presses per player). `usercmd_buttonstate_3` is the scroll
# state of the player's user command (CInButtonState: 1 = held, 2 = changed, 3 = scroll): scroll-wheel
# jumps appear ONLY there, never in the held state (a scroll notch is a sub-tick press).
BUTTON_SOURCES: dict[str, list[str | tuple[str, int]]] = {
    "forward": ["FORWARD"], "back": ["BACK"], "left": ["LEFT"], "right": ["RIGHT"],
    "reload": ["RELOAD"], "use": ["USE"], "inspect": ["INSPECT"],
    "attack": ["FIRE", ("buttons", IN_ATTACK), ("usercmd_buttonstate_1", IN_ATTACK)],
    "attack2": ["RIGHTCLICK", ("buttons", IN_ATTACK2), ("usercmd_buttonstate_1", IN_ATTACK2)],
    # no `WALK` prop exists; the *state* is `walking` (is_walking)
    "walk": [("buttons", IN_SPEED), ("usercmd_buttonstate_1", IN_SPEED)],
    # jump KEY held (spacebar); scroll jumps are in scroll_jump
    "jump": [("buttons", IN_JUMP), ("usercmd_buttonstate_1", IN_JUMP)],
    # the *state* is `ducking` (from the `ducked` prop)
    "duck": [("buttons", IN_DUCK), ("usercmd_buttonstate_1", IN_DUCK)],
    "scroll_jump": [("usercmd_buttonstate_3", IN_JUMP)],
}

# A jump take-off: airborne turns on and the vertical speed exceeds this within TAKEOFF_LAG ticks
# (velocity_Z is still ~0 on the first airborne tick; the jump impulse shows 1-2 ticks later, ~285 u/s).
# Falling off a ledge also turns airborne on, with vz <= 0. Replaces `player_jump`, absent from demos.
TAKEOFF_VZ, TAKEOFF_LAG = 200.0, 2

# Fired at the freeze end of the first real round. A demo can hold a voided round before it (a pre-match
# round, or a match restarted after its first round): the last announcement marks the real start.
MATCH_START = "round_announce_match_start"

# Game event name -> how its columns map onto the events table (actor, target, weapon...).
# All checked on real demos. An event absent from a demo comes back as an empty list.
GAME_EVENTS = {
    "round_start": {"type": "round_start"},
    "round_freeze_end": {"type": "freeze_end"},
    "round_end": {"type": "round_end", "detail": ["winner", "reason"]},
    "weapon_fire": {"type": "shot", "steamid": "user_steamid", "weapon": "weapon"},
    "player_hurt": {"type": "hurt", "steamid": "attacker_steamid", "target_steamid": "user_steamid",
                    "weapon": "weapon", "hitgroup": "hitgroup", "damage": "dmg_health"},
    "player_death": {"type": "kill", "steamid": "attacker_steamid", "target_steamid": "user_steamid",
                     "weapon": "weapon", "headshot": "headshot"},
    **{name: {"type": name, "steamid": "user_steamid", "detail": ["site"]} for name in (
        "bomb_beginplant", "bomb_planted", "bomb_begindefuse", "bomb_defused", "bomb_exploded",
        "bomb_dropped", "bomb_pickup")},
}


@dataclass(frozen=True)
class DemoId:
    """Where a .dem file sits in our naming conventions (same as ml/extract.py and ml/common.py)."""

    match: str  # parent folder
    map_game: str  # file stem without -pN
    part: int  # N of -pN, 0 when the map is a single file
    demo_id: str  # <match>__<stem>, same key as data/fingerprints/<match>__<stem>.csv

    @classmethod
    def of(cls, path: Path) -> "DemoId":
        found = re.search(r"-p(\d+)$", path.stem)
        return cls(match=path.parent.name, map_game=re.sub(r"-p\d+$", "", path.stem),
                   part=int(found.group(1)) if found else 0, demo_id=f"{path.parent.name}__{path.stem}")

    def output_dir(self, root: Path) -> Path:
        return root / self.match / self.map_game

    def output_path(self, root: Path, table: str) -> Path:
        suffix = f"-p{self.part}" if self.part else ""
        return self.output_dir(root) / f"{table}{suffix}.parquet"


# ---------- ticks ----------

def playing_rows(raw: pd.DataFrame) -> pd.DataFrame:
    """Rows of real players outside warmup (drops coaches, casters, spectators, warmup ticks).

    Some servers put coaches on a team (team_num 2 / 3, e.g. 'Coach|name'); they are never alive, so a
    SteamID that is never alive in the whole demo is dropped too."""
    warmup = raw["is_warmup_period"].fillna(False).astype(bool)
    rows = raw[~warmup & raw["team_num"].isin(list(PLAYING_TEAMS))]
    ever_alive = rows.loc[rows["is_alive"].fillna(False).astype(bool).to_numpy(), "steamid"].unique()
    return rows[rows["steamid"].isin(ever_alive)]


def _flag(raw: pd.DataFrame, column: str) -> np.ndarray:
    """Boolean prop, None -> False (player disconnected / not spawned, as in ml/common.py)."""
    return raw[column].fillna(False).astype(bool).to_numpy()


def buttons(raw: pd.DataFrame) -> tuple[dict[str, np.ndarray], list[str]]:
    """One held-flag array per schema button, plus the buttons for which no source was found."""
    out, missing = {}, []
    for name in BUTTONS:
        for source in BUTTON_SOURCES[name]:
            if isinstance(source, str) and source in raw:
                out[name] = _flag(raw, source)
                break
            if isinstance(source, tuple) and source[0] in raw:
                mask = raw[source[0]].fillna(0).astype("uint64").to_numpy()
                out[name] = (mask & np.uint64(source[1])) != 0
                break
        else:
            out[name] = np.zeros(len(raw), dtype=bool)
            missing.append(name)
    return out, missing


def _freeze_by_tick(rows: pd.DataFrame) -> pd.Series:
    """A tick is frozen if any player reports it. Missing flags count as false."""
    flags = rows["is_freeze_period"].fillna(False).astype(bool)
    return flags.groupby(rows["tick"]).any()


def phases(raw: pd.DataFrame, round_end_ticks: np.ndarray) -> pd.Series:
    """Phase of every tick: 'post' (from a round_end event until the next freeze time starts),
    'freeze' (is_freeze_period) or 'live'. Returned indexed by tick.

    'post' wins over the freeze flag: after the last round the server sets is_freeze_period on the
    round_end tick itself (match-end intermission), which is not the start of a new round."""
    freeze = _freeze_by_tick(raw)
    ticks = freeze.index.to_numpy()
    starts = ticks[freeze.to_numpy() & ~np.r_[False, freeze.to_numpy()[:-1]]]
    bounds = np.r_[starts, np.asarray(round_end_ticks, dtype=ticks.dtype)]
    kinds = np.r_[np.zeros(len(starts), bool), np.ones(len(round_end_ticks), bool)]  # True = round_end
    order = np.argsort(bounds, kind="stable")
    bounds, kinds = bounds[order], kinds[order]
    last = np.searchsorted(bounds, ticks, side="right") - 1
    after_end = np.where(last >= 0, kinds[np.clip(last, 0, None)], False) if len(bounds) else False
    # A freeze start on the same tick as a round_end sorts before it (stable sort), so it doesn't end 'post'.
    phase = np.where(after_end, "post", np.where(freeze.to_numpy(), "freeze", "live"))
    return pd.Series(phase, index=freeze.index, name="phase")


def ticks_table(raw: pd.DataFrame, demo_id: str, round_end_ticks: np.ndarray | None = None
                ) -> tuple[pd.DataFrame, list[str]]:
    """parse_ticks() output -> the `ticks` table (one row per player per tick), plus missing buttons.

    `round_end_ticks`: ticks of the round_end events (enables the 'post' phase)."""
    raw = playing_rows(raw).sort_values(["steamid", "tick"], kind="stable")
    round_end_ticks = np.array([] if round_end_ticks is None else round_end_ticks, dtype=np.int64)
    held, missing = buttons(raw)
    # Round index, same for every player on a tick: rounds completed so far (0 on the first round).
    # total_rounds_played increments ON the round_end tick (checked), so 'post' ticks would carry the
    # next round's number: they are moved back to the round that just ended.
    phase = phases(raw, round_end_ticks)
    completed = raw.groupby("tick")["total_rounds_played"].max().fillna(0).astype(int)
    rounds = (completed - (phase.reindex(completed.index) == "post")).clip(lower=0)
    tick = raw["tick"].to_numpy()
    out = pd.DataFrame({
        "demo_id": demo_id,
        "tick": tick.astype(np.int32),
        "round": rounds.reindex(tick).to_numpy().astype(np.int16),
        "phase": phase.reindex(tick).to_numpy(),
        "steamid": raw["steamid"].astype(str).to_numpy(),
        "side": raw["team_num"].map(PLAYING_TEAMS).to_numpy(),
        "x": raw["X"].to_numpy(np.float32), "y": raw["Y"].to_numpy(np.float32),
        "z": raw["Z"].to_numpy(np.float32),
        "vx": raw["velocity_X"].to_numpy(np.float32), "vy": raw["velocity_Y"].to_numpy(np.float32),
        "vz": raw["velocity_Z"].to_numpy(np.float32),
        "pitch": raw["pitch"].to_numpy(np.float32), "yaw": raw["yaw"].to_numpy(np.float32),
        **{f"btn_{name}": held[name] for name in BUTTONS},
        "weapon": raw["active_weapon_name"].where(raw["active_weapon_name"].notna(), None).to_numpy(),
        "ammo": pd.array(raw["active_weapon_ammo"].to_numpy(), dtype="Int16"),
        "alive": _flag(raw, "is_alive"), "airborne": _flag(raw, "is_airborne"),
        "ducking": _flag(raw, "ducked"), "walking": _flag(raw, "is_walking"),
    })
    return out.sort_values(["tick", "steamid"], kind="stable").reset_index(drop=True)[TICKS.names], missing


# ---------- events ----------

def _steamid(values: pd.Series) -> pd.Series:
    """SteamIDs as strings, with world / missing attackers as null (they come as NaN: fall damage,
    planted C4; 0 / "None" are handled too in case another demo encodes them that way)."""
    text = values.astype("string")
    bad = text.isna() | text.isin(["0", "None", "nan", ""])
    return text.astype(object).where(~bad.to_numpy(bool), None)


def from_game_event(raw: pd.DataFrame, spec: dict) -> pd.DataFrame:
    """One parse_event() table -> events rows (no demo_id / round yet). Missing columns become null."""
    def column(name: str | None) -> pd.Series:
        return raw[name] if name and name in raw else pd.Series([None] * len(raw), index=raw.index)

    detail = None
    if "detail" in spec:
        parts = [f"{c}=" + raw[c].astype(str) for c in spec["detail"] if c in raw]
        detail = parts[0].str.cat(parts[1:], sep=";") if parts else None
    headshot = column(spec.get("headshot"))
    return pd.DataFrame({
        "tick": raw["tick"].to_numpy(),
        "type": spec["type"],
        "steamid": _steamid(column(spec.get("steamid"))).to_numpy(),
        "target_steamid": _steamid(column(spec.get("target_steamid"))).to_numpy(),
        "weapon": column(spec.get("weapon")).to_numpy(),
        "prev_weapon": None,
        "headshot": pd.array(headshot.to_numpy(), dtype="boolean"),
        "hitgroup": column(spec.get("hitgroup")).to_numpy(),
        "damage": pd.array(pd.to_numeric(column(spec.get("damage"))).to_numpy(), dtype="Int16"),
        "detail": detail.to_numpy() if detail is not None else None,
    })


def _same_player(ticks: pd.DataFrame) -> np.ndarray:
    sid = ticks["steamid"].to_numpy()
    same = np.zeros(len(ticks), dtype=bool)
    same[1:] = sid[1:] == sid[:-1]
    return same


def _starts(ticks: pd.DataFrame, column: str, same: np.ndarray) -> np.ndarray:
    """First true row of each run. The first row of a player starts a new run."""
    flag = ticks[column].to_numpy(bool)
    start = flag.copy()
    start[1:] &= ~(same[1:] & flag[:-1])
    return start


def rising_edges(ticks: pd.DataFrame, column: str, same: np.ndarray | None = None) -> pd.DataFrame:
    """Rows where a flag turns on, within a player sorted by tick."""
    return ticks[_starts(ticks, column, _same_player(ticks) if same is None else same)]


def takeoffs(ticks: pd.DataFrame, same: np.ndarray | None = None) -> np.ndarray:
    """Keep airborne starts with upward speed in the existing look-ahead window."""
    if same is None:
        same = _same_player(ticks)
    start = _starts(ticks, "airborne", same) & ticks["alive"].to_numpy(bool)
    fast = ticks["vz"].to_numpy(float) > TAKEOFF_VZ
    up = fast.copy()
    tick = ticks["tick"].to_numpy(np.int64)
    # Only inspect the small set of airborne starts. The rows are sorted by player.
    candidates = np.flatnonzero(start & ~up)
    for lag in range(1, TAKEOFF_LAG + 1):
        candidates = candidates[candidates + lag < len(ticks)]
        later = candidates + lag
        within = tick[later] - tick[candidates] <= TAKEOFF_LAG
        candidates = candidates[same[later] & within]
        up[candidates] |= fast[candidates + lag]
    return start & up


def derived_events(ticks: pd.DataFrame) -> pd.DataFrame:
    """Events read from the ticks table: weapon switches, inspect and jump-key presses, scroll jumps,
    jump take-offs.

    A weapon switch is any change of the active weapon between two ticks of a live player, so it also
    counts automatic switches (grenade thrown, weapon dropped or picked up). `scroll_jump` is one event
    per tick carrying a scroll-wheel jump input (several notches in one tick count once)."""
    columns = ["tick", "steamid", "weapon", "alive", "airborne", "vz",
               "btn_inspect", "btn_jump", "btn_scroll_jump"]
    # ticks_table already puts ticks in order. Stable grouping keeps that order for each player.
    keys = ["steamid"] if ticks["tick"].is_monotonic_increasing else ["steamid", "tick"]
    t = ticks[columns].sort_values(keys, kind="stable")
    # Compare compact codes and materialise names only for actual weapon changes.
    weapon, _ = t["weapon"].factorize()
    alive = t["alive"].to_numpy(bool)
    same = _same_player(t)
    prev_weapon = np.roll(weapon, 1)
    valid = same & alive & np.roll(alive, 1)
    valid &= (weapon >= 0) & (prev_weapon >= 0)
    switch = np.flatnonzero(valid & (weapon != prev_weapon))
    rows = [pd.DataFrame({"tick": t["tick"].to_numpy()[switch], "type": "weapon_switch",
                          "steamid": t["steamid"].iloc[switch].astype(str).to_numpy(),
                          "weapon": t["weapon"].iloc[switch].astype(object).to_numpy(),
                          "prev_weapon": t["weapon"].iloc[switch - 1].astype(object).to_numpy()})]
    picks = {"inspect": rising_edges(t, "btn_inspect", same), "jump": rising_edges(t, "btn_jump", same),
             "scroll_jump": t[t["btn_scroll_jump"].to_numpy(bool)], "takeoff": t[takeoffs(t, same)]}
    for kind, picked in picks.items():
        rows.append(pd.DataFrame({"tick": picked["tick"].to_numpy(), "type": kind,
                                  "steamid": picked["steamid"].astype(str).to_numpy(),
                                  "weapon": picked["weapon"].to_numpy()}))
    return pd.concat(rows, ignore_index=True)


def events_table(raw_events: dict[str, pd.DataFrame], ticks: pd.DataFrame, demo_id: str) -> pd.DataFrame:
    """Game events (GAME_EVENTS) + events derived from the ticks table -> the `events` table.

    Each event gets the round of the last tick at or before it; events before the first kept tick
    (warmup) are dropped."""
    parts = [from_game_event(raw_events[name], spec) for name, spec in GAME_EVENTS.items()
             if name in raw_events and len(raw_events[name])]
    parts = [p for p in [*parts, derived_events(ticks)] if len(p)]
    events = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["tick", "type"])
    events = events.reindex(columns=[c for c in EVENTS.names if c not in ("demo_id", "round")])
    events["tick"] = events["tick"].astype(np.int64)
    rounds = ticks.groupby("tick")["round"].max().reset_index().astype({"tick": np.int64})
    events = pd.merge_asof(events.sort_values("tick", kind="stable"), rounds, on="tick", direction="backward")
    events = events.dropna(subset=["round"])
    events["round"] = events["round"].astype(np.int16)
    events["tick"] = events["tick"].astype(np.int32)
    events["demo_id"] = demo_id
    events["headshot"] = events["headshot"].astype("boolean")
    events["damage"] = events["damage"].astype("Int16")
    for column in ("steamid", "target_steamid", "weapon", "prev_weapon", "hitgroup", "detail"):
        events[column] = events[column].astype(object).where(events[column].notna(), None)
    return events[EVENTS.names].reset_index(drop=True)


# ---------- demo metadata ----------

def demo_table(raw: pd.DataFrame, header: dict, ticks: pd.DataFrame, ident: DemoId, *,
               played_on: str | None, missing_buttons: list[str]) -> pd.DataFrame:
    """One row per player: demo-level metadata + name, team (at the player's last tick), first side.

    `header` is parse_header()'s dict (map key `map_name`, e.g. `de_dust2`)."""
    rows = playing_rows(raw).sort_values("tick", kind="stable")
    last = rows.groupby(rows["steamid"].astype(str)).last()
    first_side = ticks.groupby("steamid", observed=True)["side"].first()
    players = sorted(first_side.index.astype(str))
    return pd.DataFrame({
        "demo_id": ident.demo_id, "match": ident.match, "map_game": ident.map_game,
        "part": np.int8(ident.part), "map": header.get("map_name"), "tickrate": np.int16(TICKRATE),
        "played_on": played_on, "n_ticks": np.int32(ticks["tick"].nunique()),
        "steamid": players,
        "name": last["name"].reindex(players).to_numpy() if "name" in last else None,
        "team": last["team_clan_name"].reindex(players).to_numpy() if "team_clan_name" in last else None,
        "first_side": first_side.reindex(players).astype(str).to_numpy(),
        "missing_buttons": ",".join(missing_buttons) or None,
    })[DEMO.names]


def clean_events(raw_events: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Drop demoparser2 artefacts: empty results (an absent event comes back as an empty list, not a
    DataFrame) and `round_end` rows without a winner (demos start with one at tick 1, at match start,
    which would otherwise turn the whole first round into 'post')."""
    out = {name: frame for name, frame in raw_events.items()
           if isinstance(frame, pd.DataFrame) and len(frame)}
    end = out.get("round_end")
    if end is not None and "winner" in end:
        out["round_end"] = end[end["winner"].notna()]
    return out


def match_start_tick(raw: pd.DataFrame, raw_events: dict[str, pd.DataFrame]) -> int | None:
    """First tick of the real match: start of the freeze time that ends at the last MATCH_START
    announcement. None when the demo has no announcement (e.g. the second part of a split map)."""
    start = raw_events.get(MATCH_START)
    if start is None or not len(start):
        return None
    announced = int(start["tick"].max())
    rows = playing_rows(raw)
    freeze = _freeze_by_tick(rows)
    on = freeze.to_numpy()
    starts = freeze.index.to_numpy()[on & ~np.r_[False, on[:-1]]]
    starts = starts[starts <= announced]
    return int(starts.max()) if len(starts) else announced


def round_end_ticks(raw_events: dict[str, pd.DataFrame]) -> np.ndarray:
    end = raw_events.get("round_end")
    return np.array([] if end is None or not len(end) else end["tick"].to_numpy(), dtype=np.int64)


def transform(raw_ticks: pd.DataFrame, raw_events: dict[str, pd.DataFrame], header: dict,
              ident: DemoId, played_on: str | None) -> dict[str, pd.DataFrame]:
    """Everything parsed from one demo -> the three schema tables."""
    raw_events = clean_events(raw_events)
    first = match_start_tick(raw_ticks, raw_events)
    if first is not None:  # drop a voided pre-match round and everything before it
        raw_ticks = raw_ticks[raw_ticks["tick"] >= first]
        raw_events = {name: frame[frame["tick"] >= first] for name, frame in raw_events.items()}
    ticks, missing = ticks_table(raw_ticks, ident.demo_id, round_end_ticks(raw_events))
    return {
        "ticks": ticks,
        "events": events_table(raw_events, ticks, ident.demo_id),
        "demo": demo_table(raw_ticks, header, ticks, ident, played_on=played_on, missing_buttons=missing),
    }
