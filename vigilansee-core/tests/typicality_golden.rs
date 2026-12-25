//! Golden test: the Rust typicality score against the Python reference implementation.
//!
//! The fixtures under `tests/fixtures/typicality/` are synthetic (gamma-distributed distances,
//! fixed seed). They were written by the Python functions on the `exp/tick-features` branch:
//! `typicality` from `experiments/typicality/run.py`, `set_distance` from
//! `experiments/tick_features/run.py`, the mean / std standardisation of
//! `experiments/learned_weights/run.py` (`fold_frames`) and the profile mean of
//! `experiments/typicality/profile.py`. Regenerate from a checkout of that branch (repo root),
//! with uv:
//!
//! ```text
//! export OUT=<path to vigilansee-core/tests/fixtures/typicality>
//! uv run --no-project --with numpy==2.5.5 --with pandas==3.1.1 --with pyarrow==26.0.1 \
//!   --with scikit-learn==1.10.0 python - "$OUT" <<'PY'
//! import importlib.util, sys
//! from pathlib import Path
//! import numpy as np, pandas as pd
//! spec = importlib.util.spec_from_file_location("ty", "experiments/typicality/run.py")
//! ty = importlib.util.module_from_spec(spec); spec.loader.exec_module(ty)
//! tf, out = ty.tf, Path(sys.argv[1])
//! G = ty.BEST  # ['habits,buy', 'jump', 'movement', 'inspect']
//! rng = np.random.default_rng(106)
//! def raw(n):
//!     x = pd.DataFrame(rng.gamma(2.0, [0.3, 0.05, 1.5, 0.2], (n, 4)), columns=G)
//!     x = x.mask(rng.random((n, 4)) < 0.1)  # about 10% of groups missing
//!     return x
//! ref, pairs = raw(300), raw(200)
//! pairs.iloc[7] = np.nan  # one pair with no group at all
//! same = rng.random(300) < 0.3  # genuine reference pairs
//! mean, std = ref.mean(), ref.std()  # learned_weights.fold_frames
//! z_ref, z = (ref - mean) / std, (pairs - mean) / std
//! genuine = tf.set_distance(z_ref, G)[same]
//! d = tf.set_distance(z, G)
//! t = ty.typicality(d, genuine)
//! w = lambda df, p: df.rename(columns={"habits,buy": "habits_buy"}).to_csv(out / p, index=False, float_format="%.17g", na_rep="")
//! w(pd.DataFrame({"group": [g.replace(",", "_") for g in G], "mean": mean.to_numpy(), "std": std.to_numpy()}), "scales.csv")
//! w(ref.assign(genuine=same.astype(int)), "reference_pairs.csv")
//! w(pd.DataFrame({"value": genuine}), "reference.csv")
//! w(pairs.assign(distance=d, typicality=t), "pairs.csv")
//! rows, prefs = [], []
//! for k in (1, 2, 3, 5):
//!     pref = np.array([rng.gamma(4.0, 0.25, k).mean() for _ in range(150)])  # profile.py: held[q, chosen].mean()
//!     prefs += [{"k": k, "value": v} for v in pref]
//!     for _ in range(40):
//!         maps = rng.gamma(4.0, 0.3, k)
//!         pd_ = maps.mean()
//!         rows.append({"k": k, "maps": " ".join(f"{m:.17g}" for m in maps), "distance": pd_,
//!                      "typicality": ty.typicality(np.array([pd_]), pref)[0]})
//! w(pd.DataFrame(prefs), "profile_reference.csv")
//! w(pd.DataFrame(rows), "profiles.csv")
//! PY
//! ```

use vigilansee_core::score::{
    BEST_SET, GroupDistances, ProfileDistance, ProfileReference, Reference, ScoreError,
    Standardiser,
};

const TOLERANCE: f64 = 1e-12;

fn rows(csv: &str) -> Vec<Vec<&str>> {
    csv.lines()
        .skip(1)
        .map(|l| l.split(',').collect())
        .collect()
}

fn num(s: &str) -> Option<f64> {
    (!s.is_empty()).then(|| s.parse().expect("a number"))
}

fn group_rows(csv: &str) -> Vec<(GroupDistances, Vec<&str>)> {
    rows(csv)
        .into_iter()
        .map(|r| {
            let g = [num(r[0]), num(r[1]), num(r[2]), num(r[3])];
            (GroupDistances::new(g).unwrap(), r[4..].to_vec())
        })
        .collect()
}

fn fitted() -> (Standardiser, Vec<(GroupDistances, bool)>) {
    let reference: Vec<_> = group_rows(include_str!("fixtures/typicality/reference_pairs.csv"))
        .into_iter()
        .map(|(g, rest)| (g, rest[0] == "1"))
        .collect();
    let pairs: Vec<_> = reference.iter().map(|(g, _)| *g).collect();
    (Standardiser::fit(&pairs).unwrap(), reference)
}

fn python_reference() -> Vec<f64> {
    rows(include_str!("fixtures/typicality/reference.csv"))
        .iter()
        .map(|r| num(r[0]).unwrap())
        .collect()
}

#[test]
fn scales_match_python() {
    let (standardiser, _) = fitted();
    let scales = rows(include_str!("fixtures/typicality/scales.csv"));
    for (group, row) in BEST_SET.iter().zip(&scales) {
        let s = standardiser.scale(*group);
        assert!(
            (s.mean - num(row[1]).unwrap()).abs() <= TOLERANCE,
            "{group} mean"
        );
        assert!(
            (s.spread.get() - num(row[2]).unwrap()).abs() <= TOLERANCE,
            "{group} std"
        );
    }
}

#[test]
fn reference_matches_python() {
    let (standardiser, reference) = fitted();
    let ours: Vec<f64> = reference
        .iter()
        .filter(|(_, genuine)| *genuine)
        .map(|(g, _)| standardiser.distance(g).unwrap())
        .collect();
    let theirs = python_reference();
    assert_eq!(ours.len(), theirs.len());
    for (a, b) in ours.iter().zip(&theirs) {
        assert!((a - b).abs() <= TOLERANCE, "{a} vs {b}");
    }
}

#[test]
fn pair_distances_and_typicality_match_python() {
    let (standardiser, _) = fitted();
    let reference = Reference::new(python_reference()).unwrap();
    let pairs = group_rows(include_str!("fixtures/typicality/pairs.csv"));
    assert_eq!(pairs.len(), 200);
    let mut scored = 0;
    for (pair, rest) in &pairs {
        let (distance, t) = (num(rest[0]), num(rest[1]));
        match standardiser.distance(pair) {
            Err(ScoreError::NoGroup) => assert!(distance.is_none() && t.is_none()),
            Err(e) => panic!("{e}"),
            Ok(d) => {
                let (distance, t) = (distance.unwrap(), t.unwrap());
                assert!((d - distance).abs() <= TOLERANCE, "{d} vs {distance}");
                // Same count on the Python distance and on ours: no value sits within the
                // tolerance of a reference value.
                assert_eq!(reference.typicality(distance).unwrap().value(), t);
                assert_eq!(reference.typicality(d).unwrap().value(), t);
                scored += 1;
            }
        }
    }
    assert_eq!(scored, 199);
}

#[test]
fn profiles_match_python() {
    let refs = rows(include_str!("fixtures/typicality/profile_reference.csv"));
    let profiles = rows(include_str!("fixtures/typicality/profiles.csv"));
    let mut checked = 0;
    for k in [1usize, 2, 3, 5] {
        let values = refs
            .iter()
            .filter(|r| r[0] == k.to_string())
            .map(|r| num(r[1]).unwrap())
            .collect();
        let reference = ProfileReference::new(k, Reference::new(values).unwrap()).unwrap();
        for row in profiles.iter().filter(|r| r[0] == k.to_string()) {
            let maps: Vec<f64> = row[1].split(' ').map(|m| m.parse().unwrap()).collect();
            let profile = ProfileDistance::new(&maps).unwrap();
            let (distance, t) = (num(row[2]).unwrap(), num(row[3]).unwrap());
            assert!((profile.distance() - distance).abs() <= TOLERANCE);
            assert_eq!(reference.typicality(&profile).unwrap().value(), t);
            checked += 1;
        }
    }
    assert_eq!(checked, 160);
}
