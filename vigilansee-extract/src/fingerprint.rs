//! The habits and buy vectors of one demo, from the same demoparser parse as the tables.
//!
//! A port of `experiments/tick_features/fingerprints.py` with command buttons on, as the full-dataset
//! research ran it: `ml/common.py` (`Demo.state`, `rising`), `ml/vectors/habits.py`,
//! `ml/vectors/buy.py` and the roster of `fingerprints.py`. These vectors need inputs the three
//! tables do not keep (the `ducking` transition, the `item_pickup` event, the freeze flag outside
//! the match), so they are a separate product of the parse and never touch the tables.
//!
//! The pandas behaviour that changes values is reproduced: a button mask read through float64 when
//! its column holds a null, means with Kahan summation (pandas' `group_mean`), medians of the
//! non-null values, and players ordered by their SteamID as text.

use crate::error::ExtractError;
use crate::frame::Col;
use crate::parse::{RawTicks, event_column};
use parser::second_pass::game_events::GameEvent;
use std::collections::{BTreeMap, BTreeSet, HashMap};

/// `habits.extract` columns, in its order.
pub const HABITS: [&str; 12] = [
    "reload_per_min",
    "inspect_per_min",
    "use_per_min",
    "jumps_per_min",
    "crouch_per_min",
    "switch_per_min",
    "walk_frac",
    "back_frac",
    "strafe_only_frac",
    "w_plus_strafe_frac",
    "knife_out_frac",
    "clip_at_reload",
];

/// `buy.extract` columns: the rank groups in pandas' sorted column order, then the two speeds.
pub const BUY: [&str; 8] = [
    "rank_armor",
    "rank_defuser",
    "rank_fire",
    "rank_flash",
    "rank_he",
    "rank_smoke",
    "first_delay_s",
    "gap_s",
];

/// Props the fingerprint needs on top of the tables' request.
pub const EXTRA_PROPS: [&str; 1] = ["ducking"];
/// The event the buy vector reads. It is not part of the tables.
pub const PICKUP: &str = "item_pickup";

const TICKRATE: f64 = 64.0;
/// `fingerprints.SAMPLE_EVERY`: ticks between two roster samples.
const SAMPLE_EVERY: usize = 64;
const HELD: &str = "usercmd_buttonstate_1";
/// `common.KEYS` with their bit in the command mask (`command_buttons.BITS`).
const KEYS: [(&str, u32); 7] = [
    ("FORWARD", 3),
    ("BACK", 4),
    ("LEFT", 9),
    ("RIGHT", 10),
    ("RELOAD", 13),
    ("INSPECT", 35),
    ("USE", 5),
];
const KNIVES: [&str; 4] = ["Knife", "Bayonet", "Karambit", "Daggers"];
const RIFLES_30: [&str; 2] = ["AK-47", "M4A4"];
const SPAWN_ITEMS: [&str; 6] = ["knife", "knife_t", "glock", "hkp2000", "usp_silencer", "c4"];

/// `buy.GROUPS`: item -> index of its rank column in `BUY`.
fn group_of(item: &str) -> Option<usize> {
    Some(match item {
        "vest" | "vesthelm" => 0,
        "defuser" => 1,
        "molotov" | "incgrenade" => 2,
        "flashbang" => 3,
        "hegrenade" => 4,
        "smokegrenade" => 5,
        _ => return None,
    })
}

/// One player of the roster.
#[derive(Debug, Clone, PartialEq)]
pub struct PlayerFingerprint {
    /// SteamID64 as text. It stays in the data folder; the product hashes it before storing.
    pub steamid: String,
    pub name: Option<String>,
    pub team: Option<String>,
    /// Values in `HABITS` order, `None` where pandas gives NaN.
    pub habits: [Option<f64>; 12],
    /// Values in `BUY` order, `None` where pandas gives NaN.
    pub buy: [Option<f64>; 8],
}

/// Every roster player of one demo, ordered by SteamID as text (pandas' index order).
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Fingerprint {
    pub players: Vec<PlayerFingerprint>,
}

fn schema_err(msg: impl Into<String>) -> ExtractError {
    ExtractError::Schema(msg.into())
}

/// `Demo.state()` with command buttons: rows outside warmup, grouped by player, sorted by tick.
struct State<'a> {
    raw: &'a RawTicks,
    tick: Vec<i64>,
    steamid: Vec<String>,
    /// Per player (SteamID text order): raw row indices sorted by tick.
    players: BTreeMap<String, Vec<usize>>,
    /// The seven keys per raw row, command bit where the command is present, named flag otherwise.
    keys: HashMap<&'static str, Vec<bool>>,
}

impl<'a> State<'a> {
    fn new(raw: &'a RawTicks) -> Result<Self, ExtractError> {
        let tick_col = raw.col("tick")?;
        let tick = (0..raw.len)
            .map(|i| {
                tick_col
                    .number(i)
                    .map(|x| x as i64)
                    .ok_or_else(|| schema_err("a tick row without a tick"))
            })
            .collect::<Result<Vec<_>, _>>()?;
        let sid_col = raw.col("steamid")?;
        let steamid = (0..raw.len)
            .map(|i| match sid_col {
                Col::U64(v) => v
                    .get(i)
                    .copied()
                    .flatten()
                    .map(|x| x.to_string())
                    .ok_or_else(|| schema_err("a tick row without a steamid")),
                _ => Err(schema_err("steamid is not an unsigned 64-bit column")),
            })
            .collect::<Result<Vec<_>, _>>()?;
        let warmup = raw.col("is_warmup_period")?;
        let mut players: BTreeMap<String, Vec<usize>> = BTreeMap::new();
        for i in (0..raw.len).filter(|&i| !warmup.flag(i)) {
            players.entry(steamid[i].clone()).or_default().push(i);
        }
        for rows in players.values_mut() {
            rows.sort_by_key(|&i| tick[i]);
        }
        let command = raw.cols.get(HELD).map(|c| (c, c.u64_mask()));
        let mut keys = HashMap::new();
        for (name, bit) in KEYS {
            let named = raw.col(name)?;
            let values = (0..raw.len)
                .map(|i| match &command {
                    Some((col, mask)) if !col.is_null(i) => mask[i] & (1u64 << bit) != 0,
                    _ => named.flag(i),
                })
                .collect();
            keys.insert(name, values);
        }
        Ok(Self {
            raw,
            tick,
            steamid,
            players,
            keys,
        })
    }

    fn flag(&self, name: &str, i: usize) -> Result<bool, ExtractError> {
        match self.keys.get(name) {
            Some(values) => Ok(values[i]),
            None => Ok(self.raw.col(name)?.flag(i)),
        }
    }

    /// One flag over a player's rows.
    fn flags(&self, name: &str, rows: &[usize]) -> Result<Vec<bool>, ExtractError> {
        rows.iter().map(|&i| self.flag(name, i)).collect()
    }
}

/// `common.rising` on one player's rows: true where the flag turns on, the first row included.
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

/// `fillna("")` of the active weapon name.
fn weapon(col: &Col, i: usize) -> &str {
    match col {
        Col::Str(s) => s.get(i).unwrap_or(""),
        _ => "",
    }
}

/// pandas' `group_mean` for one group: Kahan-compensated sum over the values in order, divided by
/// their count. `None` for no value.
fn kahan_mean(values: impl IntoIterator<Item = f64>) -> Option<f64> {
    let (mut sum, mut comp, mut n) = (0.0f64, 0.0f64, 0usize);
    for v in values {
        n += 1;
        let y = v - comp;
        let t = sum + y;
        comp = t - sum - y;
        if comp.is_nan() {
            comp = 0.0;
        }
        sum = t;
    }
    (n > 0).then(|| sum / n as f64)
}

/// Median of the values (the mean of the two middle ones for an even count), `None` for none.
fn median(mut values: Vec<f64>) -> Option<f64> {
    if values.is_empty() {
        return None;
    }
    values.sort_by(f64::total_cmp);
    let n = values.len();
    Some(if n % 2 == 1 {
        values[n / 2]
    } else {
        (values[n / 2 - 1] + values[n / 2]) / 2.0
    })
}

/// `habits.extract` for one player's rows (outside warmup, sorted by tick).
fn habits(state: &State, rows: &[usize]) -> Result<[Option<f64>; 12], ExtractError> {
    let raw = state.raw;
    let alive = state.flags("is_alive", rows)?;
    let freeze = state.flags("is_freeze_period", rows)?;
    let play: Vec<bool> = alive.iter().zip(&freeze).map(|(a, f)| *a && !*f).collect();
    let n_play = play.iter().filter(|p| **p).count();
    let weapon_col = raw.col("active_weapon_name")?;
    let names: Vec<&str> = rows.iter().map(|&i| weapon(weapon_col, i)).collect();
    let switch: Vec<bool> = (0..rows.len())
        .map(|k| k > 0 && names[k] != names[k - 1])
        .collect();
    let mut out = [None; 12];
    // action_rates: rising edges on playing ticks per minute alive.
    if n_play > 0 {
        let minutes = n_play as f64 / TICKRATE / 60.0;
        let edges = [
            rising(&state.flags("RELOAD", rows)?),
            rising(&state.flags("INSPECT", rows)?),
            rising(&state.flags("USE", rows)?),
            rising(&state.flags("is_airborne", rows)?),
            rising(&state.flags("ducking", rows)?),
            switch,
        ];
        for (slot, edge) in edges.iter().enumerate() {
            let count = edge.iter().zip(&play).filter(|(e, p)| **e && **p).count();
            out[slot] = Some(count as f64 / minutes);
        }
    }
    // movement_style: shares over the playing ticks where a movement key is held.
    let mut moving = vec![];
    for (k, &i) in rows.iter().enumerate() {
        if !play[k] {
            continue;
        }
        let key = |name| state.flag(name, i);
        let (w, s, a, d) = (key("FORWARD")?, key("BACK")?, key("LEFT")?, key("RIGHT")?);
        if w || s || a || d {
            let strafe = a || d;
            let walking = raw.col("is_walking")?.flag(i);
            moving.push([walking, s, strafe && !w && !s, w && strafe]);
        }
    }
    for (slot, column) in (6..10).zip(0..4) {
        out[slot] = kahan_mean(moving.iter().map(|m| f64::from(u8::from(m[column]))));
    }
    out[10] = kahan_mean(rows.iter().zip(&play).filter(|(_, p)| **p).map(|(&i, _)| {
        let name = weapon(weapon_col, i);
        f64::from(u8::from(KNIVES.iter().any(|k| name.contains(k))))
    }));
    // reload_habit: ammo at each reload of a 30-round rifle, over every row outside warmup.
    let ammo = raw.col("active_weapon_ammo")?;
    let reload = rising(&state.flags("RELOAD", rows)?);
    let clips: Vec<f64> = rows
        .iter()
        .zip(&reload)
        .filter(|&(&i, &r)| r && RIFLES_30.contains(&weapon(weapon_col, i)))
        .filter_map(|(&i, _)| ammo.number(i))
        .collect();
    out[11] = median(clips);
    Ok(out)
}

/// One purchase: `buy.purchases` row.
struct Purchase {
    steamid: String,
    item: String,
    tick: i64,
    round: i64,
}

/// `buy.extract` for every player, by SteamID text.
fn buys(
    state: &State,
    pickups: &[GameEvent],
) -> Result<BTreeMap<String, [Option<f64>; 8]>, ExtractError> {
    let rounds = state.raw.col("total_rounds_played")?;
    let freeze_col = state.raw.col("is_freeze_period")?;
    // Freeze rows outside warmup: round per (steamid, tick), and the first freeze tick per round.
    let mut freeze_round: HashMap<(&str, i64), i64> = HashMap::new();
    let mut freeze_start: BTreeMap<i64, i64> = BTreeMap::new();
    for rows in state.players.values() {
        for &i in rows {
            if !freeze_col.flag(i) {
                continue;
            }
            let round = rounds
                .number(i)
                .map(|x| x as i64)
                .ok_or_else(|| schema_err("a freeze row without total_rounds_played"))?;
            freeze_round.insert((state.steamid[i].as_str(), state.tick[i]), round);
            let start = freeze_start.entry(round).or_insert(state.tick[i]);
            *start = (*start).min(state.tick[i]);
        }
    }
    let mut bought = vec![];
    if !pickups.is_empty() {
        let item = event_column(pickups, "item");
        let user = event_column(pickups, "user_steamid");
        let tick = event_column(pickups, "tick");
        let (Some(item), Some(user), Some(tick)) = (item, user, tick) else {
            return Err(schema_err("item_pickup without item, user_steamid or tick"));
        };
        for i in 0..pickups.len() {
            // A null item is kept: it counts in the round's purchases but in no rank group.
            let name = match &item {
                Col::Str(s) => s.get(i).unwrap_or("").to_string(),
                _ => String::new(),
            };
            if SPAWN_ITEMS.contains(&name.as_str()) || user.is_null(i) {
                continue;
            }
            let steamid = user.pandas_str(i);
            let Some(t) = tick.number(i).map(|x| x as i64) else {
                continue;
            };
            if let Some(&round) = freeze_round.get(&(steamid.as_str(), t)) {
                bought.push(Purchase {
                    steamid,
                    item: name,
                    tick: t,
                    round,
                });
            }
        }
    }
    // Rank of each purchase in its (player, round): cumcount / size.
    let mut size: HashMap<(&str, i64), usize> = HashMap::new();
    for b in &bought {
        *size.entry((b.steamid.as_str(), b.round)).or_default() += 1;
    }
    let mut seen: HashMap<(&str, i64), usize> = HashMap::new();
    let mut ranks: BTreeMap<&str, [Vec<f64>; 6]> = BTreeMap::new();
    let mut first: BTreeMap<(&str, i64), i64> = BTreeMap::new();
    let mut last: HashMap<(&str, i64), i64> = HashMap::new();
    let mut gaps: BTreeMap<&str, Vec<f64>> = BTreeMap::new();
    for b in &bought {
        let key = (b.steamid.as_str(), b.round);
        let k = seen.entry(key).or_default();
        let rank = *k as f64 / size[&key] as f64;
        *k += 1;
        if let Some(g) = group_of(&b.item) {
            ranks.entry(key.0).or_default()[g].push(rank);
        }
        let f = first.entry(key).or_insert(b.tick);
        *f = (*f).min(b.tick);
        if let Some(previous) = last.insert(key, b.tick) {
            gaps.entry(key.0)
                .or_default()
                .push((b.tick - previous) as f64 / TICKRATE);
        }
    }
    let mut delays: BTreeMap<&str, Vec<f64>> = BTreeMap::new();
    for ((steamid, round), tick) in &first {
        if let Some(start) = freeze_start.get(round) {
            delays
                .entry(steamid)
                .or_default()
                .push((tick - start) as f64 / TICKRATE);
        }
    }
    let mut out: BTreeMap<String, [Option<f64>; 8]> = BTreeMap::new();
    for (steamid, groups) in &ranks {
        let row = out.entry(steamid.to_string()).or_insert([None; 8]);
        for (g, values) in groups.iter().enumerate() {
            row[g] = kahan_mean(values.iter().copied());
        }
    }
    for (steamid, values) in delays {
        out.entry(steamid.to_string()).or_insert([None; 8])[6] = median(values);
    }
    for (steamid, values) in gaps {
        out.entry(steamid.to_string()).or_insert([None; 8])[7] = median(values);
    }
    Ok(out)
}

/// One roster player: SteamID text, name, team.
type RosterEntry = (String, Option<String>, Option<String>);

/// `fingerprints.roster`: players alive at least once, with name and team at their last
/// team 2 / 3 sample (the last non-null value of each, as `groupby().last()` takes it).
fn roster(state: &State) -> Result<Vec<RosterEntry>, ExtractError> {
    let raw = state.raw;
    let alive_col = raw.col("is_alive")?;
    let alive: BTreeSet<&str> = state
        .players
        .iter()
        .filter(|(_, rows)| rows.iter().any(|&i| alive_col.flag(i)))
        .map(|(sid, _)| sid.as_str())
        .collect();
    let ticks: BTreeSet<i64> = state
        .players
        .values()
        .flat_map(|rows| rows.iter().map(|&i| state.tick[i]))
        .collect();
    let ticks: Vec<i64> = ticks.into_iter().collect();
    let mut sampled: BTreeSet<i64> = ticks.iter().step_by(SAMPLE_EVERY).copied().collect();
    if let Some(&last) = ticks.last() {
        sampled.insert(last);
    }
    let team = raw.col("team_num")?;
    let name = raw.col("name")?;
    let clan = raw.col("team_clan_name")?;
    let text = |col: &Col, i: usize| match col {
        Col::Str(s) => s.get(i).map(str::to_string),
        _ => None,
    };
    // Every raw row at a sampled tick (the Python parse at those ticks does not drop warmup).
    let mut rows: Vec<usize> = (0..raw.len)
        .filter(|&i| sampled.contains(&state.tick[i]))
        .filter(|&i| matches!(team.number(i), Some(t) if t == 2.0 || t == 3.0))
        .filter(|&i| alive.contains(state.steamid[i].as_str()))
        .collect();
    rows.sort_by_key(|&i| state.tick[i]);
    let mut out: BTreeMap<&str, (Option<String>, Option<String>)> = BTreeMap::new();
    for i in rows {
        let entry = out.entry(state.steamid[i].as_str()).or_default();
        if let Some(n) = text(name, i) {
            entry.0 = Some(n);
        }
        if let Some(c) = text(clan, i) {
            entry.1 = Some(c);
        }
    }
    Ok(out
        .into_iter()
        .map(|(sid, (n, c))| (sid.to_string(), n, c))
        .collect())
}

/// The habits and buy vectors of every roster player of one parse.
pub fn fingerprint(raw: &RawTicks, pickups: &[GameEvent]) -> Result<Fingerprint, ExtractError> {
    let state = State::new(raw)?;
    let buy = buys(&state, pickups)?;
    let mut players = vec![];
    for (steamid, name, team) in roster(&state)? {
        let habits = match state.players.get(&steamid) {
            Some(rows) => habits(&state, rows)?,
            None => [None; 12],
        };
        players.push(PlayerFingerprint {
            buy: buy.get(&steamid).copied().unwrap_or([None; 8]),
            steamid,
            name,
            team,
            habits,
        });
    }
    Ok(Fingerprint { players })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rising_counts_the_first_row() {
        assert_eq!(
            rising(&[true, true, false, true]),
            vec![true, false, false, true]
        );
    }

    #[test]
    fn medians_and_means() {
        assert_eq!(median(vec![3.0, 1.0, 2.0, 10.0]), Some(2.5));
        assert_eq!(median(vec![]), None);
        assert_eq!(kahan_mean([0.25, 0.5]), Some(0.375));
        assert_eq!(kahan_mean([]), None);
    }

    #[test]
    fn buy_groups_follow_the_python_table() {
        assert_eq!(group_of("vesthelm"), Some(0));
        assert_eq!(group_of("incgrenade"), Some(2));
        assert_eq!(group_of("ak47"), None);
    }
}
