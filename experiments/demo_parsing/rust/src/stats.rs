//! Stage 1: read the header and the frame stream, decompress, and count frames and packet
//! messages by type. No entity, string table or event decoding.

use std::collections::BTreeMap;

use crate::error::{Error, Result};
use crate::frames::{self, Decompressor, Limits};
use crate::pb;

#[derive(Debug, Default, Clone, Copy)]
pub struct Count {
    pub n: u64,
    pub stored_bytes: u64,
    pub bytes: u64,
}

#[derive(Debug, Default)]
pub struct Header {
    pub map_name: String,
    pub server_name: String,
    pub demo_version_name: String,
    pub patch_version: i32,
    pub build_num: i32,
    pub playback_ticks: i32,
    pub playback_frames: i32,
    pub playback_time: f32,
}

#[derive(Debug, Default)]
pub struct FrameStats {
    pub header: Header,
    pub frames: BTreeMap<u32, Count>,
    pub messages: BTreeMap<u32, Count>,
    pub largest_frame: u64,
    pub largest_decompressed: u64,
    pub total_decompressed: u64,
    pub last_tick: u32,
}

pub fn parse_file_header(payload: &[u8], h: &mut Header) -> Result<()> {
    for f in pb::fields(payload) {
        let (n, v) = f?;
        match n {
            2 => h.patch_version = v.as_i32().unwrap_or_default(),
            3 => h.server_name = v.as_str()?.to_string(),
            5 => h.map_name = v.as_str()?.to_string(),
            11 => h.demo_version_name = v.as_str()?.to_string(),
            13 => h.build_num = v.as_i32().unwrap_or_default(),
            _ => {}
        }
    }
    Ok(())
}

pub fn parse_file_info(payload: &[u8], h: &mut Header) -> Result<()> {
    for f in pb::fields(payload) {
        let (n, v) = f?;
        match n {
            1 => h.playback_time = v.as_f32().unwrap_or_default(),
            2 => h.playback_ticks = v.as_i32().unwrap_or_default(),
            3 => h.playback_frames = v.as_i32().unwrap_or_default(),
            _ => {}
        }
    }
    Ok(())
}

/// The header frame only: what an intake check can afford on every upload.
pub fn header_only(bytes: &[u8], limits: &Limits) -> Result<Header> {
    let mut d = Decompressor::new(limits);
    let mut h = Header::default();
    if let Some(frame) = frames::frames(bytes, limits)?.next() {
        let frame = frame?;
        if frame.command != frames::DEM_FILE_HEADER {
            return Err(Error::Malformed("first frame is not the file header"));
        }
        parse_file_header(d.payload(&frame)?, &mut h)?;
        return Ok(h);
    }
    Err(Error::Truncated("no frame"))
}

pub fn frame_stats(bytes: &[u8], limits: &Limits, with_messages: bool) -> Result<FrameStats> {
    let mut s = FrameStats::default();
    let mut d = Decompressor::new(limits);
    let mut scratch = Vec::new();
    for frame in frames::frames(bytes, limits)? {
        let frame = frame?;
        let stored = frame.raw.len() as u64;
        let (command, tick) = (frame.command, frame.tick);
        let payload = d.payload(&frame)?;
        let c = s.frames.entry(command).or_default();
        c.n += 1;
        c.stored_bytes += stored;
        c.bytes += payload.len() as u64;
        s.largest_frame = s.largest_frame.max(stored);
        s.largest_decompressed = s.largest_decompressed.max(payload.len() as u64);
        if tick != u32::MAX {
            s.last_tick = s.last_tick.max(tick);
        }
        match command {
            frames::DEM_FILE_HEADER => parse_file_header(payload, &mut s.header)?,
            frames::DEM_FILE_INFO => parse_file_info(payload, &mut s.header)?,
            frames::DEM_PACKET | frames::DEM_SIGNON_PACKET | frames::DEM_FULL_PACKET
                if with_messages =>
            {
                let data = frames::packet_data(command, payload)?;
                frames::for_each_message(data, &mut scratch, |kind, msg| {
                    let m = s.messages.entry(kind).or_default();
                    m.n += 1;
                    m.bytes += msg.len() as u64;
                    Ok(())
                })?;
            }
            _ => {}
        }
    }
    let info_at = frames::check_header(bytes, limits)?.file_info_offset as usize;
    let info = frames::frame_at(bytes, info_at, limits)?;
    if info.command == frames::DEM_FILE_INFO {
        parse_file_info(d.payload(&info)?, &mut s.header)?;
    }
    s.total_decompressed = d.total;
    Ok(s)
}

/// What an intake can check before any parser runs: the header, then every frame's stored size
/// and, for Snappy frames, the decompressed size the frame claims. Nothing is decompressed.
#[derive(Debug, Default, Clone, Copy)]
pub struct Precheck {
    pub frames: u64,
    pub stored_bytes: u64,
    pub claimed_decompressed: u64,
    pub largest_claimed: u64,
    pub saw_stop: bool,
}

pub fn precheck(bytes: &[u8], limits: &Limits) -> Result<Precheck> {
    let mut p = Precheck::default();
    for frame in frames::frames(bytes, limits)? {
        let frame = frame?;
        p.frames += 1;
        p.stored_bytes += frame.raw.len() as u64;
        let size = if frame.compressed {
            snap::raw::decompress_len(frame.raw).map_err(|e| Error::Decompress(e.to_string()))?
                as u64
        } else {
            frame.raw.len() as u64
        };
        if size > limits.max_frame_decompressed {
            return Err(Error::TooLarge {
                what: "frame (claimed, decompressed)",
                size,
                limit: limits.max_frame_decompressed,
            });
        }
        p.largest_claimed = p.largest_claimed.max(size);
        p.claimed_decompressed += size;
        if p.claimed_decompressed > limits.max_total_decompressed {
            return Err(Error::TooLarge {
                what: "demo (claimed, decompressed)",
                size: p.claimed_decompressed,
                limit: limits.max_total_decompressed,
            });
        }
        if frame.command == frames::DEM_STOP {
            p.saw_stop = true;
        }
    }
    Ok(p)
}
