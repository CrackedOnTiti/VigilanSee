"""Build shot candidates and firing intervals from one map's tick and event tables."""

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

KEY = ["round", "tick", "steamid"]
POSITION = [*KEY, "side", "alive", "phase", "x", "y", "z", "pitch", "yaw", "ducking"]
TICK_COLUMNS = [*POSITION, "weapon", "vx", "vy", "btn_attack"]
EVENT_COLUMNS = [*KEY, "type", "target_steamid", "weapon"]
WEAPON_NAMES = {
    "rifle": {
        "ak47": "AK-47",
        "m4a1": "M4A4",
        "m4a1_silencer": "M4A1-S",
        "famas": "FAMAS",
        "galilar": "Galil AR",
    },
    "pistol": {
        "cz75a": "CZ75-Auto",
        "deagle": "Desert Eagle",
        "elite": "Dual Berettas",
        "fiveseven": "Five-SeveN",
        "glock": "Glock-18",
        "hkp2000": "P2000",
        "p250": "P250",
        "tec9": "Tec-9",
        "usp_silencer": "USP-S",
    },
    "smg": {"mac10": "MAC-10", "mp7": "MP7", "mp9": "MP9", "ump45": "UMP-45"},
    "sniper": {"awp": "AWP", "ssg08": "SSG 08"},
    "heavy": {"mag7": "MAG-7"},
}
CLASSES = {"weapon_" + k: g for g, v in WEAPON_NAMES.items() for k in v}
WEAPONS = {"weapon_" + k: name for v in WEAPON_NAMES.values() for k, name in v.items()}


def candidates(ticks, e):
    """Use eye-to-eye angle, without line-of-sight filtering.

    Flag a same-tick victim's prior position separately for the sensitivity check.
    """
    shots = e[e.type.eq("shot") & e.weapon.isin(WEAPONS)][[*KEY, "weapon"]]
    t = ticks[POSITION]
    t = t[t.phase.eq("live") & t.tick.isin(pd.concat([shots.tick, shots.tick - 1]))].copy()
    t["z"] = t.z + np.where(t.ducking, 46, 64)
    live = t[t.alive]
    a = shots.merge(live, on=KEY, validate="m:1").reset_index(names="id")
    b = a.merge(live, on=KEY[:2], suffixes=("", "_v"))
    b = b[b.side != b.side_v].copy()
    b["fallback"] = False
    # Restrict the alternative to matching same-tick kills, dead now and alive exactly one tick earlier.
    kills = e[e.type.eq("kill")][[*KEY, "target_steamid", "weapon"]].copy()
    kills["weapon"] = "weapon_" + kills.weapon.astype(str)
    victim = ["round", "tick", "target_steamid"]
    dead = t[~t.alive][KEY].rename(columns={"steamid": "target_steamid"})
    prior = live.rename(columns={"steamid": "target_steamid"}).copy()
    prior["tick"] += 1
    extra = (
        a.merge(kills, on=[*KEY, "weapon"])
        .merge(dead, on=victim)
        .merge(prior, on=victim, suffixes=("", "_v"))
    )
    extra = extra[extra.side != extra.side_v].rename(columns={"target_steamid": "steamid_v"})
    extra["fallback"] = True
    b = pd.concat([b, extra], ignore_index=True)
    delta = np.array([b[c + "_v"] - b[c] for c in "xyz"], float)
    p, y = np.radians(b.pitch.astype(float)), np.radians(b.yaw.astype(float))
    v = np.array([np.cos(p) * np.cos(y), np.cos(p) * np.sin(y), -np.sin(p)])
    dist = np.linalg.norm(delta, axis=0)
    b["angle"] = np.degrees(np.arccos(np.clip((delta * v).sum(0) / np.where(dist > 0, dist, np.nan), -1, 1)))
    b["dist"] = dist
    out = a[["id", *KEY, "weapon"]].merge(
        b[["id", "steamid_v", "angle", "dist", "fallback"]], on="id", how="left"
    )
    return out


def _label(shots, t, attack):
    """An unknown or released trigger cannot link shots into one run."""
    t = t.loc[
        t.alive & t.phase.eq("live") & attack.fillna(False) & t.weapon.isin(WEAPONS.values()),
        [*KEY, "weapon"],
    ].sort_values(["steamid", "round", "tick"])
    k = t[["steamid", "round", "weapon"]]
    t["press"] = (~k.eq(k.shift()).all(axis=1) | t.tick.diff().ne(1)).cumsum()
    a = shots.assign(weapon=shots.weapon.map(WEAPONS)).merge(
        t, on=[*KEY, "weapon"], how="left", validate="1:1"
    )
    a["held"] = a.press.notna()
    a.loc[~a.held, "press"] = -1 - np.arange((~a.held).sum())
    return a[["id", "press", "held"]].astype({"press": "int64"})


def _pitch(ticks, events):
    """Keep movement at 25 units/s or above, outside ±2 ticks of any shot."""
    velocity = ticks[["vx", "vy"]].to_numpy(dtype=float)
    keep = ticks.alive & ticks.phase.eq("live") & np.isfinite(ticks.pitch)
    keep &= np.isfinite(velocity).all(axis=1) & (np.hypot(*velocity.T) >= 25)
    moving = ticks.loc[keep, [*KEY, "pitch"]]
    shots = events.loc[events.type.eq("shot"), KEY].dropna().drop_duplicates()
    window = pd.concat([shots.assign(tick=shots.tick.astype("int64") + i) for i in range(-2, 3)])
    near = pd.MultiIndex.from_frame(moving[KEY]).isin(pd.MultiIndex.from_frame(window))
    return moving.loc[~near]


def _summary(moving, attack):
    p = moving.loc[~attack.loc[moving.index]].groupby("steamid", observed=True).pitch
    q = p.quantile([0.25, 0.5, 0.75]).unstack().reindex(columns=[0.25, 0.5, 0.75])
    return pd.DataFrame({"n": p.size(), "median": q[0.5], "iqr": q[0.75] - q[0.25]}).reset_index()


def tick_columns(paths):
    """Use a single extraction generation across the comparison."""
    extra = ["has_command", "legacy_btn_attack"]
    found = {tuple(k in names for k in extra) for names in (pq.read_schema(path).names for path in paths)}
    if found == {(False, False)}:
        return TICK_COLUMNS
    if found == {(True, True)}:
        return [*TICK_COLUMNS, *extra]
    raise ValueError("Mixed or incomplete command columns. Rebuild all maps together.")


def _command(ticks, dem):
    from demoparser2 import DemoParser  # noqa: PLC0415  Only raw demo parsing needs this dependency.

    key = ["tick", "steamid"]
    raw = DemoParser(str(dem)).parse_ticks(["usercmd_buttonstate_1"])
    if "usercmd_buttonstate_1" not in raw:
        raise ValueError("Missing usercmd_buttonstate_1 in parsed demo")
    raw["steamid"] = raw.steamid.astype(str)
    flags = raw.set_index(key).usercmd_buttonstate_1.reindex(pd.MultiIndex.from_frame(ticks[key]))
    if flags.isna().all():
        raise ValueError("No command data matches this map")
    attack = pd.Series((flags.fillna(0).to_numpy("uint64") & 1) == 1, index=ticks.index)
    return attack, flags.isna().to_numpy()


def extract(ticks, events, dem, mapid=0, *, exclude_unknown=False):
    """Return candidates, command and original presses, deaths, and both pitch summaries.

    Press IDs and shot IDs are local to this map. For the pitch comparison only,
    exclude_unknown removes missing commands instead of counting them as inactive.
    """
    ticks = ticks.reset_index(drop=True)
    if "legacy_btn_attack" in ticks:
        original = ticks.legacy_btn_attack
        missing = ~ticks.has_command
        if missing.all():
            raise ValueError("No command data matches this map")
        # A fallback value is not evidence of a continuous press.
        command = ticks.btn_attack & ~missing
    else:
        command, missing = _command(ticks, dem)
        original = ticks.btn_attack
    shots = candidates(ticks, events)
    unique = shots.drop_duplicates("id")[[*KEY, "id", "weapon"]]
    deaths = (
        events.loc[events.type.eq("kill"), ["round", "target_steamid", "tick"]]
        .dropna()
        .rename(columns={"target_steamid": "steamid_v", "tick": "death"})
        .groupby(["round", "steamid_v"], observed=True, as_index=False)
        .death.min()
    )
    moving = _pitch(ticks, events)
    tables = (
        shots,
        _label(unique, ticks, command),
        _label(unique, ticks, original),
        deaths,
        _summary(moving, command | missing if exclude_unknown else command),
        _summary(moving, original),
    )
    return tuple(frame.assign(mapid=mapid) for frame in tables)
