//! The three tables as Arrow record batches with the schemas of `ml/ticks/schema.py`, written as
//! zstd Parquet with the same column options as `schema.write_arrow`.

use crate::error::{ExtractError, io};
use crate::fingerprint::{BUY, Fingerprint, HABITS};
use crate::frame::Strs;
use crate::transform::{BUTTONS, Demo, Event, TICKRATE, Tables, Ticks};
use arrow::array::{
    ArrayRef, BooleanArray, DictionaryArray, Float32Array, Float64Array, Int8Array, Int16Array,
    Int32Array, RecordBatch, StringArray,
};
use arrow::datatypes::{DataType, Field, Int32Type, Schema, SchemaRef};
use parquet::arrow::ArrowWriter;
use parquet::basic::{Compression, Encoding, ZstdLevel};
use parquet::file::properties::WriterProperties;
use parquet::schema::types::ColumnPath;
use std::collections::HashMap;
use std::fs::File;
use std::path::Path;
use std::sync::Arc;

/// `pa.dictionary(pa.int32(), pa.string())`.
fn dict() -> DataType {
    DataType::Dictionary(Box::new(DataType::Int32), Box::new(DataType::Utf8))
}

fn field(name: &str, data_type: DataType, nullable: bool) -> Field {
    Field::new(name, data_type, nullable)
}

/// `TICKS` of schema.py.
pub fn ticks_schema() -> SchemaRef {
    let mut fields = vec![
        field("demo_id", dict(), false),
        field("tick", DataType::Int32, false),
        field("round", DataType::Int16, false),
        field("phase", dict(), false),
        field("steamid", dict(), false),
        field("side", dict(), false),
    ];
    for c in ["x", "y", "z", "vx", "vy", "vz", "pitch", "yaw"] {
        fields.push(field(c, DataType::Float32, true));
    }
    for b in BUTTONS {
        fields.push(field(&format!("btn_{b}"), DataType::Boolean, false));
    }
    fields.push(field("weapon", dict(), true));
    fields.push(field("ammo", DataType::Int16, true));
    for c in ["alive", "airborne", "ducking", "walking"] {
        fields.push(field(c, DataType::Boolean, false));
    }
    for b in &BUTTONS[..12] {
        fields.push(field(&format!("legacy_btn_{b}"), DataType::Boolean, false));
    }
    fields.push(field("has_command", DataType::Boolean, false));
    Arc::new(Schema::new(fields))
}

/// `EVENTS` of schema.py.
pub fn events_schema() -> SchemaRef {
    Arc::new(Schema::new(vec![
        field("demo_id", dict(), false),
        field("tick", DataType::Int32, false),
        field("round", DataType::Int16, false),
        field("type", dict(), false),
        field("steamid", dict(), true),
        field("target_steamid", dict(), true),
        field("weapon", dict(), true),
        field("prev_weapon", dict(), true),
        field("headshot", DataType::Boolean, true),
        field("hitgroup", dict(), true),
        field("damage", DataType::Int16, true),
        field("detail", dict(), true),
    ]))
}

/// `DEMO` of schema.py.
pub fn demo_schema() -> SchemaRef {
    Arc::new(Schema::new(vec![
        field("demo_id", dict(), false),
        field("match", dict(), false),
        field("map_game", dict(), false),
        field("part", DataType::Int8, false),
        field("map", dict(), true),
        field("tickrate", DataType::Int16, false),
        field("played_on", dict(), true),
        field("n_ticks", DataType::Int32, false),
        field("steamid", dict(), false),
        field("name", dict(), true),
        field("team", dict(), true),
        field("first_side", dict(), false),
        field("missing_buttons", dict(), true),
    ]))
}

/// A dictionary column from optional strings, the dictionary in first-appearance order.
fn dict_array<'a>(
    values: impl IntoIterator<Item = Option<&'a str>>,
) -> Result<ArrayRef, ExtractError> {
    let mut index: HashMap<&str, i32> = HashMap::new();
    let mut dictionary: Vec<&str> = vec![];
    let mut keys: Vec<Option<i32>> = vec![];
    for value in values {
        keys.push(value.map(|v| {
            *index.entry(v).or_insert_with(|| {
                dictionary.push(v);
                (dictionary.len() - 1) as i32
            })
        }));
    }
    let array = DictionaryArray::<Int32Type>::try_new(
        Int32Array::from(keys),
        Arc::new(StringArray::from(dictionary)),
    )?;
    Ok(Arc::new(array))
}

fn repeat(value: &str, n: usize) -> Result<ArrayRef, ExtractError> {
    dict_array(std::iter::repeat_n(Some(value), n))
}

fn strs(s: &Strs) -> Result<ArrayRef, ExtractError> {
    dict_array((0..s.len()).map(|i| s.get(i)))
}

fn bools(v: &[bool]) -> ArrayRef {
    Arc::new(BooleanArray::from(v.to_vec()))
}

pub fn ticks_batch(t: &Ticks, demo_id: &str) -> Result<RecordBatch, ExtractError> {
    let n = t.len();
    let mut columns: Vec<ArrayRef> = vec![
        repeat(demo_id, n)?,
        Arc::new(Int32Array::from(t.tick.clone())),
        Arc::new(Int16Array::from(t.round.clone())),
        dict_array(t.phase.iter().map(|p| Some(*p)))?,
        dict_array(
            t.player
                .iter()
                .map(|&p| t.steamids.get(p).map(String::as_str)),
        )?,
        dict_array(t.side.iter().map(|s| Some(*s)))?,
    ];
    for f in &t.floats {
        columns.push(Arc::new(Float32Array::from(f.clone())));
    }
    columns.extend(t.btn.iter().map(|b| bools(b)));
    columns.push(strs(&t.weapon)?);
    columns.push(Arc::new(Int16Array::from(t.ammo.clone())));
    for f in [&t.alive, &t.airborne, &t.ducking, &t.walking] {
        columns.push(bools(f));
    }
    columns.extend(t.legacy.iter().map(|b| bools(b)));
    columns.push(bools(&t.has_command));
    Ok(RecordBatch::try_new(ticks_schema(), columns)?)
}

pub fn events_batch(events: &[Event], demo_id: &str) -> Result<RecordBatch, ExtractError> {
    let text =
        |f: fn(&Event) -> &Option<String>| dict_array(events.iter().map(|e| f(e).as_deref()));
    let tick: Vec<i32> = events
        .iter()
        .map(|e| {
            i32::try_from(e.tick)
                .map_err(|_| ExtractError::Schema("event tick does not fit int32".into()))
        })
        .collect::<Result<_, _>>()?;
    let columns: Vec<ArrayRef> = vec![
        repeat(demo_id, events.len())?,
        Arc::new(Int32Array::from(tick)),
        Arc::new(Int16Array::from(
            events.iter().map(|e| e.round).collect::<Vec<_>>(),
        )),
        dict_array(events.iter().map(|e| Some(e.kind)))?,
        text(|e| &e.steamid)?,
        text(|e| &e.target_steamid)?,
        text(|e| &e.weapon)?,
        text(|e| &e.prev_weapon)?,
        Arc::new(BooleanArray::from(
            events.iter().map(|e| e.headshot).collect::<Vec<_>>(),
        )),
        text(|e| &e.hitgroup)?,
        Arc::new(Int16Array::from(
            events.iter().map(|e| e.damage).collect::<Vec<_>>(),
        )),
        text(|e| &e.detail)?,
    ];
    Ok(RecordBatch::try_new(events_schema(), columns)?)
}

pub fn demo_batch(d: &Demo) -> Result<RecordBatch, ExtractError> {
    let n = d.players.len();
    let same = |v: Option<&str>| dict_array(std::iter::repeat_n(v, n));
    let columns: Vec<ArrayRef> = vec![
        repeat(&d.ident.demo_id, n)?,
        repeat(&d.ident.match_folder, n)?,
        repeat(&d.ident.map_game, n)?,
        Arc::new(Int8Array::from(vec![d.ident.part; n])),
        same(d.map.as_deref())?,
        Arc::new(Int16Array::from(vec![TICKRATE; n])),
        same(d.played_on.as_deref())?,
        Arc::new(Int32Array::from(vec![d.n_ticks; n])),
        dict_array(d.players.iter().map(|p| Some(p.steamid.as_str())))?,
        dict_array(d.players.iter().map(|p| p.name.as_deref()))?,
        dict_array(d.players.iter().map(|p| p.team.as_deref()))?,
        dict_array(d.players.iter().map(|p| Some(p.first_side)))?,
        same(d.missing_buttons.as_deref())?,
    ];
    Ok(RecordBatch::try_new(demo_schema(), columns)?)
}

/// All three batches, in `schema.TABLES` order. Building them checks types and nullability.
pub fn batches(tables: &Tables) -> Result<Vec<(&'static str, RecordBatch)>, ExtractError> {
    let id = &tables.demo.ident.demo_id;
    Ok(vec![
        ("ticks", ticks_batch(&tables.ticks, id)?),
        ("events", events_batch(&tables.events, id)?),
        ("demo", demo_batch(&tables.demo)?),
    ])
}

/// The fingerprint file: one row per roster player, `player` (SteamID text), `name`, `team`, then
/// `habits.<column>` and `buy.<column>` as nullable float64, as the CSVs of `fingerprints.py` name
/// them. It is not one of the three tables and has no schema in `ml/ticks/`.
pub fn fingerprint_batch(fp: &Fingerprint) -> Result<RecordBatch, ExtractError> {
    let mut fields = vec![
        field("player", DataType::Utf8, false),
        field("name", DataType::Utf8, true),
        field("team", DataType::Utf8, true),
    ];
    let mut columns: Vec<ArrayRef> = vec![
        Arc::new(StringArray::from_iter_values(
            fp.players.iter().map(|p| p.steamid.as_str()),
        )),
        Arc::new(StringArray::from_iter(
            fp.players.iter().map(|p| p.name.as_deref()),
        )),
        Arc::new(StringArray::from_iter(
            fp.players.iter().map(|p| p.team.as_deref()),
        )),
    ];
    for (k, name) in HABITS.iter().enumerate() {
        fields.push(field(&format!("habits.{name}"), DataType::Float64, true));
        columns.push(Arc::new(Float64Array::from_iter(
            fp.players.iter().map(|p| p.habits[k]),
        )));
    }
    for (k, name) in BUY.iter().enumerate() {
        fields.push(field(&format!("buy.{name}"), DataType::Float64, true));
        columns.push(Arc::new(Float64Array::from_iter(
            fp.players.iter().map(|p| p.buy[k]),
        )));
    }
    Ok(RecordBatch::try_new(
        Arc::new(Schema::new(fields)),
        columns,
    )?)
}

/// `schema.write_arrow`: zstd; for `ticks`, dictionary pages only for the dictionary columns,
/// `round` and `ammo`, and delta encoding for `tick`.
fn properties(table: &str, schema: &Schema) -> WriterProperties {
    let mut builder =
        WriterProperties::builder().set_compression(Compression::ZSTD(ZstdLevel::default()));
    if table == "ticks" {
        builder = builder.set_dictionary_enabled(false);
        for f in schema.fields() {
            if matches!(f.data_type(), DataType::Dictionary(..))
                || matches!(f.name().as_str(), "round" | "ammo")
            {
                builder = builder
                    .set_column_dictionary_enabled(ColumnPath::from(f.name().as_str()), true);
            }
        }
        builder =
            builder.set_column_encoding(ColumnPath::from("tick"), Encoding::DELTA_BINARY_PACKED);
    }
    builder.build()
}

pub fn write_parquet(batch: &RecordBatch, table: &str, path: &Path) -> Result<(), ExtractError> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent).map_err(io(parent))?;
    }
    let file = File::create(path).map_err(io(path))?;
    let mut writer = ArrowWriter::try_new(
        file,
        batch.schema(),
        Some(properties(table, &batch.schema())),
    )?;
    writer.write(batch)?;
    writer.close()?;
    Ok(())
}
