//! Stages 1 and 2 on any input: header, frames, decompression, messages, game events.
//! Errors are fine; a panic, a hang or a memory blow-up is a finding.
#![no_main]
use libfuzzer_sys::fuzz_target;

mod common;

fuzz_target!(|data: &[u8]| {
    let limits = common::limits();
    let _ = vsdem::stats::frame_stats(data, &limits, true);
    let _ = vsdem::events::parse_events(data, &limits, |_| true);
});
