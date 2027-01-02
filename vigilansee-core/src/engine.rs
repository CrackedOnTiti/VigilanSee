//! The scoring engine: scores each player of a stored demo against a profile of their earlier maps.
//!
//! For each player of the demo:
//!
//! 1. The profile is the player's `k` most recent maps stored before this demo, with `k` the
//!    reference's profile size. With fewer than `k` earlier maps there is no score, never a default.
//! 2. Each profile map gives the raw group distances to this map
//!    ([`vigilansee_features::group_distances`]), standardised by the reference's scales and
//!    averaged over the groups present ([`Standardiser::distance`]).
//! 3. The profile distance is the mean of the `k` map distances ([`ProfileDistance`]).
//! 4. The typicality `t` counts the reference's genuine profile distances strictly smaller
//!    ([`ProfileReference::typicality`]). The product shows `1 - t`; `t` above the cut-off is
//!    flagged.
//!
//! The same stored data and reference always give the same bits: profiles are chosen by storage
//! order, and every sum runs in a fixed order.

use crate::score::{
    BEST_SET, GroupDistances, GroupScale, ProfileDistance, ProfileReference, Reference, ScoreError,
    Spread, Standardiser,
};
use serde::Deserialize;
use std::fmt;
use std::path::Path;
use vigilansee_features::distance::{Baseline, CheckedBaseline};
use vigilansee_features::group_distances;
use vigilansee_store::{DemoHash, Outcome, ScoreRecord, Storage, StoreError};

/// The reference file format this engine reads.
pub const REFERENCE_FORMAT: u32 = 1;

/// Why a demo could not be scored.
#[derive(Debug)]
pub enum EngineError {
    /// The reference file cannot be read or is not a valid reference.
    Reference(String),
    Store(StoreError),
    Score(ScoreError),
    /// The demo is not in the store.
    NotStored(DemoHash),
}

impl fmt::Display for EngineError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Reference(m) => write!(f, "scoring reference: {m}"),
            Self::Store(e) => write!(f, "{e}"),
            Self::Score(e) => write!(f, "score: {e}"),
            Self::NotStored(d) => write!(f, "demo {d} is not stored"),
        }
    }
}

impl std::error::Error for EngineError {}

impl From<StoreError> for EngineError {
    fn from(e: StoreError) -> Self {
        Self::Store(e)
    }
}

impl From<ScoreError> for EngineError {
    fn from(e: ScoreError) -> Self {
        Self::Score(e)
    }
}

#[derive(Deserialize)]
struct Scale {
    mean: f64,
    std: f64,
}

#[derive(Deserialize)]
struct Scales {
    habits_buy: Scale,
    jump: Scale,
    movement: Scale,
    inspect: Scale,
}

#[derive(Deserialize)]
struct Profile {
    k: usize,
    variant: String,
    genuine: Vec<f64>,
}

#[derive(Deserialize)]
struct ReferenceFile {
    format: u32,
    version: String,
    baseline: Baseline,
    scales: Scales,
    profile: Profile,
    flag_cut: f64,
}

/// Everything the engine needs that was fitted offline on other players: the habits,buy baseline,
/// the group scales, the genuine profile distances and the flag cut-off. Built by
/// `vigilansee-core/reference/build.py`.
#[derive(Debug, Clone)]
pub struct ScoringReference {
    version: String,
    baseline: CheckedBaseline,
    standardiser: Standardiser,
    profile: ProfileReference,
    flag_cut: f64,
}

impl ScoringReference {
    /// Read a reference file. Any problem is an error: the caller refuses to score.
    pub fn load(path: &Path) -> Result<Self, EngineError> {
        let text = std::fs::read_to_string(path)
            .map_err(|e| EngineError::Reference(format!("{}: {e}", path.display())))?;
        Self::from_json(&text)
    }

    pub fn from_json(text: &str) -> Result<Self, EngineError> {
        let file: ReferenceFile =
            serde_json::from_str(text).map_err(|e| EngineError::Reference(e.to_string()))?;
        if file.format != REFERENCE_FORMAT {
            return Err(EngineError::Reference(format!(
                "format {}, expected {REFERENCE_FORMAT}",
                file.format
            )));
        }
        if file.profile.variant != "all" {
            return Err(EngineError::Reference(format!(
                "profile variant {:?}, expected \"all\"",
                file.profile.variant
            )));
        }
        if !(0.0..=1.0).contains(&file.flag_cut) {
            return Err(EngineError::Reference(format!(
                "flag cut {}",
                file.flag_cut
            )));
        }
        let baseline = file
            .baseline
            .check()
            .map_err(|e| EngineError::Reference(e.to_string()))?;
        let s = &file.scales;
        let raw = [&s.habits_buy, &s.jump, &s.movement, &s.inspect];
        let mut scales = [GroupScale {
            mean: 0.0,
            spread: Spread::new(1.0, BEST_SET[0])?,
        }; 4];
        for (slot, (group, scale)) in scales.iter_mut().zip(BEST_SET.into_iter().zip(raw)) {
            *slot = GroupScale {
                mean: scale.mean,
                spread: Spread::new(scale.std, group)?,
            };
        }
        Ok(Self {
            version: file.version,
            baseline,
            standardiser: Standardiser::from_scales(scales)?,
            profile: ProfileReference::new(file.profile.k, Reference::new(file.profile.genuine)?)?,
            flag_cut: file.flag_cut,
        })
    }

    pub fn version(&self) -> &str {
        &self.version
    }

    /// Number of earlier maps in a profile.
    pub fn profile_size(&self) -> usize {
        self.profile.k()
    }

    pub fn flag_cut(&self) -> f64 {
        self.flag_cut
    }

    /// Number of genuine profile distances.
    pub fn genuine(&self) -> usize {
        self.profile.reference().len()
    }
}

/// Scores of every player of `demo`, in player id order. Nothing is written.
pub fn score_demo(
    store: &dyn Storage,
    demo: &DemoHash,
    reference: &ScoringReference,
) -> Result<Vec<ScoreRecord>, EngineError> {
    let Some((_, players)) = store.map(demo)? else {
        return Err(EngineError::NotStored(demo.clone()));
    };
    let k = reference.profile_size();
    let mut out = Vec::with_capacity(players.len());
    for player in players {
        let earlier = store.earlier(&player.player, demo, k)?;
        let outcome = if earlier.len() < k {
            Outcome::NoHistory {
                earlier_maps: earlier.len(),
            }
        } else {
            let mut map_distances = Vec::with_capacity(k);
            for (_, past) in &earlier {
                let raw = group_distances(&player.vectors, past, &reference.baseline);
                let pair = GroupDistances::new(raw)?;
                map_distances.push(reference.standardiser.distance(&pair)?);
            }
            let profile = ProfileDistance::new(&map_distances)?;
            let t = reference.profile.typicality(&profile)?;
            Outcome::Scored {
                profile: earlier.into_iter().map(|(d, _)| d).collect(),
                distance: profile.distance(),
                typicality: t.value(),
                score: t.shown(),
                flagged: t.value() > reference.flag_cut,
            }
        };
        out.push(ScoreRecord {
            demo: demo.clone(),
            player: player.player,
            reference: reference.version.clone(),
            outcome,
        });
    }
    Ok(out)
}

/// Score `demo` and replace its stored scores. Returns what was stored.
pub fn score_and_store(
    store: &dyn Storage,
    demo: &DemoHash,
    reference: &ScoringReference,
) -> Result<Vec<ScoreRecord>, EngineError> {
    let scores = score_demo(store, demo, reference)?;
    store.put_scores(demo, &scores)?;
    Ok(scores)
}

/// Score every stored demo that has no score yet, in storage order: a demo stored just before the
/// service stopped was not scored. Returns how many were scored.
pub fn score_unscored(
    store: &dyn Storage,
    reference: &ScoringReference,
) -> Result<usize, EngineError> {
    let mut count = 0;
    for map in store.demos()? {
        if store.scores(&map.demo)?.is_empty() {
            score_and_store(store, &map.demo, reference)?;
            count += 1;
        }
    }
    Ok(count)
}
