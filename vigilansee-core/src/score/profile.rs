//! Typicality of a map against a player's profile of `k` past maps.

use super::{Reference, ScoreError, Typicality, finite};

/// Distance between a map and a profile of `k` maps: the mean of the `k` map-to-map distances.
///
/// The mean does not depend on the order of the maps: the distances are sorted (by
/// [`f64::total_cmp`]) before they are summed, so the same distances in any order give the same
/// bits. Floating-point addition is not associative, so summing in input order could put the
/// mean on either side of a reference value.
///
/// The tie rule is unchanged: only reference distances strictly smaller than this mean count
/// (see [`Reference::typicality`]). Ties are decided on this order-independent mean. The Python
/// reference (`numpy.mean` in input order) can give a mean one rounding step away, so at an
/// exact tie with a reference value the two can differ by one reference value in the count.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ProfileDistance {
    distance: f64,
    k: usize,
}

impl ProfileDistance {
    /// Fails on an empty profile or on NaN or infinity. The order of `map_distances` does not
    /// change the result.
    pub fn new(map_distances: &[f64]) -> Result<Self, ScoreError> {
        if map_distances.is_empty() {
            return Err(ScoreError::EmptyProfile);
        }
        for x in map_distances {
            finite(*x)?;
        }
        let mut sorted = map_distances.to_vec();
        sorted.sort_by(f64::total_cmp);
        let k = sorted.len();
        Ok(Self {
            distance: sorted.iter().sum::<f64>() / k as f64,
            k,
        })
    }

    pub fn distance(&self) -> f64 {
        self.distance
    }

    /// Number of maps in the profile.
    pub fn k(&self) -> usize {
        self.k
    }
}

/// Genuine profile distances of other players, all built from profiles of the same `k` maps.
#[derive(Debug, Clone, PartialEq)]
pub struct ProfileReference {
    k: usize,
    reference: Reference,
}

impl ProfileReference {
    /// Fails if `k` is zero.
    pub fn new(k: usize, reference: Reference) -> Result<Self, ScoreError> {
        if k == 0 {
            return Err(ScoreError::EmptyProfile);
        }
        Ok(Self { k, reference })
    }

    pub fn k(&self) -> usize {
        self.k
    }

    pub fn reference(&self) -> &Reference {
        &self.reference
    }

    /// Typicality of a profile distance. Fails if it was built from a different `k`.
    pub fn typicality(&self, profile: &ProfileDistance) -> Result<Typicality, ScoreError> {
        if profile.k != self.k {
            return Err(ScoreError::ProfileSizeMismatch {
                reference: self.k,
                profile: profile.k,
            });
        }
        self.reference.typicality(profile.distance)
    }
}
