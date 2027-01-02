//! The one error type of the crate. Every failure, including a panic inside demoparser, ends here.

use std::fmt;
use std::path::PathBuf;

/// Why one demo could not be extracted. The demo is untrusted input: demoparser's errors and panics
/// become `Parse` or `Panic`, never a crash of the caller.
#[derive(Debug)]
pub enum ExtractError {
    /// A file could not be read, created, renamed or removed.
    Io {
        path: PathBuf,
        source: std::io::Error,
    },
    /// The path names the held-out PGL Major Singapore 2026 set (see `ident::check_not_held_out`).
    HeldOut(PathBuf),
    /// The path is not a `.dem` file with a parent folder, so it has no `DemoId`.
    BadPath(PathBuf),
    /// demoparser returned an error.
    Parse(String),
    /// demoparser panicked. The message is the panic payload when it is text.
    Panic(String),
    /// demoparser returned no column for these requested props (it drops unknown props silently).
    MissingProps(Vec<String>),
    /// A table breaks ml/ticks/SCHEMA.md (duplicate rows, out-of-range value, unexpected value).
    Schema(String),
    /// Arrow or Parquet refused to build or write a table.
    Write(String),
}

impl fmt::Display for ExtractError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io { path, source } => write!(f, "{}: {source}", path.display()),
            Self::HeldOut(path) => write!(f, "refusing a held-out demo: {}", path.display()),
            Self::BadPath(path) => {
                write!(f, "not a .dem file in a match folder: {}", path.display())
            }
            Self::Parse(msg) => write!(f, "demoparser error: {msg}"),
            Self::Panic(msg) => write!(f, "demoparser panicked: {msg}"),
            Self::MissingProps(props) => write!(f, "demoparser returned no column for {props:?}"),
            Self::Schema(msg) => write!(f, "schema: {msg}"),
            Self::Write(msg) => write!(f, "write: {msg}"),
        }
    }
}

impl std::error::Error for ExtractError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Io { source, .. } => Some(source),
            _ => None,
        }
    }
}

impl From<arrow::error::ArrowError> for ExtractError {
    fn from(err: arrow::error::ArrowError) -> Self {
        Self::Write(err.to_string())
    }
}

impl From<parquet::errors::ParquetError> for ExtractError {
    fn from(err: parquet::errors::ParquetError) -> Self {
        Self::Write(err.to_string())
    }
}

/// `map_err` helper for I/O errors.
pub(crate) fn io(path: impl Into<PathBuf>) -> impl FnOnce(std::io::Error) -> ExtractError {
    let path = path.into();
    move |source| ExtractError::Io { path, source }
}
