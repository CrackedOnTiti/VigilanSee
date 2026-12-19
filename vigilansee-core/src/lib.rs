//! Core of the VigilanSee server: the scheduler that takes demos from `incoming/`
//! through admission, parsing, storage and scoring.

pub mod scheduler;
pub mod shutdown;
