//! Prototype CS2 (Source 2) demo parser for the demo_parsing experiment. Not product code.
//!
//! Stage 1 (`stats`): header, frames, decompression, message counts.
//! Stage 2 (`events`): game events.
//! Stage 3 (`entities`): send tables, baselines, entity updates; player position, view angles,
//! health and team per tick.
//! Every size read from the file is checked against `Limits` before memory is allocated, and bad
//! input returns an `Error`: the fuzz targets check that no input makes it panic.

pub mod bits;
pub mod entities;
pub mod error;
pub mod events;
pub mod frames;
pub mod pb;
pub mod stats;

pub use error::{Error, Result};
pub use frames::Limits;
