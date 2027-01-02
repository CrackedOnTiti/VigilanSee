//! Stage 3 on any input: send tables, class info, string tables, baselines, entity updates.
#![no_main]
use libfuzzer_sys::fuzz_target;

mod common;

fuzz_target!(|data: &[u8]| {
    let mut p = vsdem::entities::EntityParser::default();
    let _ = p.parse(data, &common::limits(), true);
});
