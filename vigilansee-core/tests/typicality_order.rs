//! Profile typicality does not depend on the order of the profile's maps. All inputs are
//! synthetic.

use vigilansee_core::score::{ProfileDistance, ProfileReference, Reference};

/// Small deterministic generator (xorshift64*), so the test needs no extra dependency.
struct Rng(u64);

impl Rng {
    fn next(&mut self) -> u64 {
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        self.0.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }

    /// Uniform in [0, 2), with all 53 bits of the mantissa used.
    fn distance(&mut self) -> f64 {
        (self.next() >> 11) as f64 / (1u64 << 52) as f64
    }
}

/// Every permutation of `values` (Heap's algorithm).
fn permutations(values: &[f64]) -> Vec<Vec<f64>> {
    fn heap(k: usize, a: &mut Vec<f64>, out: &mut Vec<Vec<f64>>) {
        if k <= 1 {
            out.push(a.clone());
            return;
        }
        for i in 0..k {
            heap(k - 1, a, out);
            let j = if k.is_multiple_of(2) { i } else { 0 };
            a.swap(j, k - 1);
        }
    }
    let mut a = values.to_vec();
    let mut out = Vec::new();
    heap(a.len(), &mut a, &mut out);
    out
}

/// The mean summed in the given order, as before the fix.
fn ordered_mean(values: &[f64]) -> f64 {
    values.iter().sum::<f64>() / values.len() as f64
}

#[test]
fn every_permutation_gives_the_same_distance_and_typicality() {
    let mut rng = Rng(0x5EED_0106);
    for k in 1..=6 {
        let profiles: Vec<Vec<f64>> = (0..25)
            .map(|_| (0..k).map(|_| rng.distance()).collect())
            .collect();
        // The reference holds the order-dependent means of every permutation, so ties are hit
        // whenever the input order would have mattered.
        let mut values: Vec<f64> = (0..200).map(|_| rng.distance()).collect();
        for p in &profiles {
            values.extend(permutations(p).iter().map(|q| ordered_mean(q)));
        }
        let reference = ProfileReference::new(k, Reference::new(values).unwrap()).unwrap();
        for p in &profiles {
            let first = ProfileDistance::new(p).unwrap();
            let t = reference.typicality(&first).unwrap();
            for q in permutations(p) {
                let other = ProfileDistance::new(&q).unwrap();
                assert_eq!(
                    other.distance().to_bits(),
                    first.distance().to_bits(),
                    "{q:?}"
                );
                assert_eq!(other.k(), k);
                let u = reference.typicality(&other).unwrap();
                assert_eq!(u.value().to_bits(), t.value().to_bits(), "{q:?}");
            }
        }
    }
}

/// Reported by Keyne on the typicality pull request: k = 3, references 1/100 to 100/100. Summed
/// in input order, 0.1, 0.2, 0.3 gave 0.20000000000000004 (shown 0.80) and 0.3, 0.2, 0.1 gave
/// 0.19999999999999998 (shown 0.81).
#[test]
fn keyne_reverse_order_case() {
    assert_ne!(
        ordered_mean(&[0.1, 0.2, 0.3]).to_bits(),
        ordered_mean(&[0.3, 0.2, 0.1]).to_bits()
    );
    let values = (1..=100).map(|i| f64::from(i) / 100.0).collect();
    let reference = ProfileReference::new(3, Reference::new(values).unwrap()).unwrap();
    let forward = ProfileDistance::new(&[0.1, 0.2, 0.3]).unwrap();
    let backward = ProfileDistance::new(&[0.3, 0.2, 0.1]).unwrap();
    assert_eq!(forward.distance().to_bits(), backward.distance().to_bits());
    assert_eq!(forward.distance(), 0.20000000000000004);
    let (a, b) = (
        reference.typicality(&forward).unwrap(),
        reference.typicality(&backward).unwrap(),
    );
    assert_eq!(a, b);
    // 0.20000000000000004 is above 0.2, so 20 of the 100 reference values are strictly smaller.
    assert_eq!(a.value(), 0.2);
    assert!((a.shown() - 0.8).abs() < 1e-12);
}
