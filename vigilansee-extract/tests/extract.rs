//! Schemas, the Parquet round trip and the error paths of `extract`, without a real demo.

use parquet::arrow::arrow_reader::ParquetRecordBatchReaderBuilder;
use std::fs::File;
use std::path::PathBuf;
use vigilansee_extract::write::{demo_schema, events_schema, ticks_schema, write_parquet};
use vigilansee_extract::{DemoId, ExtractError, extract, is_complete};

/// A fresh folder under the system temp folder, removed when dropped.
struct TempDir(PathBuf);

impl TempDir {
    fn new(name: &str) -> Self {
        let dir =
            std::env::temp_dir().join(format!("vigilansee-extract-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        Self(dir)
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn describe(schema: &arrow::datatypes::Schema) -> Vec<String> {
    schema
        .fields()
        .iter()
        .map(|f| {
            format!(
                "{} {}{}",
                f.name(),
                f.data_type(),
                if f.is_nullable() { "" } else { " not null" }
            )
        })
        .collect()
}

#[test]
fn the_schemas_are_those_of_schema_py() {
    let d = "Dictionary(Int32, Utf8)";
    let ticks = describe(&ticks_schema());
    assert_eq!(ticks.len(), 46);
    assert_eq!(
        &ticks[..6],
        &[
            format!("demo_id {d} not null"),
            "tick Int32 not null".to_string(),
            "round Int16 not null".to_string(),
            format!("phase {d} not null"),
            format!("steamid {d} not null"),
            format!("side {d} not null"),
        ]
    );
    assert_eq!(ticks[6], "x Float32");
    assert_eq!(ticks[14], "btn_forward Boolean not null");
    assert_eq!(ticks[26], "btn_scroll_jump Boolean not null");
    assert_eq!(ticks[27], format!("weapon {d}"));
    assert_eq!(ticks[28], "ammo Int16");
    assert_eq!(ticks[33], "legacy_btn_forward Boolean not null");
    assert_eq!(ticks[45], "has_command Boolean not null");
    let events = describe(&events_schema());
    assert_eq!(
        events,
        vec![
            format!("demo_id {d} not null"),
            "tick Int32 not null".into(),
            "round Int16 not null".into(),
            format!("type {d} not null"),
            format!("steamid {d}"),
            format!("target_steamid {d}"),
            format!("weapon {d}"),
            format!("prev_weapon {d}"),
            "headshot Boolean".into(),
            format!("hitgroup {d}"),
            "damage Int16".into(),
            format!("detail {d}"),
        ]
    );
    let demo = describe(&demo_schema());
    assert_eq!(demo.len(), 13);
    assert_eq!(demo[3], "part Int8 not null");
    assert_eq!(demo[5], "tickrate Int16 not null");
    assert_eq!(demo[12], format!("missing_buttons {d}"));
}

#[test]
fn parquet_round_trip_keeps_schema_and_values() {
    use arrow::array::{
        Array, ArrayRef, BooleanArray, DictionaryArray, Int16Array, Int32Array, RecordBatch,
        StringArray,
    };
    use arrow::datatypes::Int32Type;
    use std::sync::Arc;
    let tmp = TempDir::new("roundtrip");
    let dict = |v: Vec<Option<&str>>| -> ArrayRef {
        Arc::new(v.into_iter().collect::<DictionaryArray<Int32Type>>())
    };
    let columns: Vec<ArrayRef> = vec![
        dict(vec![Some("m__d"); 2]),
        Arc::new(Int32Array::from(vec![5, 9])),
        Arc::new(Int16Array::from(vec![0, 1])),
        dict(vec![Some("shot"), Some("kill")]),
        dict(vec![Some("100"), None]),
        dict(vec![None, Some("20")]),
        dict(vec![Some("weapon_ak47"), Some("ak47")]),
        dict(vec![None, None]),
        Arc::new(BooleanArray::from(vec![None, Some(true)])),
        dict(vec![None, None]),
        Arc::new(Int16Array::from(vec![None, Some(100)])),
        dict(vec![None, None]),
    ];
    let batch = RecordBatch::try_new(events_schema(), columns).unwrap();
    let path = tmp.0.join("events.parquet");
    write_parquet(&batch, "events", &path).unwrap();
    let reader = ParquetRecordBatchReaderBuilder::try_new(File::open(&path).unwrap())
        .unwrap()
        .build()
        .unwrap();
    let back: Vec<RecordBatch> = reader.map(Result::unwrap).collect();
    assert_eq!(back.len(), 1);
    assert_eq!(describe(&back[0].schema()), describe(&events_schema()));
    let steamid = back[0]
        .column(4)
        .as_any()
        .downcast_ref::<DictionaryArray<Int32Type>>()
        .unwrap();
    let values = steamid
        .values()
        .as_any()
        .downcast_ref::<StringArray>()
        .unwrap();
    assert_eq!(values.value(steamid.keys().value(0) as usize), "100");
    assert!(steamid.is_null(1));
}

#[test]
fn a_missing_file_is_an_io_error() {
    let tmp = TempDir::new("missing");
    let err = extract(&tmp.0.join("match/none.dem"), &tmp.0.join("out")).unwrap_err();
    assert!(matches!(err, ExtractError::Io { .. }), "{err}");
}

#[test]
fn a_held_out_demo_is_refused_before_it_is_read() {
    let tmp = TempDir::new("heldout");
    let err = extract(
        &tmp.0.join("pgl-major-singapore-2026-x/a.dem"),
        &tmp.0.join("out"),
    )
    .unwrap_err();
    assert!(matches!(err, ExtractError::HeldOut(_)), "{err}");
}

#[test]
fn a_corrupt_demo_is_an_error_and_writes_nothing() {
    let tmp = TempDir::new("corrupt");
    let out = tmp.0.join("out");
    for (name, bytes) in [
        ("empty", vec![]),
        (
            "junk",
            (0..4096u32)
                .map(|i| (i.wrapping_mul(2_654_435_761) >> 13) as u8)
                .collect::<Vec<u8>>(),
        ),
        (
            "magic-only",
            b"PBDEMS2\0\x10\0\0\0\0\0\0\0garbage after the header".to_vec(),
        ),
    ] {
        let demo = tmp.0.join("match").join(format!("{name}.dem"));
        std::fs::create_dir_all(demo.parent().unwrap()).unwrap();
        std::fs::write(&demo, bytes).unwrap();
        let err = extract(&demo, &out).unwrap_err();
        assert!(
            matches!(err, ExtractError::Parse(_) | ExtractError::Panic(_)),
            "{name}: {err}"
        );
        assert!(!is_complete(&DemoId::of(&demo).unwrap(), &out), "{name}");
    }
    assert!(
        !out.exists(),
        "nothing is written before the tables are built"
    );
}

/// `ammo` (ticks), `damage` and `headshot` (events) keep their nulls through the Parquet round
/// trip, next to real zeros and `false`. The files carry no pandas metadata, so pandas reads these
/// columns as float64 and object (see the README).
#[test]
fn nulls_in_ammo_damage_and_headshot_survive_the_round_trip() {
    use arrow::array::{Array, ArrayRef, BooleanArray, Int16Array, RecordBatch, StringArray};
    use arrow::compute::cast;
    use arrow::datatypes::SchemaRef;
    use std::sync::Arc;
    let tmp = TempDir::new("nulls");
    let rows = 4;
    // Every other column holds the text "0" cast to its type: a valid value in each schema.
    let batch = |schema: SchemaRef, set: &[(&str, ArrayRef)]| -> RecordBatch {
        let zeros = StringArray::from(vec!["0"; rows]);
        let columns = schema
            .fields()
            .iter()
            .map(|f| match set.iter().find(|(name, _)| name == f.name()) {
                Some((_, array)) => array.clone(),
                None => cast(&zeros, f.data_type()).unwrap(),
            })
            .collect();
        RecordBatch::try_new(schema, columns).unwrap()
    };
    let ammo: ArrayRef = Arc::new(Int16Array::from(vec![Some(30), None, Some(0), None]));
    let damage: ArrayRef = Arc::new(Int16Array::from(vec![None, Some(0), Some(27), None]));
    let headshot: ArrayRef = Arc::new(BooleanArray::from(vec![
        None,
        Some(false),
        None,
        Some(true),
    ]));
    let cases = [
        (
            "ticks",
            batch(ticks_schema(), &[("ammo", ammo.clone())]),
            vec![("ammo", ammo)],
        ),
        (
            "events",
            batch(
                events_schema(),
                &[("damage", damage.clone()), ("headshot", headshot.clone())],
            ),
            vec![("damage", damage), ("headshot", headshot)],
        ),
    ];
    for (table, written, expected) in cases {
        let path = tmp.0.join(format!("{table}.parquet"));
        write_parquet(&written, table, &path).unwrap();
        let builder = ParquetRecordBatchReaderBuilder::try_new(File::open(&path).unwrap()).unwrap();
        assert!(
            !builder.schema().metadata().contains_key("pandas"),
            "{table}: pandas metadata"
        );
        let back: Vec<RecordBatch> = builder.build().unwrap().map(Result::unwrap).collect();
        assert_eq!(back.len(), 1);
        for (name, array) in expected {
            let column = back[0].column_by_name(name).unwrap();
            assert_eq!(column.data_type(), array.data_type(), "{table}.{name}");
            assert_eq!(column.null_count(), 2, "{table}.{name}");
            assert_eq!(column.as_ref(), array.as_ref(), "{table}.{name}");
        }
    }
}
