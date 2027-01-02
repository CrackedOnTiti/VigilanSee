"""Mouse sensitivity from raw mouse input and view angles: tick selection and the per-count step.

What is measured. With raw input and no acceleration, one mouse count turns the view by exactly
sensitivity x m_yaw degrees (sensitivity x m_pitch vertically; both 0.022 by default). So every yaw change
between two ticks is a whole number of that step. The step is the setting `sensitivity x m_yaw`. Mouse DPI
is not in it and cannot be recovered: two players with the same eDPI (DPI x sensitivity) but different DPI
have different steps.

Why the step and not yaw change / mouse_dx. Checked before the choices below were fixed, on a 6,000-tick
slice of one development map (iem-rio, mouz-vs-aurora-m1-dust2), mechanics only: usercmd_mouse_dx of tick
t goes with the yaw change from t-1 to t (correlation about -0.95; moving the mouse right lowers yaw), and
the yaw changes of each player are whole multiples of one step, the same on pitch. But mouse_dx holds only
part of the counts of the tick (about 1/2.5 to 1/7), probably the last client frame. So the literal ratio
yaw change / mouse_dx is the step times the number of frames per tick: a mix of the setting and the frame
rate. It is reported (`naive_ratio`), not used. The mouse fields select the ticks where the view moved
because of the mouse and give the sign check.

Sampling rules, including the missing-input and neighbour checks added after #184:
  ticks        require t-1, t and t+1 to be consecutive in the same round, with btn_attack false on
               all three. Check t+1 for the late FIRE flag on patches 14141 and 14160. At t-1 and t
               the player must be alive and in the live phase. For the unscoped estimate, both ticks
               must also be unscoped.
  yaw sample   d = yaw(t) - yaw(t-1) wrapped to (-180, 180]. Require mouse_dx present and nonzero,
               d != 0 and |d| <= 2.
  pitch sample d = pitch(t) - pitch(t-1). Require mouse_dy present and nonzero, d != 0, |d| <= 2
               and |pitch| < 88 at t-1 and t (away from the clamp at 89).
  step         the comb score S(q) = mean cos(2 pi d / q) is 1 when every d is a multiple of q, and also at
               every divisor of the true step (q/2, q/3...), while multiples (2q) score about 0. Grid: 4,000
               log-spaced values from 0.003 to 0.3 degrees. Among the local maxima with S >= 0.9 x max S,
               take the largest q, then refine on 401 points within +-0.2% of it (argmax of S).
               With no qualifying peak, leave the step and lattice share unavailable.
  quality      lattice share = share of samples within 0.15 count of a whole multiple of the step. A
               player-map with a lattice share below 0.8 is flagged (not constant: acceleration, or
               something else moving the view).
  minimum      200 samples for a yaw or pitch estimate, 100 for a scoped one; otherwise missing.
  split half   the step estimated again on odd and on even rounds separately (if each has 50 samples), to
               show the spread within one map.
  scoped       is_scoped on t-1 and t, zoom_lvl 1 on both (first zoom), weapon AWP or SSG 08 (both zoom to
               the same field of view at the first level). Other scoped ticks (AUG, SG 553, second zoom) are
               only counted: their field of view differs. scoped ratio = scoped step / unscoped step, which
               is zoom_sensitivity_ratio times the field-of-view factor of the first zoom.
"""
import numpy as np
import pandas as pd

GRID = np.exp(np.linspace(np.log(0.003), np.log(0.3), 4000))
MAX_STEP = 2.0  # degrees: largest change kept as a sample
PITCH_CLAMP = 88.0
NEAR = 0.9  # local maxima scoring at least this share of the best are candidates
LATTICE_TOL, LATTICE_OK = 0.15, 0.8
MIN_SAMPLES, MIN_SCOPED, MIN_HALF = 200, 100, 50
SNIPERS = ("AWP", "SSG 08")
M_YAW = 0.022


def wrap(angle: np.ndarray) -> np.ndarray:
    """Angle difference wrapped to (-180, 180]."""
    return -((180.0 - angle) % 360.0 - 180.0)


def _ordered_mean(rows: np.ndarray, index: np.ndarray) -> np.ndarray:
    """Restore sample order. A weighted sum can move the peak when two scores are nearly tied."""
    width = rows.shape[1]
    total = np.zeros(width)
    if width > 512:
        for i in index:
            total += rows[i]
    else:
        # On narrow grids, amortise Python loop overhead with a 512 KiB buffer.
        # Carry the previous total as row zero, so each sum continues where the last one stopped.
        batch = min(len(index), 65_536 // width)
        buf = np.empty((batch + 1, width))
        for start in range(0, len(index), batch):
            ids = index[start:start + batch]
            buf[0] = total
            np.take(rows, ids, axis=0, out=buf[1:len(ids) + 1], mode="clip")
            np.sum(buf[:len(ids) + 1], axis=0, out=total)
    return total / len(index)


def comb(d: np.ndarray, grid: np.ndarray) -> np.ndarray:
    """S(q) for every q of the grid."""
    if (d.ndim == grid.ndim == 1 and len(grid) in (len(GRID), 401)
            and d.dtype == grid.dtype == np.float64 and grid.flags.c_contiguous
            and len(d) >= MIN_HALF and np.isfinite(d).all()):
        values, index = np.unique(d, return_inverse=True)
        dense = len(values) > 0.8 * len(d)
        if dense:
            values = d
        # Keep the cosine table near 32 MB. Balance blocks to avoid a single-column tail,
        # which could trigger a different reduction order in NumPy.
        parts = (len(values) * len(grid) + 3_999_999) // 4_000_000
        if (len(grid) + parts - 1) // parts >= 64:
            score = np.empty_like(grid)
            for i in range(parts):
                block = slice(i * len(grid) // parts, (i + 1) * len(grid) // parts)
                rows = 2 * np.pi * values[:, None] / grid[None, block]
                np.cos(rows, out=rows)
                score[block] = rows.mean(axis=0) if dense else _ordered_mean(rows, index)
                del rows
            return score
    return np.cos(2 * np.pi * d[:, None] / grid[None, :]).mean(axis=0)


def step(d: np.ndarray) -> float:
    """Per-count step of a set of angle changes (docstring), NaN if no peak qualifies."""
    d = np.asarray(d, float)
    if len(d) == 0:
        return np.nan
    s = comb(d, GRID)
    peak = np.r_[False, (s[1:-1] >= s[:-2]) & (s[1:-1] >= s[2:]), False]
    candidates = np.flatnonzero(peak & (s >= NEAR * s.max()))
    if not len(candidates):
        return np.nan
    q = GRID[candidates[-1]]
    fine = np.linspace(q * 0.998, q * 1.002, 401)
    return float(fine[np.argmax(comb(d, fine))])


def lattice_share(d: np.ndarray, q: float) -> float:
    """Share of the changes within LATTICE_TOL count of a whole multiple of q."""
    counts = np.asarray(d, float) / q
    return float(np.mean(np.abs(counts - np.round(counts)) <= LATTICE_TOL)) if len(counts) else np.nan


def samples(t: pd.DataFrame) -> pd.DataFrame:
    """One row per counted tick of one player on one map: yaw and pitch change, mouse input, scope state.
    `t` has the columns tick, round, phase, alive, btn_attack, weapon, pitch, yaw, mouse_dx, mouse_dy,
    is_scoped, zoom_lvl, sorted by tick."""
    t = t.reset_index(drop=True)
    prev, nxt = t.shift(1), t.shift(-1)
    attack = t["btn_attack"].astype(bool)
    next_tick = (nxt["tick"] == t["tick"] + 1) & (nxt["round"] == t["round"])
    firing = (attack | prev["btn_attack"].fillna(False).astype(bool)
              | nxt["btn_attack"].fillna(False).astype(bool))
    base = (next_tick & (t["tick"] - prev["tick"] == 1) & (t["round"] == prev["round"])
            & (t["phase"] == "live") & (prev["phase"] == "live")
            & t["alive"].astype(bool) & prev["alive"].fillna(False).astype(bool) & ~firing)
    scoped_now = t["is_scoped"].fillna(False).astype(bool)
    scoped_prev = prev["is_scoped"].fillna(False).astype(bool)
    out = pd.DataFrame({
        "tick": t["tick"], "round": t["round"], "d_yaw": wrap(t["yaw"] - prev["yaw"]),
        "d_pitch": t["pitch"] - prev["pitch"],
        "dx": t["mouse_dx"], "dy": t["mouse_dy"],
        "pitch_ok": (t["pitch"].abs() < PITCH_CLAMP) & (prev["pitch"].abs() < PITCH_CLAMP),
        "unscoped": ~scoped_now & ~scoped_prev,
        "sniper_zoom1": (scoped_now & scoped_prev & (t["zoom_lvl"] == 1) & (prev["zoom_lvl"] == 1)
                         & t["weapon"].isin(SNIPERS)),
        "other_scoped": scoped_now & scoped_prev,
    })
    out["other_scoped"] &= ~out["sniper_zoom1"]
    return out[base.to_numpy()]


def yaw_rows(s: pd.DataFrame) -> pd.Series:
    return s["dx"].notna() & (s["dx"] != 0) & (s["d_yaw"] != 0) & (s["d_yaw"].abs() <= MAX_STEP)


def pitch_rows(s: pd.DataFrame) -> pd.Series:
    return (s["dy"].notna() & (s["dy"] != 0) & (s["d_pitch"] != 0)
            & (s["d_pitch"].abs() <= MAX_STEP) & s["pitch_ok"])


def _estimate(d: np.ndarray, minimum: int) -> tuple[float, int, float]:
    if len(d) < minimum:
        return np.nan, len(d), np.nan
    q = step(d)
    return q, len(d), lattice_share(d, q) if np.isfinite(q) else np.nan


def estimates(s: pd.DataFrame) -> dict:
    """Every estimate of one player-map from its samples (docstring)."""
    yaw = s[yaw_rows(s) & s["unscoped"]]
    q, n, share = _estimate(yaw["d_yaw"].to_numpy(), MIN_SAMPLES)
    halves = [yaw.loc[yaw["round"] % 2 == k, "d_yaw"].to_numpy() for k in (1, 0)]
    q_odd, q_even = (step(h) if np.isfinite(q) and len(h) >= MIN_HALF else np.nan for h in halves)
    pitch = s[pitch_rows(s) & s["unscoped"]]
    qp, n_p, share_p = _estimate(pitch["d_pitch"].to_numpy(), MIN_SAMPLES)
    scoped = s[yaw_rows(s) & s["sniper_zoom1"]]
    qs, n_s, share_s = _estimate(scoped["d_yaw"].to_numpy(), MIN_SCOPED)
    ratio = -yaw["d_yaw"] / yaw["dx"]
    with np.errstate(invalid="ignore", divide="ignore"):
        counts_per_dx = (-yaw["d_yaw"] / q / yaw["dx"]) if np.isfinite(q) else pd.Series(dtype=float)
    return {
        "step_yaw": q, "samples_yaw": n, "lattice_yaw": share, "sensitivity": q / M_YAW,
        "flag_not_constant": bool(np.isfinite(share) and share < LATTICE_OK),
        "step_yaw_odd_rounds": q_odd, "step_yaw_even_rounds": q_even,
        "step_pitch": qp, "samples_pitch": n_p, "lattice_pitch": share_p,
        "sign_yaw": float(np.mean(np.sign(yaw["d_yaw"]) == -np.sign(yaw["dx"]))) if n else np.nan,
        "sign_pitch": float(np.mean(np.sign(pitch["d_pitch"]) == np.sign(pitch["dy"]))) if n_p else np.nan,
        "naive_ratio": float(ratio.median()) if n else np.nan,
        "naive_ratio_q25": float(ratio.quantile(0.25)) if n else np.nan,
        "naive_ratio_q75": float(ratio.quantile(0.75)) if n else np.nan,
        "counts_per_dx": float(counts_per_dx.median()) if len(counts_per_dx) else np.nan,
        "step_scoped": qs, "samples_scoped": n_s, "lattice_scoped": share_s,
        "scoped_ratio": qs / q if np.isfinite(q) else np.nan,
        "other_scoped_samples": int((yaw_rows(s) & s["other_scoped"]).sum()),
    }
