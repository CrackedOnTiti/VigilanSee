//! Stage 2: game events. The descriptor list (GE_Source1LegacyGameEventList, message 205) gives
//! each event id a name and its key names; each event (GE_Source1LegacyGameEvent, 207) then
//! carries the values in descriptor order.

use std::collections::BTreeMap;

use crate::error::{Error, Result};
use crate::frames::{self, Decompressor, Limits};
use crate::pb;

pub const MSG_TICK: u32 = 4;
pub const MSG_EVENT_LIST: u32 = 205;
pub const MSG_EVENT: u32 = 207;

#[derive(Debug, Clone, PartialEq)]
pub enum Val {
    Str(String),
    Float(f32),
    Int(i64),
    Bool(bool),
    U64(u64),
}

#[derive(Debug, Clone)]
pub struct Descriptor {
    pub name: String,
    pub keys: Vec<(String, i32)>,
}

#[derive(Debug, Clone)]
pub struct Event {
    pub name: String,
    /// The tick of the frame that carries the event, as demoparser2 numbers ticks.
    pub tick: i64,
    /// The last net_Tick before the event: the server's own tick count.
    pub server_tick: i64,
    pub keys: Vec<(String, Val)>,
}

#[derive(Default)]
pub struct EventDecoder {
    pub descriptors: BTreeMap<i32, Descriptor>,
}

impl EventDecoder {
    pub fn read_list(&mut self, msg: &[u8]) -> Result<()> {
        for f in pb::fields(msg) {
            let (n, v) = f?;
            if n != 1 {
                continue;
            }
            let (mut id, mut name, mut keys) = (None, String::new(), Vec::new());
            for g in pb::fields(v.as_bytes().ok_or(Error::Malformed("descriptor"))?) {
                let (m, w) = g?;
                match m {
                    1 => id = w.as_i32(),
                    2 => name = w.as_str()?.to_string(),
                    3 => {
                        let (mut kt, mut kn) = (0, String::new());
                        for h in pb::fields(w.as_bytes().ok_or(Error::Malformed("key"))?) {
                            let (k, x) = h?;
                            match k {
                                1 => kt = x.as_i32().unwrap_or_default(),
                                2 => kn = x.as_str()?.to_string(),
                                _ => {}
                            }
                        }
                        keys.push((kn, kt));
                    }
                    _ => {}
                }
            }
            let id = id.ok_or(Error::Malformed("descriptor without id"))?;
            self.descriptors.insert(id, Descriptor { name, keys });
        }
        Ok(())
    }

    pub fn read_event(&self, msg: &[u8], tick: i64, server_tick: i64) -> Result<Event> {
        let (mut id, mut name, mut values) = (None, None, Vec::new());
        for f in pb::fields(msg) {
            let (n, v) = f?;
            match n {
                1 => name = Some(v.as_str()?.to_string()),
                2 => id = v.as_i32(),
                3 => values.push(read_key(
                    v.as_bytes().ok_or(Error::Malformed("event key"))?,
                )?),
                _ => {}
            }
        }
        let desc = id
            .and_then(|i| self.descriptors.get(&i))
            .ok_or(Error::Missing("event descriptor"))?;
        // A key count that differs from the descriptor is refused, not indexed past the end.
        if values.len() != desc.keys.len() {
            return Err(Error::Malformed(
                "event key count differs from its descriptor",
            ));
        }
        let keys = desc
            .keys
            .iter()
            .map(|(k, _)| k.clone())
            .zip(values)
            .collect();
        Ok(Event {
            name: name.unwrap_or_else(|| desc.name.clone()),
            tick,
            server_tick,
            keys,
        })
    }
}

fn read_key(buf: &[u8]) -> Result<Val> {
    let mut kind = 0;
    let mut val = None;
    for f in pb::fields(buf) {
        let (n, v) = f?;
        match n {
            1 => kind = v.as_i32().unwrap_or_default(),
            2 => val = Some(Val::Str(v.as_str()?.to_string())),
            3 => val = Some(Val::Float(v.as_f32().unwrap_or_default())),
            4..=6 => val = Some(Val::Int(v.as_i32().unwrap_or_default() as i64)),
            7 => val = Some(Val::Bool(v.as_u64().unwrap_or_default() != 0)),
            8 => val = Some(Val::U64(v.as_u64().unwrap_or_default())),
            _ => {}
        }
    }
    // A key whose value is the protobuf default is not written at all: rebuild it from the type.
    Ok(val.unwrap_or(match kind {
        1 => Val::Str(String::new()),
        2 => Val::Float(0.0),
        6 => Val::Bool(false),
        7 => Val::U64(0),
        _ => Val::Int(0),
    }))
}

/// net_Tick (message 4): field 1 is the tick.
pub fn read_tick(msg: &[u8]) -> Result<Option<i64>> {
    Ok(pb::field(msg, 1)?
        .and_then(|v| v.as_u64())
        .map(|t| t as i64))
}

/// Every game event of the demo, in order. `keep` decides which ones are returned.
pub fn parse_events(
    bytes: &[u8],
    limits: &Limits,
    mut keep: impl FnMut(&str) -> bool,
) -> Result<(Vec<Event>, BTreeMap<String, u64>)> {
    let mut dec = EventDecoder::default();
    let mut d = Decompressor::new(limits);
    let mut scratch = Vec::new();
    let mut out = Vec::new();
    let mut counts: BTreeMap<String, u64> = BTreeMap::new();
    let mut server_tick = 0i64;
    for frame in frames::frames(bytes, limits)? {
        let frame = frame?;
        let command = frame.command;
        if !matches!(command, frames::DEM_PACKET | frames::DEM_SIGNON_PACKET) {
            // Full packets repeat state for seeking; their events are not new events.
            continue;
        }
        let payload = d.payload(&frame)?;
        let data = frames::packet_data(command, payload)?;
        frames::for_each_message(data, &mut scratch, |kind, msg| {
            match kind {
                MSG_TICK => {
                    if let Some(t) = read_tick(msg)? {
                        server_tick = t;
                    }
                }
                MSG_EVENT_LIST => dec.read_list(msg)?,
                MSG_EVENT => {
                    let ev = dec.read_event(msg, frame.tick as i32 as i64, server_tick)?;
                    *counts.entry(ev.name.clone()).or_default() += 1;
                    if keep(&ev.name) {
                        out.push(ev);
                    }
                }
                _ => {}
            }
            Ok(())
        })?;
    }
    Ok((out, counts))
}
