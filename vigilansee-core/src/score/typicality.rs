//! Typicality of a distance against a sorted reference of genuine distances.

use super::{ScoreError, finite};

/// Genuine distances of other players, always sorted, never empty, all finite.
#[derive(Debug, Clone, PartialEq)]
pub struct Reference(Vec<f64>);

impl Reference {
    /// Sorts the values. Fails on an empty list ([`ScoreError::EmptyReference`]) or on NaN
    /// or infinity.
    pub fn new(mut values: Vec<f64>) -> Result<Self, ScoreError> {
        if values.is_empty() {
            return Err(ScoreError::EmptyReference);
        }
        for x in &values {
            finite(*x)?;
        }
        values.sort_by(f64::total_cmp);
        Ok(Self(values))
    }

    /// Number of reference distances.
    pub fn len(&self) -> usize {
        self.0.len()
    }

    /// Always false: an empty reference cannot be built.
    pub fn is_empty(&self) -> bool {
        self.0.is_empty()
    }

    /// The sorted values.
    pub fn values(&self) -> &[f64] {
        &self.0
    }

    /// `t` = share of reference distances strictly smaller than `d`. Fails if `d` is NaN or
    /// infinite.
    pub fn typicality(&self, d: f64) -> Result<Typicality, ScoreError> {
        let d = finite(d)?;
        let smaller = self.0.partition_point(|&r| r < d);
        Ok(Typicality(smaller as f64 / self.0.len() as f64))
    }
}

/// `t` in [0, 1]. 0.5 is an ordinary game for that player.
#[derive(Debug, Clone, Copy, PartialEq, PartialOrd)]
pub struct Typicality(f64);

impl Typicality {
    /// `t` itself.
    pub fn value(self) -> f64 {
        self.0
    }

    /// The value shown to the user: `1 - t`, "how sure we are it's them". Not a probability.
    pub fn shown(self) -> f64 {
        1.0 - self.0
    }
}

/// Whether the two maps of a pair have the same map name.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Context {
    SameMap,
    DifferentMaps,
}

/// The reference a pair is scored against: one pooled list (the default), or one list per
/// context. A context without a list gives no score, never a fallback.
#[derive(Debug, Clone, PartialEq)]
pub enum References {
    Pooled(Reference),
    ByContext {
        same_map: Option<Reference>,
        different_maps: Option<Reference>,
    },
}

impl References {
    /// The list for a pair of this context.
    pub fn for_context(&self, context: Context) -> Result<&Reference, ScoreError> {
        match (self, context) {
            (Self::Pooled(r), _) => Some(r),
            (Self::ByContext { same_map, .. }, Context::SameMap) => same_map.as_ref(),
            (Self::ByContext { different_maps, .. }, Context::DifferentMaps) => {
                different_maps.as_ref()
            }
        }
        .ok_or(ScoreError::NoReferenceForContext(context))
    }

    /// Typicality of a pair distance `d` in this context.
    pub fn typicality(&self, d: f64, context: Context) -> Result<Typicality, ScoreError> {
        self.for_context(context)?.typicality(d)
    }
}
