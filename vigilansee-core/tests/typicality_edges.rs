//! Edge cases of the typicality score. All inputs are synthetic.

use vigilansee_core::score::{
    Context, Group, GroupDistances, GroupScale, ProfileDistance, ProfileReference, Reference,
    References, ScoreError, Spread, Standardiser,
};

fn t(reference: &Reference, d: f64) -> f64 {
    reference.typicality(d).unwrap().value()
}

#[test]
fn empty_reference_gives_no_score() {
    assert_eq!(Reference::new(vec![]), Err(ScoreError::EmptyReference));
}

#[test]
fn one_element_reference() {
    let r = Reference::new(vec![1.0]).unwrap();
    assert_eq!(t(&r, 0.5), 0.0);
    assert_eq!(t(&r, 1.0), 0.0);
    assert_eq!(t(&r, 1.5), 1.0);
}

#[test]
fn ties_are_not_counted() {
    let r = Reference::new(vec![2.0, 1.0, 2.0, 2.0, 3.0]).unwrap();
    assert_eq!(r.values(), &[1.0, 2.0, 2.0, 2.0, 3.0]);
    assert_eq!(t(&r, 2.0), 0.2);
    assert_eq!(t(&r, 3.0), 0.8);
}

#[test]
fn below_and_above_every_reference_value() {
    let r = Reference::new(vec![0.3, -1.2, 0.8, 0.1]).unwrap();
    let low = r.typicality(-5.0).unwrap();
    let high = r.typicality(5.0).unwrap();
    assert_eq!((low.value(), low.shown()), (0.0, 1.0));
    assert_eq!((high.value(), high.shown()), (1.0, 0.0));
}

#[test]
fn zero_spread_is_refused() {
    let same = GroupDistances::new([Some(1.0), Some(0.1), Some(2.0), Some(0.4)]).unwrap();
    let other = GroupDistances::new([Some(2.0), Some(0.1), Some(3.0), Some(0.5)]).unwrap();
    assert_eq!(
        Standardiser::fit(&[same, other]),
        Err(ScoreError::ZeroSpread(Group::Jump))
    );
    assert_eq!(
        Spread::new(0.0, Group::Movement),
        Err(ScoreError::ZeroSpread(Group::Movement))
    );
}

#[test]
fn a_constant_group_is_refused_whatever_the_number_of_values() {
    // Reported on #207: at n = 3 the mean of three 0.1 is 0.10000000000000002 and the sample
    // standard deviation about 1.70e-17, which passed as a spread.
    let rows = [1., 2., 3.]
        .map(|v| GroupDistances::new([Some(v), Some(0.1), Some(v + 1.), Some(v / 5.)]).unwrap());
    for n in [2, 3] {
        assert!(matches!(
            Standardiser::fit(&rows[..n]),
            Err(ScoreError::ZeroSpread(Group::Jump))
        ));
    }
}

#[test]
fn a_small_real_difference_is_a_spread() {
    let rows = [(1., 0.1), (2., 0.1), (3., 0.1 + 1e-12)]
        .map(|(v, j)| GroupDistances::new([Some(v), Some(j), Some(v + 1.), Some(v / 5.)]).unwrap());
    let fitted = Standardiser::fit(&rows).unwrap();
    let spread = fitted.scale(Group::Jump).spread.get();
    assert!(spread > 0.0 && spread < 1e-11, "spread {spread}");
}

#[test]
fn a_group_needs_two_reference_values() {
    let a = GroupDistances::new([Some(1.0), Some(0.1), Some(2.0), None]).unwrap();
    let b = GroupDistances::new([Some(2.0), Some(0.2), Some(3.0), Some(0.5)]).unwrap();
    assert_eq!(
        Standardiser::fit(&[a, b]),
        Err(ScoreError::TooFewValues(Group::Inspect))
    );
}

#[test]
fn nan_and_infinity_are_refused() {
    assert_eq!(
        GroupDistances::new([Some(f64::NAN), None, None, None]),
        Err(ScoreError::NonFinite)
    );
    assert_eq!(
        Reference::new(vec![1.0, f64::INFINITY]),
        Err(ScoreError::NonFinite)
    );
    let r = Reference::new(vec![1.0]).unwrap();
    assert_eq!(r.typicality(f64::NAN), Err(ScoreError::NonFinite));
    assert_eq!(
        ProfileDistance::new(&[1.0, f64::NAN]),
        Err(ScoreError::NonFinite)
    );
}

fn unit_scales() -> Standardiser {
    let s = |mean| GroupScale {
        mean,
        spread: Spread::new(2.0, Group::HabitsBuy).unwrap(),
    };
    Standardiser::from_scales([s(1.0), s(0.0), s(0.0), s(0.0)]).unwrap()
}

#[test]
fn missing_groups_are_left_out_of_the_mean() {
    let pair = GroupDistances::new([Some(5.0), None, Some(4.0), None]).unwrap();
    // (5 - 1) / 2 = 2 and (4 - 0) / 2 = 2: mean of the two groups present.
    assert_eq!(unit_scales().distance(&pair), Ok(2.0));
    let none = GroupDistances::new([None; 4]).unwrap();
    assert_eq!(unit_scales().distance(&none), Err(ScoreError::NoGroup));
}

#[test]
fn context_split_has_no_fallback() {
    let refs = References::ByContext {
        same_map: Some(Reference::new(vec![1.0, 2.0]).unwrap()),
        different_maps: None,
    };
    assert_eq!(refs.typicality(1.5, Context::SameMap).unwrap().value(), 0.5);
    assert_eq!(
        refs.typicality(1.5, Context::DifferentMaps),
        Err(ScoreError::NoReferenceForContext(Context::DifferentMaps))
    );
    let pooled = References::Pooled(Reference::new(vec![1.0, 2.0]).unwrap());
    assert_eq!(
        pooled
            .typicality(1.5, Context::DifferentMaps)
            .unwrap()
            .value(),
        0.5
    );
}

#[test]
fn profile_with_one_map() {
    let profile = ProfileDistance::new(&[0.7]).unwrap();
    assert_eq!((profile.distance(), profile.k()), (0.7, 1));
    let reference = ProfileReference::new(1, Reference::new(vec![0.5, 0.9]).unwrap()).unwrap();
    assert_eq!(reference.typicality(&profile).unwrap().value(), 0.5);
}

#[test]
fn profile_with_several_maps() {
    let profile = ProfileDistance::new(&[0.5, 1.0, 1.5]).unwrap();
    assert_eq!((profile.distance(), profile.k()), (1.0, 3));
    let reference =
        ProfileReference::new(3, Reference::new(vec![0.8, 1.0, 1.2, 0.2]).unwrap()).unwrap();
    assert_eq!(reference.typicality(&profile).unwrap().value(), 0.5);
    let wrong_k = ProfileReference::new(2, Reference::new(vec![1.0]).unwrap()).unwrap();
    assert_eq!(
        wrong_k.typicality(&profile),
        Err(ScoreError::ProfileSizeMismatch {
            reference: 2,
            profile: 3
        })
    );
}

#[test]
fn empty_profile_is_refused() {
    assert_eq!(ProfileDistance::new(&[]), Err(ScoreError::EmptyProfile));
    let r = Reference::new(vec![1.0]).unwrap();
    assert_eq!(ProfileReference::new(0, r), Err(ScoreError::EmptyProfile));
}

#[test]
fn same_input_same_score() {
    let a = Reference::new(vec![3.0, 1.0, 2.0]).unwrap();
    let b = Reference::new(vec![2.0, 3.0, 1.0]).unwrap();
    assert_eq!(a, b);
    assert_eq!(a.typicality(2.5), b.typicality(2.5));
}
