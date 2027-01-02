//! A minimal protobuf reader: it walks the fields of one message and checks every length against
//! the bytes that are left. No schema and no allocation: callers pick the fields they need.

use crate::error::{Error, Result};

#[derive(Debug, Clone, Copy)]
pub enum Value<'a> {
    Varint(u64),
    Fixed64(u64),
    Bytes(&'a [u8]),
    Fixed32(u32),
}

impl<'a> Value<'a> {
    pub fn as_u64(self) -> Option<u64> {
        match self {
            Value::Varint(v) | Value::Fixed64(v) => Some(v),
            Value::Fixed32(v) => Some(v as u64),
            Value::Bytes(_) => None,
        }
    }
    /// int32 fields are sent as 64-bit two's complement varints.
    pub fn as_i32(self) -> Option<i32> {
        self.as_u64().map(|v| v as i64 as i32)
    }
    pub fn as_f32(self) -> Option<f32> {
        match self {
            Value::Fixed32(v) => Some(f32::from_bits(v)),
            _ => None,
        }
    }
    pub fn as_bytes(self) -> Option<&'a [u8]> {
        match self {
            Value::Bytes(b) => Some(b),
            _ => None,
        }
    }
    pub fn as_str(self) -> Result<&'a str> {
        let b = self
            .as_bytes()
            .ok_or(Error::Malformed("expected a string field"))?;
        std::str::from_utf8(b).map_err(|_| Error::BadUtf8)
    }
}

/// Reads a base-128 varint from `buf` at `*pos`, at most 10 bytes.
pub fn read_varint(buf: &[u8], pos: &mut usize) -> Result<u64> {
    let mut out = 0u64;
    for i in 0..10 {
        let b = *buf.get(*pos).ok_or(Error::Truncated("varint"))?;
        *pos += 1;
        out |= ((b & 0x7f) as u64) << (7 * i);
        if b & 0x80 == 0 {
            return Ok(out);
        }
    }
    Err(Error::BadVarint)
}

pub struct Fields<'a> {
    buf: &'a [u8],
    pos: usize,
}

pub fn fields(buf: &[u8]) -> Fields<'_> {
    Fields { buf, pos: 0 }
}

impl<'a> Iterator for Fields<'a> {
    type Item = Result<(u32, Value<'a>)>;

    fn next(&mut self) -> Option<Self::Item> {
        if self.pos >= self.buf.len() {
            return None;
        }
        Some(self.read_one())
    }
}

impl<'a> Fields<'a> {
    fn read_one(&mut self) -> Result<(u32, Value<'a>)> {
        let key = read_varint(self.buf, &mut self.pos)?;
        let number = (key >> 3) as u32;
        let value = match key & 7 {
            0 => Value::Varint(read_varint(self.buf, &mut self.pos)?),
            1 => {
                let end = self.pos.checked_add(8).ok_or(Error::Truncated("fixed64"))?;
                let b = self
                    .buf
                    .get(self.pos..end)
                    .ok_or(Error::Truncated("fixed64"))?;
                self.pos = end;
                Value::Fixed64(u64::from_le_bytes(b.try_into().unwrap()))
            }
            2 => {
                let len = read_varint(self.buf, &mut self.pos)?;
                let len = usize::try_from(len).map_err(|_| Error::Truncated("length"))?;
                let end = self
                    .pos
                    .checked_add(len)
                    .ok_or(Error::Truncated("length"))?;
                let b = self
                    .buf
                    .get(self.pos..end)
                    .ok_or(Error::Truncated("bytes field"))?;
                self.pos = end;
                Value::Bytes(b)
            }
            5 => {
                let end = self.pos.checked_add(4).ok_or(Error::Truncated("fixed32"))?;
                let b = self
                    .buf
                    .get(self.pos..end)
                    .ok_or(Error::Truncated("fixed32"))?;
                self.pos = end;
                Value::Fixed32(u32::from_le_bytes(b.try_into().unwrap()))
            }
            w => return Err(Error::BadWireType(w as u32)),
        };
        Ok((number, value))
    }
}

/// The last value of field `number` (protobuf semantics for a non-repeated field), if any.
pub fn field<'a>(buf: &'a [u8], number: u32) -> Result<Option<Value<'a>>> {
    let mut last = None;
    for f in fields(buf) {
        let (n, v) = f?;
        if n == number {
            last = Some(v);
        }
    }
    Ok(last)
}
