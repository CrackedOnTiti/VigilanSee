/// The limits an intake would use, scaled down so one input cannot pass libFuzzer's 2 GB RSS cap.
pub fn limits() -> vsdem::Limits {
    vsdem::Limits {
        max_file: 1 << 30,
        max_frame: 32 << 20,
        max_frame_decompressed: 64 << 20,
        max_total_decompressed: 256 << 20,
    }
}
