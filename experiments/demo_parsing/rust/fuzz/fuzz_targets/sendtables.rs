//! The send tables alone (a CDemoSendTables payload): field types, decoders, quantized floats.
#![no_main]
use libfuzzer_sys::fuzz_target;

fuzz_target!(|data: &[u8]| {
    let _ = vsdem::entities::SendTables::parse(data);
});
