"""Client frame rate from the frame history of each user command: per-tick values, scenes, estimates.

What the field is. usercmd_input_history holds, per user command (one per server tick), a list of client
frames with the client render time of each (render_tick_count + render_tick_fraction, in server ticks).
Mechanics probes before the choices below were fixed (6,000 ticks of one development map, iem-rio
mouz-vs-aurora-m1-dust2, all 10 players; no identity or stability result looked at):
  - the list has at most 4 entries; almost every tick of an alive player has exactly 4, moving the mouse
    or not; dead or absent players have 0;
  - render times strictly increase within a command; the median gap between two entries is 0.21 to 0.23
    ticks for every player (about 3.3 ms, about 300 frames per second);
  - the gap from the last entry of one command to the first of the next is larger (median 0.30 to 0.40
    ticks). With at most 4 entries kept and about 4.7 frames per tick, the oldest frame or so of each
    command is dropped. So the entries are the last consecutive frames of the command, and the gap between
    two entries of one command is one frame time;
  - the gaps cluster around several values (about 0.11, 0.21, 0.33 and 0.39 ticks): frame pacing is uneven;
  - usercmd_mouse_dx equals the count of the last history frame on only 10% to 30% of ticks. Its exact
    meaning is unknown, so the ratio of true counts to mouse_dx (issue #182) rests on an unknown field.
  - there is no command number, frame time or client tick field; ping is 0 (LAN).
So the measure is the render times: they time the frames directly. The counts / mouse_dx ratio of
experiments/mouse_sensitivity/ (counts_per_dx) is only compared with it. There is no per-sample mouse
timing, so the mouse polling rate cannot be estimated: not attempted.

Fixed before any full run:
  per tick   fps = 64 x (entries - 1) / (last render time - first render time), on sampled ticks (tick % 8
             == 0) with at least 3 entries whose render times strictly increase. 64 = the server tick rate
             of all 14 maps.
  ticks      live phase, player alive (tick tables). Freeze-time ticks of alive players are kept apart, for
             the scene table only.
  scenes     nearby = other alive players within 1,000 units (3D) on that tick; combat = any shot or hurt
             event (any player) within 64 ticks (1 s) before or after. quiet = live, nearby 0, no combat.
             combat = live, combat. other = the remaining live ticks. Smokes are not in the event tables:
             not covered.
  estimate   fps_quiet = 75th percentile of per-tick fps over quiet ticks (scene-robust: busy moments
             only lower the frame rate), if at least 300 quiet ticks; otherwise missing. Also reported:
             median and quartiles over all live ticks, median per scene (at least 100 ticks each), and
             scene_drop = ln(median combat / median quiet).
"""
import numpy as np
import pandas as pd

TICK_RATE = 64
MIN_ENTRIES = 3
NEARBY_UNITS = 1000.0
COMBAT_WINDOW = 64
QUIET_PERCENTILE = 75
MIN_QUIET, MIN_SCENE = 300, 100


def tick_fps(entries: np.ndarray, first: np.ndarray, last: np.ndarray, increasing: np.ndarray) -> np.ndarray:
    """Frames per second of each command (NaN when it has too few or unordered entries)."""
    entries = np.asarray(entries, float)
    span = np.asarray(last, float) - np.asarray(first, float)
    ok = (entries >= MIN_ENTRIES) & np.asarray(increasing, bool) & (span > 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(ok, TICK_RATE * (entries - 1) / span, np.nan)


def nearby(frame: pd.DataFrame) -> np.ndarray:
    """Other alive players within NEARBY_UNITS of each row; frame has tick, x, y, z of alive players."""
    out = np.zeros(len(frame), int)
    xyz = frame[["x", "y", "z"]].to_numpy(float)
    for idx in frame.groupby("tick", sort=False).indices.values():
        p = xyz[idx]
        d = np.sqrt(((p[:, None, :] - p[None, :, :]) ** 2).sum(-1))
        out[idx] = (d < NEARBY_UNITS).sum(axis=1) - 1
    return out


def combat(ticks: np.ndarray, event_ticks: np.ndarray, window: int = COMBAT_WINDOW) -> np.ndarray:
    """Whether a shot or hurt event lies within `window` ticks of each tick."""
    ev = np.sort(np.asarray(event_ticks))
    lo = np.searchsorted(ev, np.asarray(ticks) - window, side="left")
    hi = np.searchsorted(ev, np.asarray(ticks) + window, side="right")
    return hi > lo


def scene(live: np.ndarray, near: np.ndarray, fight: np.ndarray) -> np.ndarray:
    """quiet / combat / other for live ticks, freeze for the rest (alive in freeze time)."""
    return np.where(~live, "freeze", np.where(fight, "combat", np.where(near == 0, "quiet", "other")))


def estimates(fps: np.ndarray, kind: np.ndarray) -> dict:
    """Per player-map estimates from per-tick fps and the scene of each tick (docstring)."""
    fps, kind = np.asarray(fps, float), np.asarray(kind)
    ok = np.isfinite(fps)
    live = ok & (kind != "freeze")
    out = {"ticks_live": int(live.sum())}
    v = fps[live]
    out |= {"fps_median": np.median(v) if len(v) else np.nan,
            "fps_q25": np.quantile(v, 0.25) if len(v) else np.nan,
            "fps_q75": np.quantile(v, 0.75) if len(v) else np.nan}
    for name in ("quiet", "combat", "other", "freeze"):
        s = fps[ok & (kind == name)]
        out[f"ticks_{name}"] = len(s)
        out[f"fps_{name}_median"] = np.median(s) if len(s) >= MIN_SCENE else np.nan
    quiet = fps[ok & (kind == "quiet")]
    out["fps_quiet"] = np.percentile(quiet, QUIET_PERCENTILE) if len(quiet) >= MIN_QUIET else np.nan
    out["scene_drop"] = np.log(out["fps_combat_median"] / out["fps_quiet_median"])
    return out


def r_squared(values: np.ndarray, groups: np.ndarray) -> float:
    """Share of the variance of `values` explained by the group means."""
    v = pd.Series(np.asarray(values, float))
    g = pd.Series(np.asarray(groups))
    keep = v.notna()
    v, g = v[keep], g[keep]
    total = ((v - v.mean()) ** 2).sum()
    within = ((v - v.groupby(g).transform("mean")) ** 2).sum()
    return float(1 - within / total) if total > 0 else np.nan
