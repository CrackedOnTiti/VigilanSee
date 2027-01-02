//! The one error type of the crate.

use std::fmt;
use std::path::PathBuf;

/// Why the vectors of a map or a distance could not be computed. The files come from a demo, which
/// is untrusted input: a file that breaks the expected layout is an error, never a panic.
#[derive(Debug)]
pub enum FeatureError {
    /// A file could not be opened or read.
    Io {
        path: PathBuf,
        source: std::io::Error,
    },
    /// Parquet or Arrow could not decode a file.
    Read { path: PathBuf, message: String },
    /// A file lacks a column, or a column has another type or a value it must not hold.
    Layout { path: PathBuf, message: String },
    /// The habits,buy baseline is not usable (unknown column, non-finite or non-positive value).
    Baseline(String),
}

impl fmt::Display for FeatureError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io { path, source } => write!(f, "{}: {source}", path.display()),
            Self::Read { path, message } => write!(f, "{}: {message}", path.display()),
            Self::Layout { path, message } => write!(f, "{}: {message}", path.display()),
            Self::Baseline(message) => write!(f, "habits,buy baseline: {message}"),
        }
    }
}

impl std::error::Error for FeatureError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Io { source, .. } => Some(source),
            _ => None,
        }
    }
}
