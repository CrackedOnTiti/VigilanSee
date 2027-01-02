//! Distances on fixed vectors against values computed once with the Python reference
//! (`run.js` and `run.tick_distance("movement")` of experiments/tick_features/run.py).
//! numpy's logarithm differs from the C library's by an ulp on some inputs, so the check allows
//! a relative difference of 1e-12, the tolerance of check/compare.py.

use vigilansee_features::distance::{js, movement};
use vigilansee_features::tick::N_STATES;

const JUMP_A: [i64; 17] = [28, 18, 20, 26, 17, 23, 25, 6, 1, 9, 8, 26, 27, 0, 14, 24, 3];
const JUMP_B: [i64; 17] = [
    23, 3, 14, 24, 9, 10, 8, 21, 7, 29, 13, 14, 15, 17, 16, 15, 29,
];
const INSPECT_A: [i64; 21] = [
    9, 9, 8, 7, 4, 11, 5, 2, 10, 1, 10, 7, 1, 0, 5, 0, 1, 6, 11, 5, 9,
];
const INSPECT_B: [i64; 21] = [
    11, 9, 7, 5, 6, 3, 5, 4, 2, 11, 0, 1, 2, 11, 8, 10, 2, 8, 4, 5, 0,
];

fn close(got: Option<f64>, python_bits: u64) {
    let want = f64::from_bits(python_bits);
    let got = got.unwrap_or(f64::NAN);
    assert!(
        ((got - want) / want).abs() <= 1e-12,
        "got {got:?}, Python {want:?}"
    );
}

#[test]
fn jensen_shannon_matches_python() {
    close(js(&JUMP_A, &JUMP_B), 0x3fd8e475f6fc5409);
    close(js(&INSPECT_A, &INSPECT_B), 0x3fe09561c7c7290c);
}

#[test]
fn movement_matches_python() {
    // a[i] = 7i mod 11 on every third cell, b[i] = 5i mod 13 on every fourth, as in the Python run.
    let a: Vec<i64> = (0..729)
        .map(|i| if i % 3 == 0 { (i * 7) % 11 } else { 0 })
        .collect();
    let b: Vec<i64> = (0..729)
        .map(|i| if i % 4 == 0 { (i * 5) % 13 } else { 0 })
        .collect();
    close(movement(&a, &b, N_STATES), 0x3ff8ba42624edd5a);
}
