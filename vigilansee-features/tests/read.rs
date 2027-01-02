//! Reading a small synthetic ticks table and fingerprint file, and the errors on bad files.
//! No demo and no network; the SteamIDs are fake.

use arrow::array::{ArrayRef, BooleanArray, Float32Array, Float64Array, Int16Array, Int32Array};
use arrow::array::{RecordBatch, StringArray};
use arrow::datatypes::{Field, Schema};
use parquet::arrow::ArrowWriter;
use std::path::Path;
use std::sync::Arc;
use vigilansee_features::{FINGERPRINT_COLUMNS, FeatureError, map_vectors};

fn write(path: &Path, columns: Vec<(&str, ArrayRef)>) {
    let fields: Vec<Field> = columns
        .iter()
        .map(|(n, a)| Field::new(*n, a.data_type().clone(), true))
        .collect();
    let batch = RecordBatch::try_new(
        Arc::new(Schema::new(fields)),
        columns.into_iter().map(|(_, a)| a).collect(),
    )
    .unwrap_or_else(|e| panic!("{e}"));
    let file = std::fs::File::create(path).unwrap_or_else(|e| panic!("{e}"));
    let mut w = ArrowWriter::try_new(file, batch.schema(), None).unwrap_or_else(|e| panic!("{e}"));
    w.write(&batch).unwrap_or_else(|e| panic!("{e}"));
    w.close().unwrap_or_else(|e| panic!("{e}"));
}

/// Player "1": ticks 0 to 3, freeze at 0, live after, a jump press at tick 2, an inspect at 3,
/// running forward. Player "2": one tick.
fn ticks(path: &Path) {
    let sid = ["1", "1", "1", "1", "2"];
    let tick = [0, 1, 2, 3, 0];
    let phase = ["freeze", "live", "live", "live", "freeze"];
    let b = |v: [bool; 5]| -> ArrayRef { Arc::new(BooleanArray::from(v.to_vec())) };
    let f = |v: [f32; 5]| -> ArrayRef { Arc::new(Float32Array::from(v.to_vec())) };
    write(
        path,
        vec![
            ("steamid", Arc::new(StringArray::from(sid.to_vec()))),
            ("tick", Arc::new(Int32Array::from(tick.to_vec()))),
            ("round", Arc::new(Int16Array::from(vec![0i16; 5]))),
            ("phase", Arc::new(StringArray::from(phase.to_vec()))),
            ("alive", b([true; 5])),
            ("vx", f([250.0; 5])),
            ("vy", f([0.0; 5])),
            ("yaw", f([0.0; 5])),
            ("btn_inspect", b([false, false, false, true, false])),
            ("btn_jump", b([false, false, true, false, false])),
            ("btn_scroll_jump", b([false; 5])),
        ],
    );
}

fn fingerprint(path: &Path) {
    let mut columns: Vec<(&str, ArrayRef)> = vec![
        ("player", Arc::new(StringArray::from(vec!["1", "3"]))),
        ("name", Arc::new(StringArray::from(vec![Some("one"), None]))),
    ];
    for c in FINGERPRINT_COLUMNS {
        columns.push((c, Arc::new(Float64Array::from(vec![Some(1.5), None]))));
    }
    write(path, columns);
}

fn folder(name: &str) -> std::path::PathBuf {
    let dir =
        std::env::temp_dir().join(format!("vigilansee-features-{name}-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap_or_else(|e| panic!("{e}"));
    dir
}

#[test]
fn vectors_of_a_synthetic_map() {
    let dir = folder("ok");
    ticks(&dir.join("ticks.parquet"));
    fingerprint(&dir.join("fingerprint.parquet"));
    let map = map_vectors(&dir.join("ticks.parquet"), &dir.join("fingerprint.parquet"))
        .unwrap_or_else(|e| panic!("{e}"));
    // Player "3" is in the fingerprint but not in the ticks table; "2" is not in the roster.
    assert_eq!(map.players.len(), 1);
    let p = &map.players[0];
    assert_eq!((p.steamid.as_str(), p.name.as_deref()), ("1", Some("one")));
    assert_eq!(p.vectors.habits_buy[0], Some(1.5));
    assert_eq!(p.vectors.tick.jump[16], 1); // one spacebar press
    // First inspect 3 ticks after the round start: the [0, 1) s bin; no round without one.
    assert_eq!(
        (p.vectors.tick.inspect[0], p.vectors.tick.inspect[20]),
        (1, 0)
    );
    // Live ticks 1 to 3 are contiguous; tick 1 follows a freeze tick, so states exist at 2 and 3:
    // one transition, running straight forward (state 18) to itself.
    assert_eq!(p.vectors.tick.movement.iter().sum::<i64>(), 1);
    assert_eq!(p.vectors.tick.movement[18 * 27 + 18], 1);
    let _ = std::fs::remove_dir_all(dir);
}

#[test]
fn bad_files_are_errors() {
    let dir = folder("bad");
    let missing = map_vectors(&dir.join("ticks.parquet"), &dir.join("fingerprint.parquet"));
    assert!(matches!(missing, Err(FeatureError::Io { .. })));
    std::fs::write(dir.join("ticks.parquet"), b"not parquet").unwrap_or_else(|e| panic!("{e}"));
    let junk = map_vectors(&dir.join("ticks.parquet"), &dir.join("fingerprint.parquet"));
    assert!(matches!(junk, Err(FeatureError::Read { .. })));
    // A ticks table without the alive column.
    write(
        &dir.join("ticks.parquet"),
        vec![("steamid", Arc::new(StringArray::from(vec!["1"])))],
    );
    let layout = map_vectors(&dir.join("ticks.parquet"), &dir.join("fingerprint.parquet"));
    assert!(matches!(layout, Err(FeatureError::Layout { .. })));
    let _ = std::fs::remove_dir_all(dir);
}

#[test]
fn a_column_of_the_wrong_type_is_an_error() {
    let dir = folder("type");
    ticks(&dir.join("ticks.parquet"));
    let mut columns: Vec<(&str, ArrayRef)> = vec![
        ("player", Arc::new(StringArray::from(vec!["1"]))),
        ("name", Arc::new(StringArray::from(vec!["one"]))),
    ];
    for c in FINGERPRINT_COLUMNS {
        columns.push((c, Arc::new(StringArray::from(vec!["x"]))));
    }
    write(&dir.join("fingerprint.parquet"), columns);
    let result = map_vectors(&dir.join("ticks.parquet"), &dir.join("fingerprint.parquet"));
    assert!(matches!(result, Err(FeatureError::Layout { .. })));
    let _ = std::fs::remove_dir_all(dir);
}
