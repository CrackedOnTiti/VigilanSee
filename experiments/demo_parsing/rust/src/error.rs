//! Every way a demo can be refused. Parsing never panics on bad input: it returns one of these.

use std::fmt;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Error {
    /// The first 8 bytes are not `PBDEMS2\0`.
    BadMagic,
    /// The input ended inside a structure.
    Truncated(&'static str),
    /// A protobuf field had a wire type we do not accept.
    BadWireType(u32),
    /// A varint longer than 10 bytes (or 5 for 32-bit values).
    BadVarint,
    /// A frame or message type number we do not know.
    UnknownCommand(u32),
    /// A size field above a limit, checked before anything is allocated.
    TooLarge {
        what: &'static str,
        size: u64,
        limit: u64,
    },
    /// Snappy data that does not decode.
    Decompress(String),
    /// Text that is not UTF-8 where the format requires it.
    BadUtf8,
    /// A reference to something that does not exist (an unknown class, event id, field...).
    Missing(&'static str),
    /// Anything else that breaks the format's rules.
    Malformed(&'static str),
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Error::TooLarge { what, size, limit } => {
                write!(f, "{what} too large: {size} > {limit}")
            }
            Error::Truncated(what) => write!(f, "truncated: {what}"),
            Error::Missing(what) => write!(f, "missing: {what}"),
            Error::Malformed(what) => write!(f, "malformed: {what}"),
            Error::Decompress(e) => write!(f, "snappy: {e}"),
            other => write!(f, "{other:?}"),
        }
    }
}

impl std::error::Error for Error {}

pub type Result<T> = std::result::Result<T, Error>;
