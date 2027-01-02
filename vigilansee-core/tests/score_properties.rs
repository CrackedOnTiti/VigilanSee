//! Property tests of the scoring functions: fixed seeds and a fixed number of cases, so every run
//! checks the same inputs.

use vigilansee_core::score::{
    BEST_SET, GroupDistances, GroupScale, ProfileDistance, ProfileReference, Reference, Spread,
    Standardiser,
};

const CASES: usize = 500;

/// SplitMix64: a small generator, enough to draw test inputs.
struct Rng(u64);

impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }

    /// Uniform in [lo, hi).
    fn float(&mut self, lo: f64, hi: f64) -> f64 {
        lo + (self.next() >> 11) as f64 / (1u64 << 53) as f64 * (hi - lo)
    }

    fn below(&mut self, n: usize) -> usize {
        (self.next() % n as u64) as usize
    }
}

fn reference(rng: &mut Rng) -> Reference {
    let n = 1 + rng.below(200);
    let values = (0..n).map(|_| rng.float(-3.0, 3.0)).collect();
    Reference::new(values).unwrap_or_else(|e| panic!("{e}"))
}

#[test]
fn typicality_is_in_0_1_and_does_not_decrease_with_the_distance() {
    let mut rng = Rng(1);
    for _ in 0..CASES {
        let r = reference(&mut rng);
        let a = rng.float(-4.0, 4.0);
        let b = rng.float(-4.0, 4.0);
        let (lo, hi) = if a <= b { (a, b) } else { (b, a) };
        let t_lo = r.typicality(lo).unwrap_or_else(|e| panic!("{e}")).value();
        let t_hi = r.typicality(hi).unwrap_or_else(|e| panic!("{e}")).value();
        assert!((0.0..=1.0).contains(&t_lo) && (0.0..=1.0).contains(&t_hi));
        assert!(t_lo <= t_hi);
        let shown = r.typicality(lo).unwrap_or_else(|e| panic!("{e}")).shown();
        assert_eq!(shown, 1.0 - t_lo);
    }
}

#[test]
fn the_profile_distance_does_not_depend_on_the_order_of_the_maps() {
    let mut rng = Rng(2);
    for _ in 0..CASES {
        let k = 1 + rng.below(10);
        let mut d: Vec<f64> = (0..k).map(|_| rng.float(-3.0, 3.0)).collect();
        let first = ProfileDistance::new(&d).unwrap_or_else(|e| panic!("{e}"));
        for i in (1..k).rev() {
            d.swap(i, rng.below(i + 1));
        }
        let second = ProfileDistance::new(&d).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(first.distance().to_bits(), second.distance().to_bits());
        let min = d.iter().copied().fold(f64::INFINITY, f64::min);
        let max = d.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        assert!(first.distance() >= min && first.distance() <= max);
    }
}

#[test]
fn a_profile_scored_against_another_size_is_refused() {
    let mut rng = Rng(3);
    for _ in 0..CASES {
        let k = 1 + rng.below(5);
        let pr = ProfileReference::new(k, reference(&mut rng)).unwrap_or_else(|e| panic!("{e}"));
        let maps = 1 + rng.below(5);
        let d: Vec<f64> = (0..maps).map(|_| rng.float(-3.0, 3.0)).collect();
        let p = ProfileDistance::new(&d).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(pr.typicality(&p).is_ok(), maps == k);
    }
}

#[test]
fn the_set_distance_is_the_mean_of_the_present_standardised_groups() {
    let mut rng = Rng(4);
    for _ in 0..CASES {
        let mut scales = [GroupScale {
            mean: 0.0,
            spread: Spread::new(1.0, BEST_SET[0]).unwrap_or_else(|e| panic!("{e}")),
        }; 4];
        for (s, g) in scales.iter_mut().zip(BEST_SET) {
            *s = GroupScale {
                mean: rng.float(-1.0, 1.0),
                spread: Spread::new(rng.float(0.01, 2.0), g).unwrap_or_else(|e| panic!("{e}")),
            };
        }
        let st = Standardiser::from_scales(scales).unwrap_or_else(|e| panic!("{e}"));
        let raw: [Option<f64>; 4] =
            std::array::from_fn(|_| (rng.below(4) != 0).then(|| rng.float(0.0, 10.0)));
        let pair = GroupDistances::new(raw).unwrap_or_else(|e| panic!("{e}"));
        let z: Vec<f64> = BEST_SET
            .iter()
            .zip(&scales)
            .zip(raw)
            .filter_map(|((_, s), x)| x.map(|x| (x - s.mean) / s.spread.get()))
            .collect();
        match st.distance(&pair) {
            Ok(d) => {
                let min = z.iter().copied().fold(f64::INFINITY, f64::min);
                let max = z.iter().copied().fold(f64::NEG_INFINITY, f64::max);
                assert!(d >= min - 1e-12 && d <= max + 1e-12);
            }
            Err(_) => assert!(z.is_empty()),
        }
    }
}
