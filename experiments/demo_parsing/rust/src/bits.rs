//! Bit reader for Source 2 packet data: bits are read least significant first. Every read checks
//! the bits that are left, so a short or corrupt buffer gives an error, never a panic.

use crate::error::{Error, Result};

pub struct Bits<'a> {
    buf: &'a [u8],
    /// Position in bits.
    pos: usize,
    len_bits: usize,
}

impl<'a> Bits<'a> {
    pub fn new(buf: &'a [u8]) -> Self {
        Bits {
            buf,
            pos: 0,
            len_bits: buf.len() * 8,
        }
    }

    pub fn remaining(&self) -> usize {
        self.len_bits - self.pos
    }

    pub fn position(&self) -> usize {
        self.pos
    }

    /// Up to 32 bits.
    #[inline]
    pub fn read(&mut self, n: u32) -> Result<u32> {
        debug_assert!(n <= 32);
        if n == 0 {
            return Ok(0);
        }
        if self.remaining() < n as usize {
            return Err(Error::Truncated("bits"));
        }
        let byte = self.pos / 8;
        let shift = self.pos % 8;
        // Load 8 bytes (fewer at the end of the buffer): enough for 32 bits at any shift.
        let mut window = [0u8; 8];
        let end = (byte + 8).min(self.buf.len());
        window[..end - byte].copy_from_slice(&self.buf[byte..end]);
        let word = u64::from_le_bytes(window) >> shift;
        self.pos += n as usize;
        Ok((word & ((1u64 << n) - 1)) as u32)
    }

    /// The next `n` bits (up to 32) without moving.
    #[inline]
    pub fn peek(&self, n: u32) -> Result<u32> {
        let pos = self.pos;
        let mut me = Bits {
            buf: self.buf,
            pos,
            len_bits: self.len_bits,
        };
        me.read(n)
    }

    pub fn skip(&mut self, n: u32) -> Result<()> {
        if self.remaining() < n as usize {
            return Err(Error::Truncated("bits"));
        }
        self.pos += n as usize;
        Ok(())
    }

    pub fn read_u64(&mut self, n: u32) -> Result<u64> {
        if n <= 32 {
            return Ok(self.read(n)? as u64);
        }
        let lo = self.read(32)? as u64;
        let hi = self.read(n - 32)? as u64;
        Ok(lo | (hi << 32))
    }

    pub fn read_bool(&mut self) -> Result<bool> {
        Ok(self.read(1)? == 1)
    }

    /// Message types in packets: 6 bits, of which the top two say how many more follow.
    pub fn read_ubitvar(&mut self) -> Result<u32> {
        let v = self.read(6)?;
        Ok(match v & 0b11_0000 {
            0b01_0000 => (v & 0b1111) | (self.read(4)? << 4),
            0b10_0000 => (v & 0b1111) | (self.read(8)? << 4),
            0b11_0000 => (v & 0b1111) | (self.read(28)? << 4),
            _ => v,
        })
    }

    /// The field path variant (entity updates).
    pub fn read_ubitvar_fp(&mut self) -> Result<u32> {
        if self.read_bool()? {
            return self.read(2);
        }
        if self.read_bool()? {
            return self.read(4);
        }
        if self.read_bool()? {
            return self.read(10);
        }
        if self.read_bool()? {
            return self.read(17);
        }
        self.read(31)
    }

    /// Base-128 varint, at most 5 bytes for 32 bits.
    pub fn read_varint32(&mut self) -> Result<u32> {
        let mut out = 0u32;
        for i in 0..5 {
            let b = self.read(8)?;
            out |= (b & 0x7f) << (7 * i);
            if b & 0x80 == 0 {
                return Ok(out);
            }
        }
        Err(Error::BadVarint)
    }

    pub fn read_varint64(&mut self) -> Result<u64> {
        let mut out = 0u64;
        for i in 0..10 {
            let b = self.read(8)? as u64;
            out |= (b & 0x7f) << (7 * i);
            if b & 0x80 == 0 {
                return Ok(out);
            }
        }
        Err(Error::BadVarint)
    }

    pub fn read_signed_varint32(&mut self) -> Result<i32> {
        let v = self.read_varint32()?;
        Ok(((v >> 1) as i32) ^ -((v & 1) as i32))
    }

    pub fn read_signed_varint64(&mut self) -> Result<i64> {
        let v = self.read_varint64()?;
        Ok(((v >> 1) as i64) ^ -((v & 1) as i64))
    }

    pub fn read_f32(&mut self) -> Result<f32> {
        Ok(f32::from_bits(self.read(32)?))
    }

    /// Copies `n` bytes into `out` (cleared first). The length is checked before `out` grows.
    pub fn read_bytes_into(&mut self, n: usize, out: &mut Vec<u8>) -> Result<()> {
        if n.checked_mul(8).is_none_or(|bits| bits > self.remaining()) {
            return Err(Error::Truncated("bytes in bit stream"));
        }
        out.clear();
        if self.pos.is_multiple_of(8) {
            let start = self.pos / 8;
            out.extend_from_slice(&self.buf[start..start + n]);
            self.pos += n * 8;
        } else {
            out.reserve(n);
            for _ in 0..n {
                out.push(self.read(8)? as u8);
            }
        }
        Ok(())
    }

    /// A zero-terminated string, at most `max` bytes.
    pub fn read_cstring(&mut self, max: usize) -> Result<String> {
        let mut out = Vec::new();
        loop {
            let b = self.read(8)? as u8;
            if b == 0 {
                break;
            }
            if out.len() >= max {
                return Err(Error::TooLarge {
                    what: "string",
                    size: out.len() as u64 + 1,
                    limit: max as u64,
                });
            }
            out.push(b);
        }
        String::from_utf8(out).map_err(|_| Error::BadUtf8)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_least_significant_bits_first() {
        let mut b = Bits::new(&[0b1010_1100, 0xff]);
        assert_eq!(b.read(2).unwrap(), 0b00);
        assert_eq!(b.read(3).unwrap(), 0b011);
        assert_eq!(b.read(3).unwrap(), 0b101);
        assert_eq!(b.read(8).unwrap(), 0xff);
        assert_eq!(b.read(1), Err(Error::Truncated("bits")));
    }

    #[test]
    fn varint_and_bytes_at_any_bit_offset() {
        // One bit of padding, then varint 300 (0xac 0x02), then the bytes 1, 2.
        let payload = [0xacu8, 0x02, 1, 2];
        let mut shifted = vec![0u8; payload.len() + 1];
        for (i, byte) in payload.iter().enumerate() {
            shifted[i] |= byte << 1;
            shifted[i + 1] |= byte >> 7;
        }
        let mut b = Bits::new(&shifted);
        assert!(!b.read_bool().unwrap());
        assert_eq!(b.read_varint32().unwrap(), 300);
        let mut out = vec![];
        b.read_bytes_into(2, &mut out).unwrap();
        assert_eq!(out, [1, 2]);
    }

    #[test]
    fn a_huge_length_is_refused_before_allocating() {
        let mut b = Bits::new(&[0; 4]);
        let mut out = vec![];
        assert!(b.read_bytes_into(usize::MAX / 2, &mut out).is_err());
        assert_eq!(out.capacity(), 0);
    }
}
