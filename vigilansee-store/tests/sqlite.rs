//! The SQLite store against the `Storage` contract.

use std::path::PathBuf;
use vigilansee_features::tick::TickVectors;
use vigilansee_store::{
    DemoHash, IdKey, MapRecord, Outcome, PlayerId, ScoreRecord, SqliteStore, Storage, StoredPlayer,
    Vectors,
};

struct TempDir(PathBuf);

impl TempDir {
    fn new(name: &str) -> Self {
        let dir =
            std::env::temp_dir().join(format!("vigilansee-store-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        Self(dir)
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn key() -> IdKey {
    IdKey::new(vec![3u8; 32]).unwrap_or_else(|e| panic!("{e}"))
}

fn demo(n: u8) -> DemoHash {
    DemoHash::of_bytes(&[n])
}

fn vectors(x: f64) -> Vectors {
    Vectors {
        habits_buy: vec![Some(x), None],
        tick: TickVectors {
            inspect: vec![1, 2],
            jump: vec![3],
            movement: vec![0; 4],
        },
    }
}

fn player(id: &PlayerId, x: f64) -> StoredPlayer {
    StoredPlayer {
        player: id.clone(),
        name: Some(format!("name {x}")),
        vectors: vectors(x),
    }
}

fn put(store: &SqliteStore, n: u8, players: &[StoredPlayer]) -> bool {
    let map = MapRecord {
        demo: demo(n),
        map: Some("de_test".into()),
    };
    store
        .put_map(&map, players)
        .unwrap_or_else(|e| panic!("{e}"))
}

fn scored(d: &DemoHash, p: &PlayerId, profile: Vec<DemoHash>) -> ScoreRecord {
    ScoreRecord {
        demo: d.clone(),
        player: p.clone(),
        reference: "test".into(),
        outcome: Outcome::Scored {
            profile,
            distance: 0.1 + 0.2,
            typicality: 0.25,
            score: 0.75,
            flagged: false,
        },
    }
}

#[test]
fn put_map_is_idempotent_and_keeps_the_vectors_exactly() {
    let dir = TempDir::new("put");
    let store = SqliteStore::open(&dir.0).unwrap_or_else(|e| panic!("{e}"));
    let a = key().player("1");
    let x = 0.1 + 0.2; // not a short decimal
    assert!(put(&store, 1, &[player(&a, x)]));
    assert!(!put(&store, 1, &[player(&a, 9.0)]));
    let (_, players) = store
        .map(&demo(1))
        .unwrap_or_else(|e| panic!("{e}"))
        .unwrap_or_else(|| panic!("stored"));
    assert_eq!(players, vec![player(&a, x)]);
    assert_eq!(store.demos().unwrap_or_else(|e| panic!("{e}")).len(), 1);
}

#[test]
fn earlier_maps_come_most_recent_first_and_exclude_later_ones() {
    let dir = TempDir::new("earlier");
    let store = SqliteStore::open(&dir.0).unwrap_or_else(|e| panic!("{e}"));
    let a = key().player("1");
    let b = key().player("2");
    put(&store, 1, &[player(&a, 1.0)]);
    put(&store, 2, &[player(&b, 2.0)]);
    put(&store, 3, &[player(&a, 3.0), player(&b, 3.0)]);
    put(&store, 4, &[player(&a, 4.0)]);
    put(&store, 5, &[player(&a, 5.0)]);
    let got = store
        .earlier(&a, &demo(4), 2)
        .unwrap_or_else(|e| panic!("{e}"));
    assert_eq!(got, vec![(demo(3), vectors(3.0)), (demo(1), vectors(1.0))]);
    assert_eq!(
        store
            .earlier_count(&a, &demo(4))
            .unwrap_or_else(|e| panic!("{e}")),
        2
    );
    assert_eq!(
        store
            .earlier_count(&a, &demo(1))
            .unwrap_or_else(|e| panic!("{e}")),
        0
    );
    assert!(store.earlier(&a, &demo(9), 2).is_err());
}

#[test]
fn scores_round_trip_and_are_replaced_per_demo() {
    let dir = TempDir::new("scores");
    let store = SqliteStore::open(&dir.0).unwrap_or_else(|e| panic!("{e}"));
    let a = key().player("1");
    let b = key().player("2");
    put(&store, 1, &[player(&a, 1.0)]);
    put(&store, 2, &[player(&a, 2.0)]);
    put(&store, 3, &[player(&a, 3.0), player(&b, 3.0)]);
    let none = ScoreRecord {
        demo: demo(3),
        player: b.clone(),
        reference: "test".into(),
        outcome: Outcome::NoHistory { earlier_maps: 0 },
    };
    let mut records = vec![scored(&demo(3), &a, vec![demo(2), demo(1)]), none];
    records.sort_by(|x, y| x.player.cmp(&y.player));
    store
        .put_scores(&demo(3), &records)
        .unwrap_or_else(|e| panic!("{e}"));
    store
        .put_scores(&demo(3), &records)
        .unwrap_or_else(|e| panic!("{e}"));
    assert_eq!(
        store.scores(&demo(3)).unwrap_or_else(|e| panic!("{e}")),
        records
    );
    assert!(store.put_scores(&demo(2), &records).is_err());
    assert!(store.put_scores(&demo(9), &[]).is_err());
}

#[test]
fn purge_removes_the_demo_its_vectors_its_scores_and_scores_that_used_it() {
    let dir = TempDir::new("purge");
    let store = SqliteStore::open(&dir.0).unwrap_or_else(|e| panic!("{e}"));
    let a = key().player("1");
    let b = key().player("2");
    put(&store, 1, &[player(&a, 1.0)]);
    put(&store, 2, &[player(&a, 2.0), player(&b, 2.0)]);
    put(&store, 3, &[player(&a, 3.0)]);
    store
        .put_scores(&demo(2), &[scored(&demo(2), &a, vec![demo(1)])])
        .unwrap_or_else(|e| panic!("{e}"));
    store
        .put_scores(&demo(3), &[scored(&demo(3), &a, vec![demo(2), demo(1)])])
        .unwrap_or_else(|e| panic!("{e}"));

    let report = store.purge(&demo(2)).unwrap_or_else(|e| panic!("{e}"));
    assert_eq!(report.demos, 1);
    assert_eq!(report.players, 2);
    assert_eq!(report.scores, 1);
    assert_eq!(report.dependent_scores, 1);
    assert_eq!(report.to_rescore, vec![demo(3)]);
    assert!(
        store
            .map(&demo(2))
            .unwrap_or_else(|e| panic!("{e}"))
            .is_none()
    );
    assert!(
        store
            .scores(&demo(2))
            .unwrap_or_else(|e| panic!("{e}"))
            .is_empty()
    );
    assert!(
        store
            .scores(&demo(3))
            .unwrap_or_else(|e| panic!("{e}"))
            .is_empty()
    );
    assert_eq!(
        store
            .earlier(&a, &demo(3), 5)
            .unwrap_or_else(|e| panic!("{e}")),
        vec![(demo(1), vectors(1.0))]
    );
    // Purging twice, or a demo never stored, removes nothing.
    assert_eq!(
        store.purge(&demo(2)).unwrap_or_else(|e| panic!("{e}")),
        Default::default()
    );
}

#[test]
fn purge_puts_later_no_history_rows_of_its_players_back_in_the_rescore_list() {
    let dir = TempDir::new("purge-no-history");
    let store = SqliteStore::open(&dir.0).unwrap_or_else(|e| panic!("{e}"));
    let a = key().player("1");
    let b = key().player("2");
    put(&store, 1, &[player(&a, 1.0)]);
    put(&store, 2, &[player(&a, 2.0), player(&b, 2.0)]);
    put(&store, 3, &[player(&b, 3.0)]);
    let no_history = |d: &DemoHash, p: &PlayerId, earlier_maps| ScoreRecord {
        demo: d.clone(),
        player: p.clone(),
        reference: "test".into(),
        outcome: Outcome::NoHistory { earlier_maps },
    };
    store
        .put_scores(&demo(1), &[no_history(&demo(1), &a, 0)])
        .unwrap_or_else(|e| panic!("{e}"));
    store
        .put_scores(
            &demo(2),
            &[no_history(&demo(2), &a, 1), no_history(&demo(2), &b, 0)],
        )
        .unwrap_or_else(|e| panic!("{e}"));
    // Player b is not on map 1: its rows do not depend on it.
    store
        .put_scores(&demo(3), &[no_history(&demo(3), &b, 1)])
        .unwrap_or_else(|e| panic!("{e}"));

    let report = store.purge(&demo(1)).unwrap_or_else(|e| panic!("{e}"));
    assert_eq!(report.scores, 1);
    assert_eq!(report.dependent_scores, 1);
    assert_eq!(report.to_rescore, vec![demo(2)]);
    assert_eq!(
        store.scores(&demo(2)).unwrap_or_else(|e| panic!("{e}")),
        vec![no_history(&demo(2), &b, 0)]
    );
    assert_eq!(
        store.scores(&demo(3)).unwrap_or_else(|e| panic!("{e}")),
        vec![no_history(&demo(3), &b, 1)]
    );
    assert_eq!(
        store
            .earlier_count(&a, &demo(2))
            .unwrap_or_else(|e| panic!("{e}")),
        0
    );
}

#[test]
fn the_file_is_reopened_and_read_only_mode_reads_it() {
    let dir = TempDir::new("reopen");
    let a = key().player("1");
    {
        let store = SqliteStore::open(&dir.0).unwrap_or_else(|e| panic!("{e}"));
        put(&store, 1, &[player(&a, 1.0)]);
    }
    let store = SqliteStore::open(&dir.0).unwrap_or_else(|e| panic!("{e}"));
    assert_eq!(store.demos().unwrap_or_else(|e| panic!("{e}")).len(), 1);
    let reader = SqliteStore::open_read_only(&dir.0).unwrap_or_else(|e| panic!("{e}"));
    assert_eq!(reader.demos().unwrap_or_else(|e| panic!("{e}")).len(), 1);
    assert!(SqliteStore::open_read_only(&dir.0.join("missing")).is_err());
}

#[test]
fn no_raw_steamid_reaches_the_file() {
    let dir = TempDir::new("raw");
    let steamid = "76500000000000042"; // not a real account: 765 prefix with a made-up tail
    {
        let store = SqliteStore::open(&dir.0).unwrap_or_else(|e| panic!("{e}"));
        put(&store, 1, &[player(&key().player(steamid), 1.0)]);
    }
    let bytes = std::fs::read(dir.0.join(vigilansee_store::sqlite::FILE_NAME))
        .unwrap_or_else(|e| panic!("{e}"));
    let wal = std::fs::read(
        dir.0
            .join(format!("{}-wal", vigilansee_store::sqlite::FILE_NAME)),
    )
    .unwrap_or_default();
    let needle = steamid.as_bytes();
    for data in [&bytes, &wal] {
        assert!(!data.windows(needle.len()).any(|w| w == needle));
    }
}
