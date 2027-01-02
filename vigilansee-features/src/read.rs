//! Reading the columns the vectors need from the extractor's Parquet files.

use crate::error::FeatureError;
use arrow::array::{
    Array, ArrayRef, BooleanArray, DictionaryArray, Float32Array, Float64Array, Int16Array,
    Int32Array, RecordBatch, StringArray,
};
use arrow::datatypes::Int32Type;
use parquet::arrow::ProjectionMask;
use parquet::arrow::arrow_reader::ParquetRecordBatchReaderBuilder;
use std::fs::File;
use std::path::{Path, PathBuf};

/// Some columns of one Parquet file, by name, decoded into plain vectors.
pub struct Columns {
    path: PathBuf,
    batches: Vec<RecordBatch>,
    pub len: usize,
}

impl Columns {
    /// Read `names` from `path`. Every name must be a column of the file.
    pub fn read(path: &Path, names: &[&str]) -> Result<Self, FeatureError> {
        let read_err = |e: parquet::errors::ParquetError| FeatureError::Read {
            path: path.to_path_buf(),
            message: e.to_string(),
        };
        let file = File::open(path).map_err(|source| FeatureError::Io {
            path: path.to_path_buf(),
            source,
        })?;
        let builder = ParquetRecordBatchReaderBuilder::try_new(file).map_err(read_err)?;
        let schema = builder.parquet_schema();
        let mut indices = vec![];
        for name in names {
            let found = (0..schema.num_columns()).find(|&i| schema.column(i).name() == *name);
            match found {
                Some(i) => indices.push(i),
                None => {
                    return Err(FeatureError::Layout {
                        path: path.to_path_buf(),
                        message: format!("no column {name}"),
                    });
                }
            }
        }
        let mask = ProjectionMask::leaves(schema, indices);
        let reader = builder.with_projection(mask).build().map_err(read_err)?;
        let mut batches = vec![];
        for batch in reader {
            batches.push(batch.map_err(|e| FeatureError::Read {
                path: path.to_path_buf(),
                message: e.to_string(),
            })?);
        }
        let len = batches.iter().map(RecordBatch::num_rows).sum();
        Ok(Self {
            path: path.to_path_buf(),
            batches,
            len,
        })
    }

    fn layout(&self, message: String) -> FeatureError {
        FeatureError::Layout {
            path: self.path.clone(),
            message,
        }
    }

    fn arrays(&self, name: &str) -> Result<Vec<ArrayRef>, FeatureError> {
        self.batches
            .iter()
            .map(|b| {
                b.column_by_name(name)
                    .cloned()
                    .ok_or_else(|| self.layout(format!("no column {name}")))
            })
            .collect()
    }

    fn typed<T: Array + Clone + 'static>(&self, name: &str) -> Result<Vec<T>, FeatureError> {
        self.arrays(name)?
            .into_iter()
            .map(|a| {
                a.as_any()
                    .downcast_ref::<T>()
                    .cloned()
                    .ok_or_else(|| self.layout(format!("{name} has type {}", a.data_type())))
            })
            .collect()
    }

    /// A non-null boolean column.
    pub fn bools(&self, name: &str) -> Result<Vec<bool>, FeatureError> {
        let mut out = Vec::with_capacity(self.len);
        for a in self.typed::<BooleanArray>(name)? {
            if a.null_count() > 0 {
                return Err(self.layout(format!("{name} holds a null")));
            }
            out.extend(a.values().iter());
        }
        Ok(out)
    }

    /// A non-null integer column (int16 or int32), widened to i64.
    pub fn ints(&self, name: &str) -> Result<Vec<i64>, FeatureError> {
        let mut out = Vec::with_capacity(self.len);
        for a in self.arrays(name)? {
            if a.null_count() > 0 {
                return Err(self.layout(format!("{name} holds a null")));
            }
            if let Some(v) = a.as_any().downcast_ref::<Int32Array>() {
                out.extend(v.values().iter().map(|&x| i64::from(x)));
            } else if let Some(v) = a.as_any().downcast_ref::<Int16Array>() {
                out.extend(v.values().iter().map(|&x| i64::from(x)));
            } else {
                return Err(self.layout(format!("{name} has type {}", a.data_type())));
            }
        }
        Ok(out)
    }

    /// A float column (float32 or float64) as float64, null as NaN (pandas' view).
    pub fn floats(&self, name: &str) -> Result<Vec<f64>, FeatureError> {
        let mut out = Vec::with_capacity(self.len);
        for a in self.arrays(name)? {
            if let Some(v) = a.as_any().downcast_ref::<Float32Array>() {
                out.extend(v.iter().map(|x| x.map_or(f64::NAN, f64::from)));
            } else if let Some(v) = a.as_any().downcast_ref::<Float64Array>() {
                out.extend(v.iter().map(|x| x.unwrap_or(f64::NAN)));
            } else {
                return Err(self.layout(format!("{name} has type {}", a.data_type())));
            }
        }
        Ok(out)
    }

    /// A text column, plain or dictionary-encoded, null as `None`.
    pub fn texts(&self, name: &str) -> Result<Vec<Option<String>>, FeatureError> {
        let mut out = Vec::with_capacity(self.len);
        for a in self.arrays(name)? {
            if let Some(v) = a.as_any().downcast_ref::<StringArray>() {
                out.extend(v.iter().map(|x| x.map(str::to_string)));
            } else if let Some(d) = a.as_any().downcast_ref::<DictionaryArray<Int32Type>>() {
                let values = d
                    .values()
                    .as_any()
                    .downcast_ref::<StringArray>()
                    .ok_or_else(|| self.layout(format!("{name} is not a text dictionary")))?;
                for key in d.keys().iter() {
                    out.push(match key {
                        None => None,
                        Some(k) => {
                            let k = usize::try_from(k)
                                .ok()
                                .filter(|&k| k < values.len())
                                .ok_or_else(|| {
                                    self.layout(format!("{name} has a bad dictionary key"))
                                })?;
                            values.is_valid(k).then(|| values.value(k).to_string())
                        }
                    });
                }
            } else {
                return Err(self.layout(format!("{name} has type {}", a.data_type())));
            }
        }
        Ok(out)
    }

    /// `texts` without nulls.
    pub fn required_texts(&self, name: &str) -> Result<Vec<String>, FeatureError> {
        self.texts(name)?
            .into_iter()
            .map(|x| x.ok_or_else(|| self.layout(format!("{name} holds a null"))))
            .collect()
    }
}
