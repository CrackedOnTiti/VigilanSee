//! demoparser's output held as plain columns, with the pandas semantics the Python reference applies
//! to them (`ml/ticks/transform.py` reads demoparser2's DataFrames through polars and pandas).
//!
//! Two of those semantics change values and are reproduced on purpose:
//! - an integer column that holds a null becomes float64 in pandas. A `u64` button mask in such a
//!   column is read back through `f64`, so bits above 2^53 are rounded (`u64_mask`);
//! - `astype(str)` of such a column prints `2.0` for 2 and `nan` for a null (`pandas_str`).

use std::collections::HashMap;

/// Strings as dictionary codes: `codes[i]` indexes `values`, -1 is null.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Strs {
    pub codes: Vec<i32>,
    pub values: Vec<String>,
}

impl Strs {
    pub fn from_options(items: impl IntoIterator<Item = Option<String>>) -> Self {
        let mut out = Self::default();
        let mut index: HashMap<String, i32> = HashMap::new();
        for item in items {
            let code = match item {
                None => -1,
                Some(s) => match index.get(&s) {
                    Some(&c) => c,
                    None => {
                        let c = out.values.len() as i32;
                        index.insert(s.clone(), c);
                        out.values.push(s);
                        c
                    }
                },
            };
            out.codes.push(code);
        }
        out
    }

    pub fn get(&self, i: usize) -> Option<&str> {
        let code = *self.codes.get(i)?;
        usize::try_from(code)
            .ok()
            .and_then(|c| self.values.get(c))
            .map(String::as_str)
    }

    pub fn len(&self) -> usize {
        self.codes.len()
    }

    pub fn is_empty(&self) -> bool {
        self.codes.is_empty()
    }
}

/// One column of demoparser's per-tick output, or of one game event's fields.
#[derive(Debug, Clone, PartialEq)]
pub enum Col {
    Bool(Vec<Option<bool>>),
    U32(Vec<Option<u32>>),
    I32(Vec<Option<i32>>),
    U64(Vec<Option<u64>>),
    F32(Vec<Option<f32>>),
    Str(Strs),
}

impl Col {
    pub fn len(&self) -> usize {
        match self {
            Col::Bool(v) => v.len(),
            Col::U32(v) => v.len(),
            Col::I32(v) => v.len(),
            Col::U64(v) => v.len(),
            Col::F32(v) => v.len(),
            Col::Str(s) => s.len(),
        }
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    pub fn is_null(&self, i: usize) -> bool {
        match self {
            Col::Bool(v) => v.get(i).is_none_or(Option::is_none),
            Col::U32(v) => v.get(i).is_none_or(Option::is_none),
            Col::I32(v) => v.get(i).is_none_or(Option::is_none),
            Col::U64(v) => v.get(i).is_none_or(Option::is_none),
            Col::F32(v) => v.get(i).is_none_or(Option::is_none),
            Col::Str(s) => s.get(i).is_none(),
        }
    }

    pub fn has_null(&self) -> bool {
        (0..self.len()).any(|i| self.is_null(i))
    }

    /// `fillna(False).astype(bool)`: null is false, a number is true when non-zero.
    pub fn flag(&self, i: usize) -> bool {
        match self {
            Col::Bool(v) => v.get(i).copied().flatten().unwrap_or(false),
            Col::U32(v) => v.get(i).copied().flatten().is_some_and(|x| x != 0),
            Col::I32(v) => v.get(i).copied().flatten().is_some_and(|x| x != 0),
            Col::U64(v) => v.get(i).copied().flatten().is_some_and(|x| x != 0),
            Col::F32(v) => v.get(i).copied().flatten().is_some_and(|x| x != 0.0),
            Col::Str(s) => s.get(i).is_some_and(|x| !x.is_empty()),
        }
    }

    /// The value as a number (pandas float64 view), for comparisons such as `isin([2, 3])`.
    pub fn number(&self, i: usize) -> Option<f64> {
        match self {
            Col::Bool(v) => v.get(i).copied().flatten().map(|b| f64::from(u8::from(b))),
            Col::U32(v) => v.get(i).copied().flatten().map(f64::from),
            Col::I32(v) => v.get(i).copied().flatten().map(f64::from),
            Col::U64(v) => v.get(i).copied().flatten().map(|x| x as f64),
            Col::F32(v) => v.get(i).copied().flatten().map(f64::from),
            Col::Str(_) => None,
        }
    }

    /// `to_numpy(dtype=np.uint64, na_value=0)`. When the column holds a null, pandas stores it as
    /// float64, so each value goes through `f64` first (exact below 2^53).
    pub fn u64_mask(&self) -> Vec<u64> {
        let through_f64 = self.has_null();
        (0..self.len())
            .map(|i| match self {
                Col::U64(v) => match v[i] {
                    None => 0,
                    Some(x) if through_f64 => x as f64 as u64,
                    Some(x) => x,
                },
                Col::U32(v) => v[i].map_or(0, u64::from),
                // Negative values do not occur in a button mask; numpy would wrap them.
                Col::I32(v) => v[i].map_or(0, |x| x as u64),
                Col::Bool(v) => v[i].map_or(0, u64::from),
                Col::F32(v) => v[i].map_or(0, |x| x as u64),
                Col::Str(_) => 0,
            })
            .collect()
    }

    /// `Series.astype(str)` of the column as pandas holds it (see the module comment).
    pub fn pandas_str(&self, i: usize) -> String {
        let nulls = self.has_null();
        match self {
            Col::Str(s) => s.get(i).unwrap_or("None").to_string(),
            Col::Bool(v) => match v[i] {
                Some(true) => "True".into(),
                Some(false) => "False".into(),
                None => "None".into(),
            },
            Col::U32(v) => int_str(v[i].map(i128::from), nulls),
            Col::I32(v) => int_str(v[i].map(i128::from), nulls),
            Col::U64(v) => int_str(v[i].map(i128::from), nulls),
            Col::F32(v) => v[i].map_or_else(|| "nan".into(), |x| python_float(f64::from(x))),
        }
    }
}

fn int_str(value: Option<i128>, float64: bool) -> String {
    match value {
        None => "nan".into(),
        Some(x) if float64 => python_float(x as f64),
        Some(x) => x.to_string(),
    }
}

/// Python's `str(float)` for the values that occur here: integers below 1e16 print as `2.0`.
/// Other values use Rust's shortest round-trip form, which matches Python's digits.
fn python_float(x: f64) -> String {
    if x.is_nan() {
        "nan".into()
    } else if x.is_infinite() {
        if x > 0.0 { "inf".into() } else { "-inf".into() }
    } else if x.fract() == 0.0 && x.abs() < 1e16 {
        format!("{x:.1}")
    } else {
        format!("{x}")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_null_turns_a_u64_mask_into_float64() {
        let big = (1u64 << 60) + 1; // the +1 is lost through f64
        assert_eq!(Col::U64(vec![Some(big), Some(3)]).u64_mask(), vec![big, 3]);
        assert_eq!(
            Col::U64(vec![Some(big), None]).u64_mask(),
            vec![1u64 << 60, 0]
        );
    }

    #[test]
    fn astype_str_follows_pandas() {
        assert_eq!(Col::I32(vec![Some(2), Some(3)]).pandas_str(0), "2");
        let nulls = Col::I32(vec![Some(2), None]);
        assert_eq!(
            (nulls.pandas_str(0), nulls.pandas_str(1)),
            ("2.0".into(), "nan".into())
        );
        let s = Col::Str(Strs::from_options([Some("T".to_string()), None]));
        assert_eq!(
            (s.pandas_str(0), s.pandas_str(1)),
            ("T".into(), "None".into())
        );
        assert_eq!(Col::Bool(vec![Some(true), None]).pandas_str(1), "None");
    }

    #[test]
    fn strings_are_coded_in_first_appearance_order() {
        let s = Strs::from_options(
            ["b", "a", "b"]
                .map(|x| Some(x.to_string()))
                .into_iter()
                .chain([None]),
        );
        assert_eq!(s.codes, vec![0, 1, 0, -1]);
        assert_eq!((s.get(2), s.get(3), s.get(9)), (Some("b"), None, None));
    }
}
