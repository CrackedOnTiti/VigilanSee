//! Equal-weight distance of the best set, from standardised group distances.

use std::fmt;

use super::{ScoreError, finite};

/// One distance group of the best set.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Group {
    /// The habits and buy vectors, scored together.
    HabitsBuy,
    Jump,
    Movement,
    Inspect,
}

/// The groups of the best set, in the order used by [`GroupDistances`].
pub const BEST_SET: [Group; 4] = [
    Group::HabitsBuy,
    Group::Jump,
    Group::Movement,
    Group::Inspect,
];

impl Group {
    fn index(self) -> usize {
        match self {
            Self::HabitsBuy => 0,
            Self::Jump => 1,
            Self::Movement => 2,
            Self::Inspect => 3,
        }
    }
}

impl fmt::Display for Group {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::HabitsBuy => "habits,buy",
            Self::Jump => "jump",
            Self::Movement => "movement",
            Self::Inspect => "inspect",
        })
    }
}

/// Raw distances of one pair of maps, one per group of [`BEST_SET`]. A group the extractor
/// could not compute is `None`. NaN and infinity are refused.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct GroupDistances([Option<f64>; 4]);

impl GroupDistances {
    /// Distances in the order of [`BEST_SET`]. Fails on NaN or infinity.
    pub fn new(values: [Option<f64>; 4]) -> Result<Self, ScoreError> {
        for x in values.iter().flatten() {
            finite(*x)?;
        }
        Ok(Self(values))
    }

    /// The distance of one group, if present.
    pub fn get(&self, group: Group) -> Option<f64> {
        self.0[group.index()]
    }
}

/// A standard deviation that is finite and strictly positive.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Spread(f64);

impl Spread {
    /// Fails with [`ScoreError::ZeroSpread`] unless `std` is finite and above zero.
    pub fn new(std: f64, group: Group) -> Result<Self, ScoreError> {
        if std.is_finite() && std > 0.0 {
            Ok(Self(std))
        } else {
            Err(ScoreError::ZeroSpread(group))
        }
    }

    pub fn get(self) -> f64 {
        self.0
    }
}

/// Mean and spread of one group over the reference pairs.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct GroupScale {
    pub mean: f64,
    pub spread: Spread,
}

/// Turns raw group distances into one distance: each group in units of its reference mean
/// and standard deviation, then the mean of the groups present.
#[derive(Debug, Clone, PartialEq)]
pub struct Standardiser([GroupScale; 4]);

impl Standardiser {
    /// Scales given in the order of [`BEST_SET`]. Fails if a mean is not finite.
    pub fn from_scales(scales: [GroupScale; 4]) -> Result<Self, ScoreError> {
        for s in &scales {
            finite(s.mean)?;
        }
        Ok(Self(scales))
    }

    /// Fits each group's mean and sample standard deviation (n - 1) on the reference pairs,
    /// skipping pairs where the group is missing. A group whose present values are all equal
    /// fails with [`ScoreError::ZeroSpread`], whatever their number.
    pub fn fit(reference: &[GroupDistances]) -> Result<Self, ScoreError> {
        let mut scales = [GroupScale {
            mean: 0.0,
            spread: Spread(1.0),
        }; 4];
        for group in BEST_SET {
            let values: Vec<f64> = reference.iter().filter_map(|p| p.get(group)).collect();
            if values.len() < 2 {
                return Err(ScoreError::TooFewValues(group));
            }
            // Checked exactly, before any arithmetic: rounding can give a constant group a tiny,
            // non-zero standard deviation, and then a huge weight.
            if values.iter().all(|&x| x == values[0]) {
                return Err(ScoreError::ZeroSpread(group));
            }
            let n = values.len() as f64;
            let mean = values.iter().sum::<f64>() / n;
            let var = values.iter().map(|x| (x - mean).powi(2)).sum::<f64>() / (n - 1.0);
            scales[group.index()] = GroupScale {
                mean,
                spread: Spread::new(var.sqrt(), group)?,
            };
        }
        Ok(Self(scales))
    }

    /// The scale of one group.
    pub fn scale(&self, group: Group) -> GroupScale {
        self.0[group.index()]
    }

    /// The standardised distance of one group, if present.
    pub fn standardised(&self, pair: &GroupDistances, group: Group) -> Option<f64> {
        let s = self.scale(group);
        pair.get(group).map(|x| (x - s.mean) / s.spread.get())
    }

    /// Equal-weight mean of the standardised groups present. Fails with
    /// [`ScoreError::NoGroup`] when no group is present.
    pub fn distance(&self, pair: &GroupDistances) -> Result<f64, ScoreError> {
        let z: Vec<f64> = BEST_SET
            .iter()
            .filter_map(|&g| self.standardised(pair, g))
            .collect();
        if z.is_empty() {
            return Err(ScoreError::NoGroup);
        }
        Ok(z.iter().sum::<f64>() / z.len() as f64)
    }
}
