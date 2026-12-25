//! Typicality score: how unusual a distance between two maps is, compared with how much
//! genuine pairs of maps of the same player vary.
//!
//! This is the scoring layer only. It takes distances that feature extraction has already
//! computed and returns a score; it reads no file and no database.
//!
//! 1. [`Standardiser`] puts each group distance in units of the mean and standard deviation
//!    of the reference pairs, and averages the groups present with equal weights.
//! 2. [`Reference`] holds the sorted genuine distances of other players.
//! 3. [`Reference::typicality`] gives `t`, the share of reference distances strictly smaller
//!    than `d`. [`Typicality::shown`] is `1 - t`.
//! 4. [`ProfileDistance`] and [`ProfileReference`] do the same against a profile of `k` maps.
//!
//! The Python reference implementation is `experiments/typicality/run.py` and
//! `experiments/typicality/profile.py` on the `exp/tick-features` branch.

mod distance;
mod profile;
mod typicality;

use std::fmt;

pub use distance::{BEST_SET, Group, GroupDistances, GroupScale, Spread, Standardiser};
pub use profile::{ProfileDistance, ProfileReference};
pub use typicality::{Context, Reference, References, Typicality};

/// Why a score cannot be given. No error is ever replaced by a made-up value.
#[derive(Debug, Clone, PartialEq)]
pub enum ScoreError {
    /// A distance, mean or reference value is NaN or infinite. A missing group is `None`,
    /// never NaN.
    NonFinite,
    /// The reference list is empty: there is no score.
    EmptyReference,
    /// A group has fewer than two reference values, so it has no standard deviation.
    TooFewValues(Group),
    /// A group has zero (or non-finite) spread over the reference pairs.
    ZeroSpread(Group),
    /// The pair has no group distance at all.
    NoGroup,
    /// The reference split by context has no list for this context. There is no fallback.
    NoReferenceForContext(Context),
    /// A profile needs at least one map.
    EmptyProfile,
    /// The profile and its reference were built with different numbers of maps.
    ProfileSizeMismatch { reference: usize, profile: usize },
}

impl fmt::Display for ScoreError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::NonFinite => write!(f, "a value is NaN or infinite"),
            Self::EmptyReference => write!(f, "the reference list is empty"),
            Self::TooFewValues(g) => write!(f, "group {g} has fewer than two reference values"),
            Self::ZeroSpread(g) => write!(f, "group {g} has no spread over the reference pairs"),
            Self::NoGroup => write!(f, "the pair has no group distance"),
            Self::NoReferenceForContext(c) => write!(f, "no reference for context {c:?}"),
            Self::EmptyProfile => write!(f, "a profile needs at least one map"),
            Self::ProfileSizeMismatch { reference, profile } => write!(
                f,
                "profile of {profile} maps scored against a reference of {reference} maps"
            ),
        }
    }
}

impl std::error::Error for ScoreError {}

fn finite(x: f64) -> Result<f64, ScoreError> {
    if x.is_finite() {
        Ok(x)
    } else {
        Err(ScoreError::NonFinite)
    }
}
