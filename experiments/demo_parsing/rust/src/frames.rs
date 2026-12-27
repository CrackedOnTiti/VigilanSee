//! The demo container: a 16-byte file header, then frames of `varint command, varint tick,
//! varint size, payload`. A payload is Snappy-compressed when the command has bit 64 set.
//! Packets carry a bit stream of `ubitvar type, varint size, bytes` messages.

use crate::bits::Bits;
use crate::error::{Error, Result};
use crate::pb;

pub const MAGIC: &[u8; 8] = b"PBDEMS2\0";
pub const COMPRESSED: u32 = 64;

/// Frame commands (EDemoCommands in demo.proto).
pub const DEM_STOP: u32 = 0;
pub const DEM_FILE_HEADER: u32 = 1;
pub const DEM_FILE_INFO: u32 = 2;
pub const DEM_SEND_TABLES: u32 = 4;
pub const DEM_CLASS_INFO: u32 = 5;
pub const DEM_STRING_TABLES: u32 = 6;
pub const DEM_PACKET: u32 = 7;
pub const DEM_SIGNON_PACKET: u32 = 8;
pub const DEM_USER_CMD: u32 = 12;
pub const DEM_FULL_PACKET: u32 = 13;
pub const DEM_MAX: u32 = 19;

pub const COMMAND_NAMES: [&str; 19] = [
    "Stop",
    "FileHeader",
    "FileInfo",
    "SyncTick",
    "SendTables",
    "ClassInfo",
    "StringTables",
    "Packet",
    "SignonPacket",
    "ConsoleCmd",
    "CustomData",
    "CustomDataCallbacks",
    "UserCmd",
    "FullPacket",
    "SaveGame",
    "SpawnGroups",
    "AnimationData",
    "AnimationHeader",
    "Recovery",
];

/// Hard limits, all checked before memory is allocated for the thing they bound.
#[derive(Debug, Clone, Copy)]
pub struct Limits {
    pub max_file: u64,
    /// One frame's payload as stored (compressed or not).
    pub max_frame: u64,
    /// One frame's payload once decompressed, as claimed by its Snappy header.
    pub max_frame_decompressed: u64,
    /// The sum over the whole demo of the decompressed payloads.
    pub max_total_decompressed: u64,
}

impl Default for Limits {
    fn default() -> Self {
        Limits {
            max_file: 1 << 30,
            max_frame: 32 << 20,
            max_frame_decompressed: 64 << 20,
            max_total_decompressed: 8 << 30,
        }
    }
}

#[derive(Debug, Clone, Copy)]
pub struct FileHeader {
    /// Offset of the FileInfo frame, as written in the file header.
    pub file_info_offset: u32,
    pub spawn_groups_offset: u32,
}

/// Checks the 16-byte file header. Cheap enough to run on every upload before anything else.
pub fn check_header(bytes: &[u8], limits: &Limits) -> Result<FileHeader> {
    if bytes.len() as u64 > limits.max_file {
        return Err(Error::TooLarge {
            what: "file",
            size: bytes.len() as u64,
            limit: limits.max_file,
        });
    }
    if bytes.len() < 16 {
        return Err(Error::Truncated("file header"));
    }
    if &bytes[..8] != MAGIC {
        return Err(Error::BadMagic);
    }
    let file_info_offset = u32::from_le_bytes(bytes[8..12].try_into().unwrap());
    let spawn_groups_offset = u32::from_le_bytes(bytes[12..16].try_into().unwrap());
    if file_info_offset as usize >= bytes.len() {
        return Err(Error::Malformed("file info offset past the end"));
    }
    Ok(FileHeader {
        file_info_offset,
        spawn_groups_offset,
    })
}

pub struct Frame<'a> {
    pub command: u32,
    pub compressed: bool,
    pub tick: u32,
    /// Offset of the frame in the file.
    pub offset: usize,
    /// The payload as stored.
    pub raw: &'a [u8],
}

fn read_varint32(buf: &[u8], pos: &mut usize) -> Result<u32> {
    let mut out = 0u32;
    for i in 0..5 {
        let b = *buf.get(*pos).ok_or(Error::Truncated("frame header"))?;
        *pos += 1;
        out |= ((b & 0x7f) as u32) << (7 * i);
        if b & 0x80 == 0 {
            return Ok(out);
        }
    }
    Err(Error::BadVarint)
}

/// Walks the frames. Stops after `DEM_Stop` or at the end of the data.
pub struct FrameIter<'a> {
    bytes: &'a [u8],
    pos: usize,
    limits: Limits,
    done: bool,
}

pub fn frames<'a>(bytes: &'a [u8], limits: &Limits) -> Result<FrameIter<'a>> {
    check_header(bytes, limits)?;
    Ok(FrameIter {
        bytes,
        pos: 16,
        limits: *limits,
        done: false,
    })
}

impl<'a> Iterator for FrameIter<'a> {
    type Item = Result<Frame<'a>>;

    fn next(&mut self) -> Option<Self::Item> {
        if self.done || self.pos >= self.bytes.len() {
            return None;
        }
        let r = self.read_one();
        match &r {
            Ok(f) if f.command == DEM_STOP => self.done = true,
            Err(_) => self.done = true,
            _ => {}
        }
        Some(r)
    }
}

impl<'a> FrameIter<'a> {
    fn read_one(&mut self) -> Result<Frame<'a>> {
        let offset = self.pos;
        let cmd = read_varint32(self.bytes, &mut self.pos)?;
        let tick = read_varint32(self.bytes, &mut self.pos)?;
        let size = read_varint32(self.bytes, &mut self.pos)? as u64;
        let command = cmd & !COMPRESSED;
        if command >= DEM_MAX {
            return Err(Error::UnknownCommand(cmd));
        }
        if size > self.limits.max_frame {
            return Err(Error::TooLarge {
                what: "frame",
                size,
                limit: self.limits.max_frame,
            });
        }
        let end = self.pos + size as usize;
        let raw = self
            .bytes
            .get(self.pos..end)
            .ok_or(Error::Truncated("frame payload"))?;
        self.pos = end;
        Ok(Frame {
            command,
            compressed: cmd & COMPRESSED != 0,
            tick,
            offset,
            raw,
        })
    }
}

/// The frame that starts at `offset` (used for the FileInfo frame, written after DEM_Stop).
pub fn frame_at<'a>(bytes: &'a [u8], offset: usize, limits: &Limits) -> Result<Frame<'a>> {
    check_header(bytes, limits)?;
    let mut it = FrameIter {
        bytes,
        pos: offset,
        limits: *limits,
        done: false,
    };
    it.next().ok_or(Error::Truncated("frame at offset"))?
}

/// Decompresses frame payloads into one reused buffer, enforcing the size limits.
pub struct Decompressor {
    buf: Vec<u8>,
    decoder: snap::raw::Decoder,
    pub total: u64,
    limits: Limits,
}

impl Decompressor {
    pub fn new(limits: &Limits) -> Self {
        Decompressor {
            buf: Vec::new(),
            decoder: snap::raw::Decoder::new(),
            total: 0,
            limits: *limits,
        }
    }

    /// The payload, decompressed if needed.
    pub fn payload<'b>(&'b mut self, frame: &Frame<'b>) -> Result<&'b [u8]> {
        if !frame.compressed {
            self.total += frame.raw.len() as u64;
            return Ok(frame.raw);
        }
        let claimed = snap::raw::decompress_len(frame.raw)
            .map_err(|e| Error::Decompress(e.to_string()))? as u64;
        if claimed > self.limits.max_frame_decompressed {
            return Err(Error::TooLarge {
                what: "decompressed block",
                size: claimed,
                limit: self.limits.max_frame_decompressed,
            });
        }
        self.total += claimed;
        if self.total > self.limits.max_total_decompressed {
            return Err(Error::TooLarge {
                what: "decompressed demo",
                size: self.total,
                limit: self.limits.max_total_decompressed,
            });
        }
        if self.buf.len() < claimed as usize {
            self.buf.resize(claimed as usize, 0);
        }
        let n = self
            .decoder
            .decompress(frame.raw, &mut self.buf)
            .map_err(|e| Error::Decompress(e.to_string()))?;
        Ok(&self.buf[..n])
    }
}

/// The packet bytes of a Packet / SignonPacket payload (CDemoPacket.data = 3), or of a FullPacket
/// payload (CDemoFullPacket.packet = 2, then CDemoPacket.data = 3).
pub fn packet_data(command: u32, payload: &[u8]) -> Result<&[u8]> {
    let packet = if command == DEM_FULL_PACKET {
        match pb::field(payload, 2)? {
            Some(v) => v.as_bytes().ok_or(Error::Malformed("full packet"))?,
            None => return Ok(&[]),
        }
    } else {
        payload
    };
    Ok(match pb::field(packet, 3)? {
        Some(v) => v.as_bytes().ok_or(Error::Malformed("packet data"))?,
        None => &[],
    })
}

/// Calls `f(type, bytes)` for each message of a packet's bit stream. `scratch` is reused.
pub fn for_each_message(
    data: &[u8],
    scratch: &mut Vec<u8>,
    mut f: impl FnMut(u32, &[u8]) -> Result<()>,
) -> Result<()> {
    let mut bits = Bits::new(data);
    while bits.remaining() > 8 {
        let kind = bits.read_ubitvar()?;
        let size = bits.read_varint32()? as usize;
        bits.read_bytes_into(size, scratch)?;
        f(kind, scratch)?;
    }
    Ok(())
}
