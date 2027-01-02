//! The scoring engine against the research code (`reference/golden.py`), and its contract.

use serde::Deserialize;
use std::path::{Path, PathBuf};
use vigilansee_core::engine::{ScoringReference, score_and_store, score_demo, score_unscored};
use vigilansee_features::Vectors;
use vigilansee_store::{DemoHash, IdKey, MapRecord, Outcome, SqliteStore, Storage, StoredPlayer};

const REFERENCE: &str = "reference/reference-v2.json";
const GOLDEN: &str = "tests/fixtures/engine/golden.json";
/// Relative tolerance on the profile distance. The sums run in the same order as numpy for these
/// sizes; the tick distances can differ in the last bit (vigilansee-features/README.md).
const TOLERANCE: f64 = 1e-12;

#[derive(Deserialize)]
struct Player {
    label: String,
    maps: Vec<Vectors>,
}

#[derive(Deserialize)]
struct Expected {
    label: String,
    map: usize,
    status: String,
    earlier_maps: Option<usize>,
    profile: Option<Vec<usize>>,
    distance: Option<f64>,
    typicality: Option<f64>,
    flagged: Option<bool>,
}

#[derive(Deserialize)]
struct Golden {
    reference: String,
    players: Vec<Player>,
    expected: Vec<Expected>,
}

struct TempDir(PathBuf);

impl TempDir {
    fn new(name: &str) -> Self {
        let dir =
            std::env::temp_dir().join(format!("vigilansee-engine-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        Self(dir)
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn path(relative: &str) -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join(relative)
}

fn reference() -> ScoringReference {
    ScoringReference::load(&path(REFERENCE)).unwrap_or_else(|e| panic!("{e}"))
}

fn golden() -> Golden {
    let text = std::fs::read_to_string(path(GOLDEN)).unwrap_or_else(|e| panic!("{e}"));
    serde_json::from_str(&text).unwrap_or_else(|e| panic!("{e}"))
}

fn key() -> IdKey {
    IdKey::new(vec![5u8; 32]).unwrap_or_else(|e| panic!("{e}"))
}

/// Demo `i` of player `label`: one player per map, as in the fixture.
fn demo(label: &str, i: usize) -> DemoHash {
    DemoHash::of_bytes(format!("{label} map {i}").as_bytes())
}

/// Stores every player's maps, map 0 first, players interleaved.
fn fill(store: &SqliteStore, golden: &Golden) {
    let most = golden
        .players
        .iter()
        .map(|p| p.maps.len())
        .max()
        .unwrap_or(0);
    for i in 0..most {
        for p in &golden.players {
            let Some(vectors) = p.maps.get(i) else {
                continue;
            };
            let map = MapRecord {
                demo: demo(&p.label, i),
                map: None,
            };
            let player = StoredPlayer {
                player: key().player(&p.label),
                name: Some(p.label.clone()),
                vectors: vectors.clone(),
            };
            store
                .put_map(&map, &[player])
                .unwrap_or_else(|e| panic!("{e}"));
        }
    }
}

#[test]
fn the_reference_file_loads_with_the_settled_rules() {
    let r = reference();
    // experiments/full_dataset_all/SUMMARY.md on exp/full-dataset-all: profile size 2, cut 0.95.
    assert_eq!(r.profile_size(), 2);
    assert_eq!(r.flag_cut(), 0.95);
    assert!(r.genuine() > 1000);
    assert_eq!(r.version(), golden().reference);
}

#[test]
fn scores_match_the_research_code() {
    let golden = golden();
    let dir = TempDir::new("golden");
    let store = SqliteStore::open(&dir.0).unwrap_or_else(|e| panic!("{e}"));
    fill(&store, &golden);
    let reference = reference();
    let mut scored = 0;
    for e in &golden.expected {
        let records = score_demo(&store, &demo(&e.label, e.map), &reference)
            .unwrap_or_else(|err| panic!("{err}"));
        assert_eq!(records.len(), 1);
        let at = format!("{} map {}", e.label, e.map);
        match (&records[0].outcome, e.status.as_str()) {
            (Outcome::NoHistory { earlier_maps }, "no_history") => {
                assert_eq!(Some(*earlier_maps), e.earlier_maps, "{at}");
            }
            (
                Outcome::Scored {
                    profile,
                    distance,
                    typicality,
                    score,
                    flagged,
                },
                "scored",
            ) => {
                let want: Vec<DemoHash> = e
                    .profile
                    .iter()
                    .flatten()
                    .map(|&i| demo(&e.label, i))
                    .collect();
                assert_eq!(profile, &want, "{at}");
                let d = e.distance.unwrap_or(f64::NAN);
                assert!(
                    (distance - d).abs() <= TOLERANCE * d.abs(),
                    "{at}: {distance} vs {d}"
                );
                assert_eq!(Some(*typicality), e.typicality, "{at}");
                assert_eq!(*score, 1.0 - typicality, "{at}");
                assert_eq!(Some(*flagged), e.flagged, "{at}");
                scored += 1;
            }
            (got, want) => panic!("{at}: {got:?}, expected {want}"),
        }
    }
    assert_eq!(scored, 8);
}

#[test]
fn a_player_with_no_history_gets_no_score() {
    let golden = golden();
    let dir = TempDir::new("nohistory");
    let store = SqliteStore::open(&dir.0).unwrap_or_else(|e| panic!("{e}"));
    let first = &golden.players[0];
    let map = MapRecord {
        demo: demo(&first.label, 0),
        map: None,
    };
    let player = StoredPlayer {
        player: key().player(&first.label),
        name: None,
        vectors: first.maps[0].clone(),
    };
    store
        .put_map(&map, &[player])
        .unwrap_or_else(|e| panic!("{e}"));
    let stored = score_and_store(&store, &map.demo, &reference()).unwrap_or_else(|e| panic!("{e}"));
    assert_eq!(stored[0].outcome, Outcome::NoHistory { earlier_maps: 0 });
    assert_eq!(
        store.scores(&map.demo).unwrap_or_else(|e| panic!("{e}")),
        stored
    );
}

#[test]
fn scoring_is_deterministic() {
    let golden = golden();
    let reference = reference();
    let mut runs = vec![];
    for run in 0..2 {
        let dir = TempDir::new(&format!("det{run}"));
        let store = SqliteStore::open(&dir.0).unwrap_or_else(|e| panic!("{e}"));
        fill(&store, &golden);
        let mut all = vec![];
        for map in store.demos().unwrap_or_else(|e| panic!("{e}")) {
            all.extend(score_demo(&store, &map.demo, &reference).unwrap_or_else(|e| panic!("{e}")));
        }
        runs.push(format!("{all:?}"));
    }
    assert_eq!(runs[0], runs[1]);
}

#[test]
fn after_a_purge_the_profile_skips_the_purged_map() {
    let golden = golden();
    let dir = TempDir::new("purge");
    let store = SqliteStore::open(&dir.0).unwrap_or_else(|e| panic!("{e}"));
    fill(&store, &golden);
    let reference = reference();
    let label = &golden.players[0].label;
    let last = demo(label, 3);
    score_and_store(&store, &last, &reference).unwrap_or_else(|e| panic!("{e}"));
    let report = store
        .purge(&demo(label, 2))
        .unwrap_or_else(|e| panic!("{e}"));
    assert_eq!(report.to_rescore, vec![last.clone()]);
    assert!(
        store
            .scores(&last)
            .unwrap_or_else(|e| panic!("{e}"))
            .is_empty()
    );
    let again = score_and_store(&store, &last, &reference).unwrap_or_else(|e| panic!("{e}"));
    match &again[0].outcome {
        Outcome::Scored { profile, .. } => {
            assert_eq!(profile, &vec![demo(label, 1), demo(label, 0)]);
        }
        other => panic!("{other:?}"),
    }
}

/// One player, maps A then B. B has one earlier map, too few for a profile. Purging A puts B back
/// in the rescore list, and scoring it again counts 0 earlier maps.
#[test]
fn after_a_purge_a_no_history_count_reflects_the_history_left() {
    let golden = golden();
    let dir = TempDir::new("purge-no-history");
    let store = SqliteStore::open(&dir.0).unwrap_or_else(|e| panic!("{e}"));
    let reference = reference();
    let p = &golden.players[0];
    let (a, b) = (demo(&p.label, 0), demo(&p.label, 1));
    for (d, vectors) in [(&a, &p.maps[0]), (&b, &p.maps[1])] {
        let map = MapRecord {
            demo: d.clone(),
            map: None,
        };
        let player = StoredPlayer {
            player: key().player(&p.label),
            name: None,
            vectors: vectors.clone(),
        };
        store
            .put_map(&map, &[player])
            .unwrap_or_else(|e| panic!("{e}"));
        score_and_store(&store, d, &reference).unwrap_or_else(|e| panic!("{e}"));
    }
    let count = |d: &DemoHash| match &store.scores(d).unwrap_or_else(|e| panic!("{e}"))[..] {
        [one] => match one.outcome {
            Outcome::NoHistory { earlier_maps } => Some(earlier_maps),
            Outcome::Scored { .. } => panic!("{one:?}"),
        },
        [] => None,
        more => panic!("{more:?}"),
    };
    assert_eq!(count(&b), Some(1));

    let report = store.purge(&a).unwrap_or_else(|e| panic!("{e}"));
    assert_eq!(report.to_rescore, vec![b.clone()]);
    assert_eq!(count(&b), None);
    for d in &report.to_rescore {
        score_and_store(&store, d, &reference).unwrap_or_else(|e| panic!("{e}"));
    }
    assert_eq!(count(&b), Some(0));
}

#[test]
fn a_missing_or_bad_reference_is_refused() {
    assert!(ScoringReference::load(Path::new("no/such/reference.json")).is_err());
    assert!(ScoringReference::from_json("{}").is_err());
    let text = std::fs::read_to_string(path(REFERENCE)).unwrap_or_else(|e| panic!("{e}"));
    let mut value: serde_json::Value =
        serde_json::from_str(&text).unwrap_or_else(|e| panic!("{e}"));
    value["profile"]["genuine"] = serde_json::json!([]);
    assert!(ScoringReference::from_json(&value.to_string()).is_err());
    value["format"] = serde_json::json!(2);
    assert!(ScoringReference::from_json(&value.to_string()).is_err());
}

#[test]
fn an_unknown_demo_is_an_error_not_an_empty_score() {
    let dir = TempDir::new("unknown");
    let store = SqliteStore::open(&dir.0).unwrap_or_else(|e| panic!("{e}"));
    assert!(score_demo(&store, &DemoHash::of_bytes(b"x"), &reference()).is_err());
}

#[test]
fn demos_stored_without_scores_are_scored_once() {
    let golden = golden();
    let dir = TempDir::new("unscored");
    let store = SqliteStore::open(&dir.0).unwrap_or_else(|e| panic!("{e}"));
    fill(&store, &golden);
    let reference = reference();
    let demos = store.demos().unwrap_or_else(|e| panic!("{e}")).len();
    assert_eq!(
        score_unscored(&store, &reference).unwrap_or_else(|e| panic!("{e}")),
        demos
    );
    assert_eq!(
        score_unscored(&store, &reference).unwrap_or_else(|e| panic!("{e}")),
        0
    );
}
