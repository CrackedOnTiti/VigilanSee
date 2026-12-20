//! Core of the VigilanSee server: the scheduler that takes demos from `incoming/`
//! through admission, parsing, storage and scoring.

pub mod dry_run;
pub mod scheduler;
pub mod settings;
pub mod shutdown;
