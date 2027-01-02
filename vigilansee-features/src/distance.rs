//! Raw group distances between two players' vectors, as `experiments/tick_features/run.py` computes
//! them: `Baseline.distances` for habits,buy, `js` for jump and inspect, the symmetrised
//! `features.transition_divergence` for movement.

use crate::FINGERPRINT_COLUMNS;
use crate::error::FeatureError;
use crate::numpy;
use serde::{Deserialize, Serialize};

/// `run.GAP_CAP`: one habits,buy feature counts at most 3 pooled standard deviations.
pub const GAP_CAP: f64 = 9.0;
/// Additive smoothing of `transition_divergence`.
pub const ALPHA: f64 = 0.5;

/// The habits,buy baseline: for each kept column, the mean and standard deviation of the reference
/// players and their pooled within-player variance in z units (`Baseline.fit`). It comes from the
/// offline reference file.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Baseline {
    /// Fingerprint column names (`habits.<name>` or `buy.<name>`), in the order of the sum.
    pub columns: Vec<String>,
    pub mean: Vec<f64>,
    pub std: Vec<f64>,
    pub pooled: Vec<f64>,
}

/// A checked baseline: each column resolved to its slot in the fingerprint values.
#[derive(Debug, Clone, PartialEq)]
pub struct CheckedBaseline {
    slots: Vec<usize>,
    mean: Vec<f64>,
    std: Vec<f64>,
    /// `2 * pooled`, as Python computes it once.
    twice_pooled: Vec<f64>,
}

impl Baseline {
    /// Resolve the columns and refuse a baseline that cannot give a finite distance.
    pub fn check(&self) -> Result<CheckedBaseline, FeatureError> {
        let n = self.columns.len();
        if n == 0 {
            return Err(FeatureError::Baseline("no column".into()));
        }
        if self.mean.len() != n || self.std.len() != n || self.pooled.len() != n {
            return Err(FeatureError::Baseline(
                "columns of different lengths".into(),
            ));
        }
        let mut slots = Vec::with_capacity(n);
        for (k, name) in self.columns.iter().enumerate() {
            let slot = FINGERPRINT_COLUMNS
                .iter()
                .position(|c| c == name)
                .ok_or_else(|| FeatureError::Baseline(format!("unknown column {name}")))?;
            if slots.contains(&slot) {
                return Err(FeatureError::Baseline(format!("column {name} twice")));
            }
            if !self.mean[k].is_finite() {
                return Err(FeatureError::Baseline(format!(
                    "mean of {name} is not finite"
                )));
            }
            for (what, v) in [("std", self.std[k]), ("pooled", self.pooled[k])] {
                if !(v.is_finite() && v > 0.0) {
                    return Err(FeatureError::Baseline(format!("{what} of {name} is {v}")));
                }
            }
            slots.push(slot);
        }
        Ok(CheckedBaseline {
            slots,
            mean: self.mean.clone(),
            std: self.std.clone(),
            twice_pooled: self.pooled.iter().map(|p| 2.0 * p).collect(),
        })
    }
}

impl CheckedBaseline {
    /// `Baseline.distances` for one pair: z-scores with a missing value at 0, each squared gap over
    /// twice the pooled variance, capped at `GAP_CAP`, summed, square root.
    pub fn distance(&self, a: &[Option<f64>], b: &[Option<f64>]) -> f64 {
        let z = |v: &[Option<f64>], k: usize| {
            v.get(self.slots[k])
                .copied()
                .flatten()
                .map_or(0.0, |x| (x - self.mean[k]) / self.std[k])
        };
        let terms: Vec<f64> = (0..self.slots.len())
            .map(|k| {
                let gap = z(a, k) - z(b, k);
                (gap * gap / self.twice_pooled[k]).min(GAP_CAP)
            })
            .collect();
        numpy::sum(&terms).sqrt()
    }
}

/// `run.js`: Jensen-Shannon distance (base 2) of two count vectors; `None` if one is empty.
pub fn js(p: &[i64], q: &[i64]) -> Option<f64> {
    let p: Vec<f64> = p.iter().map(|&x| x as f64).collect();
    let q: Vec<f64> = q.iter().map(|&x| x as f64).collect();
    let (sp, sq) = (numpy::sum(&p), numpy::sum(&q));
    if sp == 0.0 || sq == 0.0 || p.len() != q.len() {
        return None;
    }
    let p: Vec<f64> = p.iter().map(|x| x / sp).collect();
    let q: Vec<f64> = q.iter().map(|x| x / sq).collect();
    let m: Vec<f64> = p.iter().zip(&q).map(|(a, b)| (a + b) / 2.0).collect();
    let kl = |x: &[f64]| {
        let terms: Vec<f64> = x
            .iter()
            .zip(&m)
            .filter(|(v, _)| **v > 0.0)
            .map(|(v, mm)| v * (v / mm).log2())
            .collect();
        numpy::sum(&terms)
    };
    Some(((kl(&p) + kl(&q)).max(0.0) / 2.0).sqrt())
}

/// `features._row_probs`: each row of counts plus `ALPHA`, over its total.
fn row_probs(counts: &[f64], n: usize) -> Vec<f64> {
    let mut out = Vec::with_capacity(counts.len());
    for row in counts.chunks(n) {
        let smoothed: Vec<f64> = row.iter().map(|c| c + ALPHA).collect();
        let total = numpy::sum(&smoothed);
        out.extend(smoothed.iter().map(|c| {
            if total > 0.0 {
                c / total
            } else {
                1.0 / n as f64
            }
        }));
    }
    out
}

/// `features.transition_divergence` with `ALPHA`: the new rows' KL divergence from the profile's,
/// weighted by the share of new transitions leaving each state. `None` if `new` is empty.
fn transition_divergence(new: &[i64], profile: &[i64], n: usize) -> Option<f64> {
    let new: Vec<f64> = new.iter().map(|&x| x as f64).collect();
    let profile: Vec<f64> = profile.iter().map(|&x| x as f64).collect();
    let total = numpy::sum(&new);
    if total == 0.0 {
        return None;
    }
    let (p, q) = (row_probs(&new, n), row_probs(&profile, n));
    let mut weighted = Vec::with_capacity(n);
    for (i, row) in new.chunks(n).enumerate() {
        let pi = numpy::sum(row) / total;
        let terms: Vec<f64> = (0..n)
            .map(|j| {
                let (pv, qv) = (p[i * n + j], q[i * n + j]);
                if pv > 0.0 { pv * (pv / qv).ln() } else { 0.0 }
            })
            .collect();
        weighted.push(pi * numpy::sum(&terms));
    }
    Some(numpy::sum(&weighted))
}

/// `run.tick_distance("movement")`: the mean of both directions; `None` if one matrix is empty.
pub fn movement(a: &[i64], b: &[i64], n_states: usize) -> Option<f64> {
    if a.len() != n_states * n_states || b.len() != a.len() {
        return None;
    }
    if a.iter().sum::<i64>() == 0 || b.iter().sum::<i64>() == 0 {
        return None;
    }
    Some((transition_divergence(a, b, n_states)? + transition_divergence(b, a, n_states)?) / 2.0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn js_is_zero_for_the_same_shape_and_one_for_disjoint() {
        assert_eq!(js(&[1, 2, 0], &[2, 4, 0]), Some(0.0));
        assert_eq!(js(&[1, 0], &[0, 3]), Some(1.0));
        assert_eq!(js(&[0, 0], &[0, 3]), None);
    }

    #[test]
    fn movement_is_zero_for_identical_matrices() {
        let a = vec![3; 4];
        assert_eq!(movement(&a, &a, 2), Some(0.0));
        assert_eq!(movement(&a, &[0; 4], 2), None);
        let b = [5, 1, 0, 2];
        let d = movement(&a, &b, 2).unwrap_or(f64::NAN);
        assert!(d > 0.0 && d.is_finite());
    }

    fn baseline() -> Baseline {
        Baseline {
            columns: vec!["habits.use_per_min".into(), "buy.gap_s".into()],
            mean: vec![1.0, 0.5],
            std: vec![2.0, 0.25],
            pooled: vec![0.5, 0.125],
        }
    }

    #[test]
    fn baseline_distance_caps_each_gap_and_treats_missing_as_the_mean() {
        let b = baseline().check().unwrap_or_else(|e| panic!("{e}"));
        let mut x = vec![None; FINGERPRINT_COLUMNS.len()];
        let mut y = x.clone();
        x[2] = Some(3.0); // z = 1
        y[2] = Some(1.0); // z = 0
        // use: 1 / (2 * 0.5) = 1; gap_s missing in both: 0.
        assert_eq!(b.distance(&x, &y), 1.0);
        y[19] = Some(10.0); // z = 38: capped at 9
        assert_eq!(b.distance(&x, &y), 10.0f64.sqrt());
    }

    #[test]
    fn a_bad_baseline_is_refused() {
        let mut b = baseline();
        b.columns[1] = "buy.unknown".into();
        assert!(b.check().is_err());
        let mut b = baseline();
        b.pooled[0] = 0.0;
        assert!(b.check().is_err());
        let mut b = baseline();
        b.mean.pop();
        assert!(b.check().is_err());
    }
}
