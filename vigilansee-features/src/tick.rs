//! The jump, movement and inspect vectors of every player of one map, from the ticks table.
//!
//! A port of `tick_vectors` in `experiments/tick_features/run.py` and the functions of
//! `ml/ticks/features.py` it calls, for the three groups of the best set. Pitch and routes are not
//! in the best set and are not computed.

use crate::numpy::wrap_deg;
use std::collections::BTreeMap;

pub const TICKRATE: f64 = 64.0;
/// `features.FIRST_INSPECT_EDGES_S`.
pub const FIRST_INSPECT_EDGES_S: [f64; 11] =
    [0.0, 1.0, 2.0, 3.0, 5.0, 8.0, 12.0, 20.0, 30.0, 60.0, 120.0];
/// `features.INSPECT_INTERVAL_EDGES_S`.
pub const INSPECT_INTERVAL_EDGES_S: [f64; 11] =
    [0.0, 0.5, 1.0, 2.0, 3.0, 5.0, 8.0, 12.0, 20.0, 40.0, 120.0];
/// `jump_bursts` defaults: presses within 8 ticks group together; sizes 1..16, the last bin open.
pub const JUMP_WINDOW: i64 = 8;
pub const JUMP_MAX_LEN: usize = 16;
/// `features.STILL_SPEED`, `WALK_SPEED` (units per second), `SLIGHT_TURN`, `SHARP_TURN` (deg per tick).
pub const STILL_SPEED: f64 = 20.0;
pub const WALK_SPEED: f64 = 150.0;
pub const SLIGHT_TURN: f64 = 1.0;
pub const SHARP_TURN: f64 = 5.0;
/// 27 movement states: 9 * speed + 3 * turn + direction.
pub const N_STATES: usize = 27;

/// Lengths of the vectors.
pub const INSPECT_LEN: usize = 21;
pub const JUMP_LEN: usize = JUMP_MAX_LEN + 1;
pub const MOVEMENT_LEN: usize = N_STATES * N_STATES;

/// One player's count vectors.
#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct TickVectors {
    /// First-inspect histogram (10), interval histogram (10), rounds without an inspect.
    pub inspect: Vec<i64>,
    /// Scroll-jump group sizes 1..16, then spacebar presses.
    pub jump: Vec<i64>,
    /// 27 x 27 transition counts, row-major.
    pub movement: Vec<i64>,
}

/// The ticks table columns the vectors read, one entry per row.
pub struct TickRows {
    pub steamid: Vec<String>,
    pub tick: Vec<i64>,
    pub round: Vec<i64>,
    pub phase: Vec<String>,
    pub alive: Vec<bool>,
    pub vx: Vec<f64>,
    pub vy: Vec<f64>,
    pub yaw: Vec<f64>,
    pub btn_inspect: Vec<bool>,
    pub btn_jump: Vec<bool>,
    pub btn_scroll_jump: Vec<bool>,
}

/// `features.rising`: true where the flag turns on, the first value included.
fn rising(flag: &[bool]) -> Vec<bool> {
    let mut previous = false;
    flag.iter()
        .map(|&f| {
            let on = f && !previous;
            previous = f;
            on
        })
        .collect()
}

/// `features.histogram` on fixed edges: values clipped to the outer edges, each bin
/// `[edge_i, edge_i+1)`, the last one closed (numpy's rule).
fn histogram(values: &[f64], edges: &[f64]) -> Vec<i64> {
    let bins = edges.len() - 1;
    let mut out = vec![0; bins];
    let (lo, hi) = (edges[0], edges[bins]);
    for &v in values.iter().filter(|v| v.is_finite()) {
        let v = v.clamp(lo, hi);
        let bin = edges[1..bins].iter().take_while(|&&e| e <= v).count();
        out[bin] += 1;
    }
    out
}

/// `features.round_bounds(t)["start"]`: per round, its first freeze tick, else its first tick.
/// Sorted.
fn round_starts(t: &TickRows) -> Vec<i64> {
    let mut first: BTreeMap<i64, i64> = BTreeMap::new();
    let mut freeze: BTreeMap<i64, i64> = BTreeMap::new();
    for i in 0..t.tick.len() {
        let f = first.entry(t.round[i]).or_insert(t.tick[i]);
        *f = (*f).min(t.tick[i]);
        if t.phase[i] == "freeze" {
            let f = freeze.entry(t.round[i]).or_insert(t.tick[i]);
            *f = (*f).min(t.tick[i]);
        }
    }
    let mut starts: Vec<i64> = first
        .iter()
        .map(|(r, &tick)| freeze.get(r).copied().unwrap_or(tick))
        .collect();
    starts.sort_unstable();
    starts
}

/// `features.inspect_rhythm` flattened as `tick_vectors` stores it.
fn inspect_vector(ticks: &[i64], starts: &[i64]) -> Vec<i64> {
    let mut ticks = ticks.to_vec();
    ticks.sort_unstable();
    let mut kept = vec![];
    for t in ticks {
        // searchsorted(starts, t, side="right") - 1
        let r = starts.partition_point(|&s| s <= t);
        if r > 0 {
            kept.push((t, r - 1));
        }
    }
    let mut first = vec![];
    let mut intervals = vec![];
    let mut with_inspect = 0i64;
    for k in 0..kept.len() {
        let (t, r) = kept[k];
        if k == 0 || kept[k - 1].1 != r {
            with_inspect += 1;
            first.push((t - starts[r]) as f64 / TICKRATE);
        } else {
            intervals.push((t - kept[k - 1].0) as f64 / TICKRATE);
        }
    }
    let mut out = histogram(&first, &FIRST_INSPECT_EDGES_S);
    out.extend(histogram(&intervals, &INSPECT_INTERVAL_EDGES_S));
    out.push(starts.len() as i64 - with_inspect);
    out
}

/// `features.press_groups` then the `length_hist` of `jump_bursts`.
fn jump_lengths(ticks: &[i64]) -> Vec<i64> {
    let mut ticks = ticks.to_vec();
    ticks.sort_unstable();
    let mut out = vec![0; JUMP_MAX_LEN];
    let mut i = 0;
    while i < ticks.len() {
        let end = ticks[i] + JUMP_WINDOW;
        let j = ticks.partition_point(|&t| t <= end);
        let size = j - i;
        out[size.clamp(1, JUMP_MAX_LEN) - 1] += 1;
        i = j;
    }
    out
}

/// `features.movement_states` on one player's rows sorted by tick, then the state of each row
/// that does not follow the previous row by exactly one tick set to -1, as in `tick_vectors`. The
/// states are computed before that mask: the row after a gap has no state, but the next row
/// still has one, computed from the row after the gap.
fn movement_states(tick: &[i64], vx: &[f64], vy: &[f64], yaw: &[f64], valid: &[bool]) -> Vec<i64> {
    let n = vx.len();
    let mut state = vec![-1i64; n];
    let mut previous_ok = false;
    for i in 0..n {
        let own = vx[i].is_finite() && vy[i].is_finite() && yaw[i].is_finite() && valid[i];
        let ok = own && previous_ok;
        previous_ok = own;
        if !ok {
            continue;
        }
        let speed = vx[i].hypot(vy[i]);
        let speed_level = if speed < STILL_SPEED {
            0
        } else if speed <= WALK_SPEED {
            1
        } else {
            2
        };
        let turn = wrap_deg(yaw[i] - yaw[i - 1]).abs();
        let turn_level = if turn < SLIGHT_TURN {
            0
        } else if turn < SHARP_TURN {
            1
        } else {
            2
        };
        let rel = wrap_deg(vy[i].atan2(vx[i]).to_degrees() - yaw[i]).abs();
        let direction = if speed_level == 0 || rel <= 45.0 {
            0
        } else if rel >= 135.0 {
            2
        } else {
            1
        };
        state[i] = 9 * speed_level + 3 * turn_level + direction;
    }
    for i in 0..n {
        if i == 0 || tick[i] - tick[i - 1] != 1 {
            state[i] = -1;
        }
    }
    state
}

/// `features.transition_counts`: transitions between consecutive defined states.
fn transition_counts(state: &[i64]) -> Vec<i64> {
    let mut counts = vec![0; MOVEMENT_LEN];
    for w in state.windows(2) {
        if let (Ok(a), Ok(b)) = (usize::try_from(w[0]), usize::try_from(w[1])) {
            counts[a * N_STATES + b] += 1;
        }
    }
    counts
}

/// The vectors of every player of the table, by SteamID text.
pub fn tick_vectors(t: &TickRows) -> BTreeMap<String, TickVectors> {
    let starts = round_starts(t);
    let mut players: BTreeMap<&str, Vec<usize>> = BTreeMap::new();
    for (i, sid) in t.steamid.iter().enumerate() {
        players.entry(sid.as_str()).or_default().push(i);
    }
    let mut out = BTreeMap::new();
    for (sid, mut rows) in players {
        rows.sort_by_key(|&i| t.tick[i]);
        let pick = |col: &[bool]| -> Vec<bool> { rows.iter().map(|&i| col[i]).collect() };
        let floats = |col: &[f64]| -> Vec<f64> { rows.iter().map(|&i| col[i]).collect() };
        let tick: Vec<i64> = rows.iter().map(|&i| t.tick[i]).collect();
        let alive = pick(&t.alive);
        let both = |a: &[bool], b: &[bool]| -> Vec<bool> {
            a.iter().zip(b).map(|(x, y)| *x && *y).collect()
        };
        let inspect_on = rising(&both(&pick(&t.btn_inspect), &alive));
        let inspect_ticks: Vec<i64> = tick
            .iter()
            .zip(&inspect_on)
            .filter(|(_, on)| **on)
            .map(|(t, _)| *t)
            .collect();
        let scroll = both(&pick(&t.btn_scroll_jump), &alive);
        let scroll_ticks: Vec<i64> = tick
            .iter()
            .zip(&scroll)
            .filter(|(_, on)| **on)
            .map(|(t, _)| *t)
            .collect();
        let mut jump = jump_lengths(&scroll_ticks);
        let presses = rising(&both(&pick(&t.btn_jump), &alive));
        jump.push(presses.iter().filter(|p| **p).count() as i64);
        let valid: Vec<bool> = rows
            .iter()
            .map(|&i| t.alive[i] && t.phase[i] == "live")
            .collect();
        let movement = transition_counts(&movement_states(
            &tick,
            &floats(&t.vx),
            &floats(&t.vy),
            &floats(&t.yaw),
            &valid,
        ));
        out.insert(
            sid.to_string(),
            TickVectors {
                inspect: inspect_vector(&inspect_ticks, &starts),
                jump,
                movement,
            },
        );
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Keyne's case: tick 15 missing, ticks 16 to 18 valid. Tick 16 follows a gap and has no
    /// state. Tick 17 has one, computed from 16, so exactly one transition is counted: 17 to 18.
    #[test]
    fn the_first_complete_transition_after_a_gap_is_counted() {
        let tick = [13, 14, 16, 17, 18];
        let valid = [false, true, true, true, true]; // 13 is freeze time
        let vx = [250.0; 5];
        let vy = [0.0; 5];
        let yaw = [0.0, 0.0, 0.0, 30.0, 30.0];
        let state = movement_states(&tick, &vx, &vy, &yaw, &valid);
        assert_eq!(state[..3], [-1, -1, -1]);
        // 17: running (2), sharp turn (30 deg from 16: 2), forward (0). 18: running, no turn.
        assert_eq!(state[3..], [9 * 2 + 3 * 2, 9 * 2]);
        let counts = transition_counts(&state);
        assert_eq!(counts.iter().sum::<i64>(), 1);
        assert_eq!(counts[state[3] as usize * N_STATES + state[4] as usize], 1);
    }

    #[test]
    fn histogram_clips_and_closes_the_last_bin() {
        let edges = [0.0, 1.0, 2.0];
        assert_eq!(
            histogram(&[-5.0, 0.5, 1.0, 2.0, 9.0, f64::NAN], &edges),
            vec![2, 3]
        );
    }

    #[test]
    fn jump_groups_are_greedy() {
        // 0..8 is one group of 3 (0, 4, 8), 20 alone; 17 groups of one would fill bin 1.
        let h = jump_lengths(&[8, 0, 4, 20]);
        assert_eq!((h[0], h[2]), (1, 1));
        // A press every tick: each group spans 9 ticks, so 40 presses give 9, 9, 9, 9, 4.
        let long: Vec<i64> = (0..40).collect();
        let h = jump_lengths(&long);
        assert_eq!((h[8], h[3]), (4, 1));
    }

    #[test]
    fn inspect_rhythm_counts_first_and_intervals() {
        let starts = [100, 1000];
        // 64 ticks after the first start, then 32 later; nothing in the second round; one before.
        let v = inspect_vector(&[50, 164, 196], &starts);
        assert_eq!(v[1], 1); // first inspect after 1 s lands in [1, 2)
        assert_eq!(v[10 + 1], 1); // 0.5 s interval lands in [0.5, 1)
        assert_eq!(v[20], 1); // one round of two without an inspect
    }
}
