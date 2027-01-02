//! Core of the VigilanSee server: the scheduler that takes demos from `incoming/`
//! through admission, parsing, storage and scoring, and the typicality score.

pub mod dry_run;
pub mod engine;
pub mod local;
pub mod scheduler;
pub mod score;
pub mod settings;
pub mod shutdown;
