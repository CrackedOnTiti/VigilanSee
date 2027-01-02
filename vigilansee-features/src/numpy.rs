//! The few numpy operations whose floating-point order shows in the results.

/// `np.sum` of a contiguous float64 array: numpy's pairwise summation. Below 8 values a plain loop;
/// up to 128 values eight running sums combined as a tree, then the tail; above, the two halves
/// (the first rounded down to a multiple of 8) summed separately.
pub fn sum(a: &[f64]) -> f64 {
    let n = a.len();
    if n < 8 {
        let mut res = -0.0;
        for &x in a {
            res += x;
        }
        return res;
    }
    if n <= 128 {
        let mut r = [a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7]];
        let body = n - n % 8;
        let mut i = 8;
        while i < body {
            for (j, acc) in r.iter_mut().enumerate() {
                *acc += a[i + j];
            }
            i += 8;
        }
        let mut res = ((r[0] + r[1]) + (r[2] + r[3])) + ((r[4] + r[5]) + (r[6] + r[7]));
        for &x in &a[body..] {
            res += x;
        }
        return res;
    }
    let mut half = n / 2;
    half -= half % 8;
    sum(&a[..half]) + sum(&a[half..])
}

/// numpy's `%` on floats (`np.remainder`): the result has the sign of the divisor.
pub fn remainder(a: f64, b: f64) -> f64 {
    let m = a % b;
    if m != 0.0 {
        if (b < 0.0) != (m < 0.0) { m + b } else { m }
    } else {
        0.0f64.copysign(b)
    }
}

/// `features.wrap_deg`: an angle wrapped to [-180, 180).
pub fn wrap_deg(angle: f64) -> f64 {
    remainder(angle + 180.0, 360.0) - 180.0
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn short_sums_are_sequential() {
        assert_eq!(sum(&[]), -0.0);
        assert_eq!(sum(&[1.0, 2.0, 3.0]), 6.0);
    }

    #[test]
    fn eight_lanes_then_the_tail() {
        // 1e16 + 1 loses the 1 in a sequential sum; lanes keep the small values together.
        let mut a = vec![1.0; 9];
        a[0] = 1e16;
        let lanes = ((1e16 + 1.0) + (1.0 + 1.0)) + ((1.0 + 1.0) + (1.0 + 1.0)) + 1.0;
        assert_eq!(sum(&a), lanes);
    }

    #[test]
    fn remainder_follows_the_divisor() {
        assert_eq!(remainder(-1.0, 360.0), 359.0);
        assert_eq!(remainder(361.0, 360.0), 1.0);
        assert_eq!(wrap_deg(190.0), -170.0);
        assert_eq!(wrap_deg(-180.0), -180.0);
    }
}
