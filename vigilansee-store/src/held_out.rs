//! The held-out set's names. The held-out PGL Major Singapore 2026 maps must never enter the
//! pipeline, whatever route they take. The API applies this check to an upload's original file
//! name before it writes anything; the scheduler's admission applies it again to the name in
//! `incoming/`, as a second line.

/// Names of the held-out set. A file whose name contains one, in any case, is refused.
pub const HELD_OUT: [&str; 3] = ["singapore", "heldout", "held_out"];

/// True when `name` names the held-out set.
pub fn is_held_out(name: &str) -> bool {
    let lower = name.to_lowercase();
    HELD_OUT.iter().any(|h| lower.contains(h))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn held_out_names_are_found_in_any_case() {
        for name in [
            "synthetic-heldout.dem",
            "SYNTHETIC-HeldOut.DEM",
            "a-held_out-b.dem",
            "x-Singapore-y.dem",
        ] {
            assert!(is_held_out(name), "{name}");
        }
        for name in ["synthetic.dem", "held-out.dem", ""] {
            assert!(!is_held_out(name), "{name}");
        }
    }
}
