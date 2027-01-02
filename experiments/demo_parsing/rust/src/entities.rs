//! Stage 3: entity and property decoding.
//!
//! The send tables (CSVCMsg_FlattenedSerializer) describe every networked class as a tree of
//! fields. Each entity update is a list of field paths (Huffman-coded path operations) followed by
//! one value per path. Values must be decoded in order to reach the next entity, so every field of
//! every class needs a decoder, even when only player fields are kept.
//!
//! The format rules here follow the public parsers: dotabuff/manta (field path ops, MIT) and
//! LaihoE/demoparser 0.42.2 (decoder choice per field type, MIT). See NOTICE.md. The code is
//! written for this prototype, with explicit bounds on every size read from the file.

use std::collections::HashMap;

use crate::bits::Bits;
use crate::error::{Error, Result};
use crate::frames::{self, Decompressor, Limits};
use crate::pb;

const MSG_TICK: u32 = 4;
const MSG_CREATE_STRING_TABLE: u32 = 44;
const MSG_UPDATE_STRING_TABLE: u32 = 45;
const MSG_CLEAR_STRING_TABLES: u32 = 51;
const MSG_PACKET_ENTITIES: u32 = 55;

/// Bounds on what the send tables and entity stream may ask for.
const MAX_TYPE_DEPTH: usize = 8;
const MAX_ENTITIES: usize = 1 << 14;
const MAX_PATHS_PER_UPDATE: usize = 100_000;
const MAX_STRING: usize = 1 << 16;
const MAX_STRING_TABLE_ENTRIES: i64 = 1 << 20;

// ---------------------------------------------------------------- decoders

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct QFloat {
    low: f32,
    high: f32,
    high_low_mul: f32,
    dec_mul: f32,
    bit_count: u32,
    flags: u32,
}

const QFF_ROUNDDOWN: u32 = 1;
const QFF_ROUNDUP: u32 = 2;
const QFF_ENCODE_ZERO: u32 = 4;
const QFF_ENCODE_INTEGERS: u32 = 8;

impl QFloat {
    /// Quantized float parameters. Same arithmetic as the public parsers, but a range that would
    /// need 32 bits or more is refused instead of looping.
    fn new(bit_count: u32, flags: i32, low: f32, high: f32) -> Result<Self> {
        let mut q = QFloat {
            low,
            high,
            high_low_mul: 0.0,
            dec_mul: 0.0,
            bit_count,
            flags: flags as u32,
        };
        if q.flags != 0 {
            if (q.low == 0.0 && q.flags & QFF_ROUNDDOWN != 0)
                || (q.high == 0.0 && q.flags & QFF_ROUNDUP != 0)
            {
                q.flags &= !QFF_ENCODE_ZERO;
            }
            if q.low == 0.0 && q.flags & QFF_ENCODE_ZERO != 0 {
                q.flags = (q.flags | QFF_ROUNDDOWN) & !QFF_ENCODE_ZERO;
            }
            if q.high == 0.0 && q.flags & QFF_ENCODE_ZERO != 0 {
                q.flags = (q.flags | QFF_ROUNDUP) & !QFF_ENCODE_ZERO;
            }
            if q.low > 0.0 || q.high < 0.0 {
                q.flags &= !QFF_ENCODE_ZERO;
            }
            if q.flags & QFF_ENCODE_INTEGERS != 0 {
                q.flags &= !(QFF_ROUNDUP | QFF_ROUNDDOWN | QFF_ENCODE_ZERO);
            }
        }
        let mut steps: u64 = 1 << q.bit_count;
        if q.flags & QFF_ROUNDDOWN != 0 {
            let offset = (q.high - q.low) / steps as f32;
            q.high -= offset;
        } else if q.flags & QFF_ROUNDUP != 0 {
            let offset = (q.high - q.low) / steps as f32;
            q.low += offset;
        }
        if q.flags & QFF_ENCODE_INTEGERS != 0 {
            let delta = (q.high - q.low).max(1.0);
            let log2 = delta.log2().ceil();
            if !(0.0..31.0).contains(&log2) {
                return Err(Error::Malformed(
                    "quantized float range needs 32 bits or more",
                ));
            }
            let range2: u64 = 1 << log2 as u32;
            let mut bits = q.bit_count;
            while (1u64 << bits) <= range2 {
                bits += 1;
            }
            if bits > 31 {
                return Err(Error::Malformed("quantized float needs 32 bits or more"));
            }
            if bits > q.bit_count {
                q.bit_count = bits;
                steps = 1 << bits;
            }
            let offset = range2 as f32 / steps as f32;
            q.high = q.low + (range2 as f32 - offset);
        }
        // Multipliers.
        let range = q.high - q.low;
        let high: u32 = if q.bit_count == 32 {
            0xFFFF_FFFE
        } else {
            (1u32 << q.bit_count) - 1
        };
        let mut high_mul = if range.abs() <= 0.0 {
            high as f32
        } else {
            high as f32 / range
        };
        if high_mul * range > high as f32 {
            for m in [0.9999f32, 0.99, 0.9, 0.8, 0.7] {
                high_mul = high as f32 / range * m;
                if high_mul * range <= high as f32 {
                    break;
                }
            }
        }
        q.high_low_mul = high_mul;
        q.dec_mul = 1.0 / (steps - 1) as f32;
        let quantize = |q: &QFloat, v: f32| -> f32 {
            if v < q.low {
                return q.low;
            }
            if v > q.high {
                return q.high;
            }
            let i = ((v - q.low) * q.high_low_mul) as u32;
            q.low + (q.high - q.low) * (i as f32 * q.dec_mul)
        };
        if q.flags & QFF_ROUNDDOWN != 0 && quantize(&q, q.low) == q.low {
            q.flags &= !QFF_ROUNDDOWN;
        }
        if q.flags & QFF_ROUNDUP != 0 && quantize(&q, q.high) == q.high {
            q.flags &= !QFF_ROUNDUP;
        }
        if q.flags & QFF_ENCODE_ZERO != 0 && quantize(&q, 0.0) == 0.0 {
            q.flags &= !QFF_ENCODE_ZERO;
        }
        Ok(q)
    }

    fn decode(&self, b: &mut Bits) -> Result<f32> {
        if self.flags & QFF_ROUNDDOWN != 0 && b.read_bool()? {
            return Ok(self.low);
        }
        if self.flags & QFF_ROUNDUP != 0 && b.read_bool()? {
            return Ok(self.high);
        }
        if self.flags & QFF_ENCODE_ZERO != 0 && b.read_bool()? {
            return Ok(0.0);
        }
        let v = b.read(self.bit_count)?;
        Ok(self.low + (self.high - self.low) * v as f32 * self.dec_mul)
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Decoder {
    Bool,
    Unsigned,
    Unsigned64,
    Signed,
    Fixed64,
    Fixed8,
    Fixed8Signed,
    Fixed8Unsigned64,
    NoScale,
    SimTime,
    Coord,
    QFloat(QFloat),
    VectorNormal,
    VectorNoScale,
    VectorCoord,
    QAnglePitchYaw,
    QAngle3(u8),
    QAngleVar,
    QAnglePrecise,
    String,
    BinaryBlock,
    Ammo,
    GameModeRules,
}

#[derive(Debug, Clone, PartialEq)]
pub enum Value {
    Bool(bool),
    U32(u32),
    U64(u64),
    I32(i32),
    F32(f32),
    Vec3([f32; 3]),
    Str(String),
}

/// demoparser's varint: stops after 5 bytes without an error. Kept, so both stay aligned.
fn varint_lenient(b: &mut Bits) -> Result<u32> {
    let mut out = 0u32;
    for i in 0..5 {
        let x = b.read(8)?;
        out |= (x & 0x7f) << (7 * i);
        if x & 0x80 == 0 {
            break;
        }
    }
    Ok(out)
}

fn bit_coord(b: &mut Bits) -> Result<f32> {
    let has_int = b.read_bool()?;
    let has_frac = b.read_bool()?;
    if !has_int && !has_frac {
        return Ok(0.0);
    }
    let negative = b.read_bool()?;
    let int = if has_int { b.read(14)? + 1 } else { 0 };
    let frac = if has_frac { b.read(5)? } else { 0 };
    let v = (int as f64 + frac as f64 * (1.0 / 32.0)) as f32;
    Ok(if negative { -v } else { v })
}

fn normal(b: &mut Bits) -> Result<f32> {
    let negative = b.read_bool()?;
    let len = b.read(11)?;
    let v = (len as f64 * (1.0 / 2048.0) - 1.0) as f32;
    Ok(if negative { -v } else { v })
}

impl Decoder {
    fn decode(&self, b: &mut Bits) -> Result<Value> {
        Ok(match self {
            Decoder::Bool => Value::Bool(b.read_bool()?),
            Decoder::Unsigned => Value::U32(varint_lenient(b)?),
            Decoder::Ammo => Value::U32(varint_lenient(b)?.saturating_sub(1)),
            Decoder::Unsigned64 => Value::U64(b.read_varint64()?),
            Decoder::Signed => {
                let v = varint_lenient(b)?;
                Value::I32(((v >> 1) as i32) ^ -((v & 1) as i32))
            }
            Decoder::Fixed64 => Value::U64(b.read_u64(64)?),
            Decoder::Fixed8 => Value::U32(b.read(8)?),
            Decoder::Fixed8Signed => Value::I32(b.read(8)? as u8 as i8 as i32),
            Decoder::Fixed8Unsigned64 => Value::U64(b.read(8)? as u64),
            Decoder::NoScale => Value::F32(b.read_f32()?),
            Decoder::SimTime => Value::F32(varint_lenient(b)? as f32 * (1.0 / 30.0)),
            Decoder::Coord => Value::F32(bit_coord(b)?),
            Decoder::QFloat(q) => Value::F32(q.decode(b)?),
            Decoder::VectorNoScale => Value::Vec3([b.read_f32()?, b.read_f32()?, b.read_f32()?]),
            Decoder::VectorCoord => Value::Vec3([bit_coord(b)?, bit_coord(b)?, bit_coord(b)?]),
            Decoder::VectorNormal => {
                let mut v = [0.0f32; 3];
                let (has_x, has_y) = (b.read_bool()?, b.read_bool()?);
                if has_x {
                    v[0] = normal(b)?;
                }
                if has_y {
                    v[1] = normal(b)?;
                }
                let negative_z = b.read_bool()?;
                let sum = v[0] * v[0] + v[1] * v[1];
                v[2] = if sum < 1.0 { (1.0 - sum).sqrt() } else { 0.0 };
                if negative_z {
                    v[2] = -v[2];
                }
                Value::Vec3(v)
            }
            Decoder::QAnglePitchYaw => {
                let a = |b: &mut Bits| -> Result<f32> { Ok(b.read_f32()? / (1u64 << 32) as f32) };
                Value::Vec3([a(b)?, a(b)?, a(b)?])
            }
            Decoder::QAngle3(bits) => {
                let n = *bits as u32;
                Value::Vec3([
                    f32::from_bits(b.read(n)?),
                    f32::from_bits(b.read(n)?),
                    f32::from_bits(b.read(n)?),
                ])
            }
            Decoder::QAngleVar | Decoder::QAnglePrecise => {
                let (hx, hy, hz) = (b.read_bool()?, b.read_bool()?, b.read_bool()?);
                let precise = *self == Decoder::QAnglePrecise;
                let one = |has: bool, b: &mut Bits| -> Result<f32> {
                    if !has {
                        return Ok(0.0);
                    }
                    if precise {
                        Ok(b.read(20)? as f32 * 360.0 / (1 << 20) as f32 - 180.0)
                    } else {
                        bit_coord(b)
                    }
                };
                Value::Vec3([one(hx, b)?, one(hy, b)?, one(hz, b)?])
            }
            Decoder::String => {
                let mut s = Vec::new();
                loop {
                    let c = b.read(8)? as u8;
                    if c == 0 {
                        break;
                    }
                    if s.len() >= MAX_STRING {
                        return Err(Error::TooLarge {
                            what: "entity string",
                            size: s.len() as u64,
                            limit: MAX_STRING as u64,
                        });
                    }
                    s.push(c);
                }
                Value::Str(String::from_utf8_lossy(&s).into_owned())
            }
            Decoder::BinaryBlock => {
                let n = varint_lenient(b)? as usize;
                let mut buf = Vec::new();
                b.read_bytes_into(n, &mut buf)?;
                Value::Str(String::from_utf8_lossy(&buf).into_owned())
            }
            Decoder::GameModeRules => {
                let v = b.read_bool()?;
                let _ = b.read_ubitvar()?;
                Value::Bool(v)
            }
        })
    }
}

// ---------------------------------------------------------------- field types and serializers

#[derive(Debug, Clone, Default)]
struct FieldType {
    base: String,
    generic: Option<Box<FieldType>>,
    pointer: bool,
    count: Option<i32>,
}

const POINTER_TYPES: [&str; 5] = [
    "CBodyComponent",
    "CLightComponent",
    "CPhysicsComponent",
    "CRenderComponent",
    "CPlayerLocalData",
];

/// Parses `base< generic >*[count]`, the same shape as the public parsers' regex, with a depth bound.
fn parse_type(s: &str, depth: usize) -> Result<FieldType> {
    if depth > MAX_TYPE_DEPTH {
        return Err(Error::Malformed("field type nested too deep"));
    }
    let base_end = s.find(['<', '[', '*']).unwrap_or(s.len());
    let mut ft = FieldType {
        base: s[..base_end].to_string(),
        ..Default::default()
    };
    if ft.base.is_empty() {
        return Err(Error::Malformed("empty field type"));
    }
    let mut rest = &s[base_end..];
    if let Some(inner) = rest.strip_prefix("< ")
        && let Some(close) = inner.rfind(" >")
    {
        ft.generic = Some(Box::new(parse_type(&inner[..close], depth + 1)?));
        rest = &inner[close + 2..];
    }
    if let Some(r) = rest.strip_prefix('*') {
        ft.pointer = true;
        rest = r;
    }
    if POINTER_TYPES.contains(&s) {
        ft.pointer = true;
    }
    if let Some(r) = rest.strip_prefix('[') {
        let n = r.split(']').next().unwrap_or("");
        ft.count = Some(n.parse::<i32>().unwrap_or(0));
    }
    Ok(ft)
}

fn base_decoder(name: &str) -> Option<Decoder> {
    use Decoder::*;
    Some(match name {
        "bool" => Bool,
        "char" | "CUtlString" | "CUtlSymbolLarge" | "CGlobalSymbol" => String,
        "int16" | "int32" | "int64" | "int8" => Signed,
        "uint16"
        | "uint32"
        | "uint8"
        | "color32"
        | "CGameSceneNodeHandle"
        | "Color"
        | "CUtlStringToken" => Unsigned,
        "GameTime_t" | "Quaternion" | "CTransform" => NoScale,
        "CBodyComponent" | "CPhysicsComponent" | "CRenderComponent" => Bool,
        "CUtlBinaryBlock" => BinaryBlock,
        "HSequence"
        | "AttachmentHandle_t"
        | "CEntityIndex"
        | "MoveCollide_t"
        | "MoveType_t"
        | "RenderMode_t"
        | "RenderFx_t"
        | "SolidType_t"
        | "SurroundingBoundsType_t"
        | "ModelConfigHandle_t"
        | "NPC_STATE"
        | "StanceType_t"
        | "AbilityPathType_t"
        | "WeaponState_t"
        | "DoorState_t"
        | "RagdollBlendDirection"
        | "BeamType_t"
        | "BeamClipStyle_t"
        | "EntityDisolveType_t"
        | "tablet_skin_state_t"
        | "CStrongHandle"
        | "CSWeaponMode"
        | "ESurvivalSpawnTileState"
        | "SpawnStage_t"
        | "ESurvivalGameRuleDecision_t"
        | "RelativeDamagedDirection_t"
        | "CSPlayerState"
        | "MedalRank_t"
        | "CSPlayerBlockingUseAction_t"
        | "MoveMountingAmount_t"
        | "QuestProgress::Reason" => Unsigned64,
        _ => return None,
    })
}

/// One field of the flattened serializer message, before it is placed in a class.
#[derive(Debug, Clone, Default)]
struct FieldDef {
    var_name: String,
    var_type: String,
    encoder: String,
    serializer_name: Option<String>,
    bit_count: i32,
    low: f32,
    high: f32,
    flags: i32,
    ft: FieldType,
}

impl FieldDef {
    fn float_decoder(&self) -> Result<Decoder> {
        if matches!(
            self.var_name.as_str(),
            "m_flSimulationTime" | "m_flAnimTime"
        ) {
            return Ok(Decoder::SimTime);
        }
        Ok(match self.encoder.as_str() {
            "coord" => Decoder::Coord,
            "m_flSimulationTime" => Decoder::SimTime,
            _ if self.bit_count <= 0 || self.bit_count >= 32 => Decoder::NoScale,
            _ => Decoder::QFloat(QFloat::new(
                self.bit_count as u32,
                self.flags,
                self.low,
                self.high,
            )?),
        })
    }

    fn vector_decoder(&self, n: u32) -> Result<Decoder> {
        if n == 3 && self.encoder == "normal" {
            return Ok(Decoder::VectorNormal);
        }
        Ok(match self.float_decoder()? {
            Decoder::NoScale => Decoder::VectorNoScale,
            Decoder::Coord => Decoder::VectorCoord,
            _ => Decoder::VectorNormal,
        })
    }

    fn uint_decoder(&self) -> Decoder {
        if self.encoder == "fixed64" {
            Decoder::Fixed64
        } else {
            Decoder::Unsigned64
        }
    }

    fn decoder(&self) -> Result<Decoder> {
        if self.var_name == "m_iClip1" {
            return Ok(Decoder::Ammo);
        }
        let mut d = match base_decoder(&self.ft.base) {
            Some(d) => d,
            None => {
                let name = self
                    .ft
                    .generic
                    .as_ref()
                    .map_or(self.ft.base.as_str(), |g| g.base.as_str());
                match name {
                    "float32" | "CNetworkedQuantizedFloat" => self.float_decoder()?,
                    "Vector" | "VectorWS" => self.vector_decoder(3)?,
                    "Vector2D" => self.vector_decoder(2)?,
                    "Vector4D" => self.vector_decoder(4)?,
                    "uint64" | "CStrongHandle" | "CEntityHandle" => self.uint_decoder(),
                    "QAngle" => match self.var_name.as_str() {
                        "m_angEyeAngles" => Decoder::QAnglePitchYaw,
                        _ if self.bit_count != 0 => {
                            Decoder::QAngle3(self.bit_count.clamp(0, 32) as u8)
                        }
                        _ => Decoder::QAngleVar,
                    },
                    "CHandle" => Decoder::Unsigned,
                    other => base_decoder(other).unwrap_or(Decoder::Unsigned),
                }
            }
        };
        match self.var_name.as_str() {
            "m_PredFloatVariables" | "m_OwnerOnlyPredNetFloatVariables" => d = Decoder::NoScale,
            "m_OwnerOnlyPredNetVectorVariables" | "m_PredVectorVariables" => {
                d = Decoder::VectorNoScale
            }
            "m_pGameModeRules" => d = Decoder::GameModeRules,
            _ => {}
        }
        if self.encoder == "qangle_precise" {
            d = Decoder::QAnglePrecise;
        }
        if self.encoder == "fixed8" {
            d = match d {
                Decoder::Signed => Decoder::Fixed8Signed,
                Decoder::Unsigned64 => Decoder::Fixed8Unsigned64,
                _ => Decoder::Fixed8,
            };
        }
        Ok(d)
    }

    fn is_pointer(&self) -> bool {
        self.ft.pointer || POINTER_TYPES.contains(&self.ft.base.as_str())
    }
    fn is_vector(&self) -> bool {
        self.serializer_name.is_some()
            || matches!(
                self.ft.base.as_str(),
                "CUtlVector" | "CNetworkUtlVectorBase"
            )
    }
    fn is_array(&self) -> bool {
        self.ft.count.is_some() && self.ft.base != "char"
    }
}

#[derive(Debug, Clone)]
pub enum Field {
    Value(Decoder),
    Array(Box<Field>),
    Vector(Box<Field>),
    /// An embedded class, by serializer index.
    Class(usize),
    Pointer(usize, Decoder),
    None,
}

#[derive(Debug, Clone)]
pub struct Serializer {
    pub name: String,
    pub fields: Vec<Field>,
    pub names: Vec<String>,
}

pub struct SendTables {
    pub serializers: Vec<Serializer>,
    pub by_name: HashMap<String, usize>,
}

fn symbol(symbols: &[&str], i: Option<u64>) -> Result<String> {
    let i = i.ok_or(Error::Malformed("missing symbol"))? as usize;
    symbols
        .get(i)
        .map(|s| s.to_string())
        .ok_or(Error::Missing("symbol"))
}

impl SendTables {
    /// From the DEM_SendTables payload: CDemoSendTables.data = varint length + serializer message.
    pub fn parse(payload: &[u8]) -> Result<SendTables> {
        let data = pb::field(payload, 1)?
            .and_then(|v| v.as_bytes())
            .ok_or(Error::Malformed("send tables"))?;
        let mut pos = 0;
        let n = pb::read_varint(data, &mut pos)? as usize;
        let msg = data
            .get(pos..pos.checked_add(n).ok_or(Error::Truncated("send tables"))?)
            .ok_or(Error::Truncated("send tables"))?;

        let mut symbols: Vec<&str> = Vec::new();
        let mut raw_fields: Vec<&[u8]> = Vec::new();
        let mut raw_sers: Vec<&[u8]> = Vec::new();
        for f in pb::fields(msg) {
            match f? {
                (1, v) => raw_sers.push(v.as_bytes().ok_or(Error::Malformed("serializer"))?),
                (2, v) => symbols.push(v.as_str()?),
                (3, v) => raw_fields.push(v.as_bytes().ok_or(Error::Malformed("field"))?),
                _ => {}
            }
        }
        let mut defs = Vec::with_capacity(raw_fields.len());
        for raw in &raw_fields {
            let mut d = FieldDef::default();
            let (mut type_sym, mut name_sym, mut ser_sym, mut enc_sym) = (None, None, None, None);
            let (mut has_low, mut has_high) = (false, false);
            for f in pb::fields(raw) {
                let (n, v) = f?;
                match n {
                    1 => type_sym = v.as_u64(),
                    2 => name_sym = v.as_u64(),
                    3 => d.bit_count = v.as_i32().unwrap_or_default(),
                    4 => (d.low, has_low) = (v.as_f32().unwrap_or_default(), true),
                    5 => (d.high, has_high) = (v.as_f32().unwrap_or_default(), true),
                    6 => d.flags = v.as_i32().unwrap_or_default(),
                    7 => ser_sym = v.as_u64(),
                    10 => enc_sym = v.as_u64(),
                    _ => {}
                }
            }
            // A missing low or high value is the proto default, 0, as the public parsers read it.
            if !has_low {
                d.low = 0.0;
            }
            if !has_high {
                d.high = 0.0;
            }
            d.var_type = symbol(&symbols, type_sym)?;
            d.var_name = symbol(&symbols, name_sym)?;
            d.serializer_name = ser_sym.map(|s| symbol(&symbols, Some(s))).transpose()?;
            d.encoder = enc_sym
                .map(|s| symbol(&symbols, Some(s)))
                .transpose()?
                .unwrap_or_default();
            d.ft = parse_type(&d.var_type, 0)?;
            defs.push(d);
        }
        // A field is built once, the first time a class uses it, with the classes known then.
        let mut built: Vec<Option<Field>> = vec![None; defs.len()];
        let mut tables = SendTables {
            serializers: Vec::new(),
            by_name: HashMap::new(),
        };
        for raw in &raw_sers {
            let (mut name_sym, mut idx) = (None, Vec::new());
            for f in pb::fields(raw) {
                match f? {
                    (1, v) => name_sym = v.as_u64(),
                    (3, pb::Value::Bytes(packed)) => {
                        let mut p = 0;
                        while p < packed.len() {
                            idx.push(pb::read_varint(packed, &mut p)? as usize);
                        }
                    }
                    (3, v) => idx.push(v.as_u64().unwrap_or(u64::MAX) as usize),
                    _ => {}
                }
            }
            let name = symbol(&symbols, name_sym)?;
            let mut fields = Vec::with_capacity(idx.len());
            let mut names = Vec::with_capacity(idx.len());
            for i in idx {
                let def = defs.get(i).ok_or(Error::Missing("field index"))?;
                if built[i].is_none() {
                    built[i] = Some(tables.build_field(def)?);
                }
                fields.push(built[i].clone().unwrap());
                names.push(def.var_name.clone());
            }
            let id = tables.serializers.len();
            tables.serializers.push(Serializer {
                name: name.clone(),
                fields,
                names,
            });
            tables.by_name.insert(name, id);
        }
        Ok(tables)
    }

    fn build_field(&self, d: &FieldDef) -> Result<Field> {
        let element = match &d.serializer_name {
            Some(name) => {
                let id = *self
                    .by_name
                    .get(name)
                    .ok_or(Error::Missing("field serializer"))?;
                if d.is_pointer() {
                    let dec = if name == "CCSGameModeRules" {
                        Decoder::GameModeRules
                    } else {
                        Decoder::Bool
                    };
                    Field::Pointer(id, dec)
                } else {
                    Field::Class(id)
                }
            }
            None => Field::Value(d.decoder()?),
        };
        // The same category order as the public parsers: pointer, vector, array.
        Ok(if d.is_pointer() {
            element
        } else if d.is_vector() {
            Field::Vector(Box::new(element))
        } else if d.is_array() {
            Field::Array(Box::new(element))
        } else {
            element
        })
    }

    fn inner<'a>(&'a self, f: &'a Field, i: i32) -> Result<&'a Field> {
        match f {
            Field::Array(e) | Field::Vector(e) => Ok(e),
            Field::Class(s) | Field::Pointer(s, _) => {
                let ser = &self.serializers[*s];
                usize::try_from(i)
                    .ok()
                    .and_then(|i| ser.fields.get(i))
                    .ok_or(Error::Malformed("field path out of range"))
            }
            _ => Err(Error::Malformed("field path into a value")),
        }
    }

    pub fn find(&self, ser: usize, fp: &FieldPath) -> Result<&Field> {
        let s = &self.serializers[ser];
        let mut f = usize::try_from(fp.path[0])
            .ok()
            .and_then(|i| s.fields.get(i))
            .ok_or(Error::Malformed("field path out of range"))?;
        for i in 1..=fp.last {
            f = self.inner(f, fp.path[i])?;
        }
        Ok(f)
    }

    /// The field path of a dotted name such as `CBodyComponent.m_cellX`, if the class has it.
    pub fn path_of(&self, ser: usize, dotted: &str) -> Option<FieldPath> {
        let mut fp = FieldPath {
            path: [0; 7],
            last: 0,
        };
        let mut s = ser;
        for (depth, part) in dotted.split('.').enumerate() {
            if depth >= 7 {
                return None;
            }
            let i = self.serializers[s].names.iter().position(|n| n == part)?;
            fp.path[depth] = i as i32;
            fp.last = depth;
            match &self.serializers[s].fields[i] {
                Field::Class(next) | Field::Pointer(next, _) => s = *next,
                _ => {}
            }
        }
        Some(fp)
    }
}

// ---------------------------------------------------------------- field paths

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct FieldPath {
    pub path: [i32; 7],
    pub last: usize,
}

impl FieldPath {
    fn at(&mut self, i: usize) -> Result<&mut i32> {
        self.path
            .get_mut(i)
            .ok_or(Error::Malformed("field path too deep"))
    }
    fn cur(&mut self) -> Result<&mut i32> {
        let l = self.last;
        self.at(l)
    }
    fn push(&mut self, v: i32) -> Result<()> {
        self.last += 1;
        *self.at(self.last)? = v;
        Ok(())
    }
    fn pop(&mut self, n: usize) -> Result<()> {
        for _ in 0..n {
            *self.cur()? = 0;
            self.last = self
                .last
                .checked_sub(1)
                .ok_or(Error::Malformed("field path pop below the root"))?;
        }
        Ok(())
    }
}

/// Huffman codes of the 40 path operations (prefix as written, first bit read first).
const HUFFMAN: [(u8, &str); 40] = [
    (0, "0"),
    (39, "10"),
    (8, "11000"),
    (2, "110010"),
    (29, "110011"),
    (4, "11010"),
    (30, "110110000"),
    (38, "1101100010"),
    (35, "1101100011000000"),
    (34, "1101100011000001"),
    (27, "110110001100001"),
    (25, "1101100011000100"),
    (24, "1101100011000101"),
    (33, "1101100011000110"),
    (28, "1101100011000111"),
    (13, "1101100011001000"),
    (15, "11011000110010010"),
    (14, "11011000110010011"),
    (6, "110110001100101"),
    (21, "11011000110011000"),
    (20, "11011000110011001"),
    (23, "11011000110011010"),
    (22, "11011000110011011"),
    (17, "11011000110011100"),
    (16, "11011000110011101"),
    (19, "11011000110011110"),
    (18, "11011000110011111"),
    (5, "110110001101"),
    (36, "11011000111"),
    (10, "11011001"),
    (7, "11011010"),
    (12, "110110110"),
    (37, "110110111"),
    (9, "11011100"),
    (31, "110111010"),
    (26, "110111011"),
    (32, "11011110"),
    (3, "11011111"),
    (1, "1110"),
    (11, "1111"),
];
const FINISH: u8 = 39;

pub struct PathDecoder {
    /// Indexed by the next 17 bits, read least significant first: (op, code length).
    table: Vec<(u8, u8)>,
}

impl Default for PathDecoder {
    fn default() -> Self {
        let mut table = vec![(255u8, 0u8); 1 << 17];
        for (op, code) in HUFFMAN {
            let len = code.len();
            let mut low = 0usize;
            for (i, c) in code.bytes().enumerate() {
                if c == b'1' {
                    low |= 1 << i;
                }
            }
            for high in 0..(1usize << (17 - len)) {
                table[low | (high << len)] = (op, len as u8);
            }
        }
        PathDecoder { table }
    }
}

impl PathDecoder {
    fn next_op(&self, b: &mut Bits) -> Result<u8> {
        let avail = b.remaining().min(17) as u32;
        let peek = b.peek(avail)? as usize;
        let (op, len) = self.table[peek];
        if op == 255 || len as u32 > avail {
            return Err(Error::Malformed("bad field path code"));
        }
        b.skip(len as u32)?;
        Ok(op)
    }

    /// Reads one update's field paths into `out`.
    pub fn read_paths(&self, b: &mut Bits, out: &mut Vec<FieldPath>) -> Result<()> {
        out.clear();
        let mut fp = FieldPath {
            path: [-1, 0, 0, 0, 0, 0, 0],
            last: 0,
        };
        loop {
            let op = self.next_op(b)?;
            if op == FINISH {
                return Ok(());
            }
            apply_op(op, b, &mut fp)?;
            if out.len() >= MAX_PATHS_PER_UPDATE {
                return Err(Error::TooLarge {
                    what: "field paths",
                    size: out.len() as u64,
                    limit: MAX_PATHS_PER_UPDATE as u64,
                });
            }
            out.push(fp);
        }
    }
}

fn apply_op(op: u8, b: &mut Bits, fp: &mut FieldPath) -> Result<()> {
    let fpv = |b: &mut Bits| -> Result<i32> { Ok(b.read_ubitvar_fp()? as i32) };
    let sv = |b: &mut Bits| -> Result<i32> { b.read_signed_varint32() };
    match op {
        0 => *fp.cur()? += 1,
        1 => *fp.cur()? += 2,
        2 => *fp.cur()? += 3,
        3 => *fp.cur()? += 4,
        4 => *fp.cur()? += fpv(b)? + 5,
        5 => fp.push(0)?,
        6 => fp.push(fpv(b)?)?,
        7 => {
            *fp.cur()? += 1;
            fp.push(0)?
        }
        8 => {
            *fp.cur()? += 1;
            fp.push(fpv(b)?)?
        }
        9 => {
            *fp.cur()? += fpv(b)?;
            fp.push(0)?
        }
        10 => {
            *fp.cur()? += fpv(b)? + 2;
            fp.push(fpv(b)? + 1)?
        }
        11 => {
            *fp.cur()? += b.read(3)? as i32 + 2;
            fp.push(b.read(3)? as i32 + 1)?
        }
        12 => {
            *fp.cur()? += b.read(4)? as i32 + 2;
            fp.push(b.read(4)? as i32 + 1)?
        }
        13..=24 => {
            // Push two or three, after a left delta of zero, one or n; values as ubitvar_fp or 5 bits.
            let k = op - 13;
            let (delta, count, pack5) = (k / 4, if k % 4 < 2 { 2 } else { 3 }, k % 2 == 1);
            match delta {
                0 => {}
                1 => *fp.cur()? += 1,
                _ => *fp.cur()? += b.read_ubitvar()? as i32 + 2,
            }
            for _ in 0..count {
                let v = if pack5 { b.read(5)? as i32 } else { fpv(b)? };
                fp.push(v)?;
            }
        }
        25 => {
            let n = b.read_ubitvar()?;
            *fp.cur()? += b.read_ubitvar()? as i32;
            for _ in 0..n.min(8) {
                fp.push(fpv(b)?)?;
            }
            if n > 8 {
                return Err(Error::Malformed("push of more than the path depth"));
            }
        }
        26 => {
            for i in 0..=fp.last {
                if b.read_bool()? {
                    *fp.at(i)? += sv(b)? + 1;
                }
            }
            let n = b.read_ubitvar()?;
            if n > 8 {
                return Err(Error::Malformed("push of more than the path depth"));
            }
            for _ in 0..n {
                fp.push(fpv(b)?)?;
            }
        }
        27 => {
            fp.pop(1)?;
            *fp.cur()? += 1
        }
        28 => {
            fp.pop(1)?;
            *fp.cur()? += fpv(b)? + 1
        }
        29 => {
            fp.pop(fp.last)?;
            *fp.at(0)? += 1
        }
        30 => {
            fp.pop(fp.last)?;
            *fp.at(0)? += fpv(b)? + 1
        }
        31 => {
            fp.pop(fp.last)?;
            *fp.at(0)? += b.read(3)? as i32 + 1
        }
        32 => {
            fp.pop(fp.last)?;
            *fp.at(0)? += b.read(6)? as i32 + 1
        }
        33 => {
            fp.pop(fpv(b)? as usize)?;
            *fp.cur()? += 1
        }
        34 => {
            fp.pop(fpv(b)? as usize)?;
            *fp.cur()? += sv(b)?
        }
        35 => {
            fp.pop(fpv(b)? as usize)?;
            for i in 0..=fp.last {
                if b.read_bool()? {
                    *fp.at(i)? += sv(b)?;
                }
            }
        }
        36 => {
            for i in 0..=fp.last {
                if b.read_bool()? {
                    *fp.at(i)? += sv(b)?;
                }
            }
        }
        37 => {
            let i = fp
                .last
                .checked_sub(1)
                .ok_or(Error::Malformed("no penultimate entry"))?;
            *fp.at(i)? += 1
        }
        38 => {
            for i in 0..=fp.last {
                if b.read_bool()? {
                    *fp.at(i)? += b.read(4)? as i32 - 7;
                }
            }
        }
        _ => return Err(Error::Malformed("unknown field path op")),
    }
    Ok(())
}

// ---------------------------------------------------------------- string tables (baselines)

#[derive(Debug, Clone)]
struct TableMeta {
    name: String,
    fixed: bool,
    size_bits: i32,
    flags: i32,
    varint_bits: bool,
    keys: Vec<String>,
}

fn parse_table_entries(
    meta: &mut TableMeta,
    data: &[u8],
    n: i64,
    baselines: &mut HashMap<u32, Vec<u8>>,
    d: &mut Decompressor,
) -> Result<()> {
    if !(0..=MAX_STRING_TABLE_ENTRIES).contains(&n) {
        return Err(Error::TooLarge {
            what: "string table entries",
            size: n.max(0) as u64,
            limit: MAX_STRING_TABLE_ENTRIES as u64,
        });
    }
    let keep = meta.name == "instancebaseline";
    let mut b = Bits::new(data);
    let mut idx: i64 = -1;
    let mut history: Vec<String> = Vec::new();
    let mut value = Vec::new();
    for _ in 0..n {
        idx += if b.read_bool()? {
            1
        } else {
            b.read_varint32()? as i64 + 1
        };
        let mut key = None;
        if b.read_bool()? {
            let k = if b.read_bool()? {
                let pos = b.read(5)? as usize;
                let len = b.read(5)? as usize;
                let tail = b.read_cstring(MAX_STRING)?;
                match history.get(pos) {
                    Some(prev) => format!(
                        "{}{}",
                        prev.get(..len.min(prev.len())).unwrap_or(prev),
                        tail
                    ),
                    None => tail,
                }
            } else {
                b.read_cstring(MAX_STRING)?
            };
            if history.len() >= 32 {
                history.remove(0);
            }
            history.push(k.clone());
            key = Some(k);
        }
        let mut has_value = false;
        if b.read_bool()? {
            has_value = true;
            let mut compressed = false;
            let bits = if meta.fixed {
                meta.size_bits.max(0) as u32
            } else {
                if meta.flags & 1 != 0 {
                    compressed = b.read_bool()?;
                }
                if meta.varint_bits {
                    b.read_ubitvar()?.saturating_mul(8)
                } else {
                    b.read(17)? * 8
                }
            };
            b.read_bytes_into((bits / 8) as usize, &mut value)?;
            if compressed {
                let frame = frames::Frame {
                    command: 0,
                    compressed: true,
                    tick: 0,
                    offset: 0,
                    raw: &value,
                };
                value = d.payload(&frame)?.to_vec();
            }
        }
        let slot = usize::try_from(idx).map_err(|_| Error::Malformed("string table index"))?;
        if slot > MAX_STRING_TABLE_ENTRIES as usize {
            return Err(Error::Malformed("string table index"));
        }
        if let Some(k) = key {
            if meta.keys.len() <= slot {
                meta.keys.resize(slot + 1, String::new());
            }
            meta.keys[slot] = k;
        }
        if keep
            && has_value
            && let Some(cls) = meta.keys.get(slot).and_then(|k| k.parse::<u32>().ok())
        {
            baselines.insert(cls, value.clone());
        }
    }
    Ok(())
}

// ---------------------------------------------------------------- entities

/// The player props this stage keeps. Everything else is decoded and dropped.
pub const PAWN_PROPS: [&str; 9] = [
    "CBodyComponent.m_cellX",
    "CBodyComponent.m_cellY",
    "CBodyComponent.m_cellZ",
    "CBodyComponent.m_vecX",
    "CBodyComponent.m_vecY",
    "CBodyComponent.m_vecZ",
    "m_angEyeAngles",
    "m_iHealth",
    "m_iTeamNum",
];
pub const CONTROLLER_PROPS: [&str; 3] = ["m_steamID", "m_hPlayerPawn", "m_iTeamNum"];

#[derive(Debug, Clone)]
struct Entity {
    class: usize,
    /// Values of the kept props, by their index in PAWN_PROPS or CONTROLLER_PROPS.
    kept: [Option<Value>; 9],
}

struct Class {
    serializer: usize,
    /// Field paths of the kept props (pawn or controller), if this is such a class.
    kept: Vec<FieldPath>,
    is_pawn: bool,
    is_controller: bool,
}

/// The value of an integer prop that could not be read.
pub const MISSING: i32 = i32::MIN;

/// One row per player per tick, like demoparser2's parse_ticks.
#[derive(Debug, Default)]
pub struct PlayerRows {
    pub tick: Vec<i32>,
    pub steamid: Vec<u64>,
    pub x: Vec<f32>,
    pub y: Vec<f32>,
    pub z: Vec<f32>,
    pub pitch: Vec<f32>,
    pub yaw: Vec<f32>,
    /// `MISSING` when the pawn is not known.
    pub health: Vec<i32>,
    pub team: Vec<i32>,
}

#[derive(Debug, Default)]
pub struct EntityStats {
    pub packet_entities: u64,
    pub creates: u64,
    pub updates: u64,
    pub deletes: u64,
    pub fields_decoded: u64,
    pub classes: usize,
    pub serializers: usize,
}

fn as_f32(v: &Option<Value>) -> Option<f32> {
    match v {
        Some(Value::F32(f)) => Some(*f),
        _ => None,
    }
}
fn as_u32(v: &Option<Value>) -> Option<u32> {
    match v {
        Some(Value::U32(u)) => Some(*u),
        _ => None,
    }
}
fn as_i(v: &Option<Value>) -> Option<i32> {
    match v {
        Some(Value::I32(i)) => Some(*i),
        Some(Value::U32(u)) => Some(*u as i32),
        Some(Value::U64(u)) => Some(*u as i32),
        _ => None,
    }
}

pub struct EntityParser {
    tables: Option<SendTables>,
    classes: Vec<Class>,
    class_bits: u32,
    baselines: HashMap<u32, Vec<u8>>,
    string_tables: Vec<TableMeta>,
    entities: Vec<Option<Entity>>,
    /// The players rows are emitted for: (pawn entity id, SteamID). See `track_player`.
    players: Vec<(usize, u64)>,
    paths: PathDecoder,
    fps: Vec<FieldPath>,
    pub stats: EntityStats,
    pub rows: PlayerRows,
    tick: i64,
    /// Last net_Tick seen (the server's own tick count).
    pub server_tick: i64,
}

impl Default for EntityParser {
    fn default() -> Self {
        EntityParser {
            tables: None,
            classes: Vec::new(),
            class_bits: 0,
            baselines: HashMap::new(),
            string_tables: Vec::new(),
            entities: Vec::new(),
            players: Vec::new(),
            paths: PathDecoder::default(),
            fps: Vec::new(),
            stats: EntityStats::default(),
            rows: PlayerRows::default(),
            tick: -1,
            server_tick: -1,
        }
    }
}

impl EntityParser {
    fn class_info(&mut self, payload: &[u8]) -> Result<()> {
        let tables = self
            .tables
            .as_ref()
            .ok_or(Error::Missing("send tables before class info"))?;
        let mut by_id: Vec<Option<Class>> = Vec::new();
        for f in pb::fields(payload) {
            let (n, v) = f?;
            if n != 1 {
                continue;
            }
            let (mut id, mut name) = (None, String::new());
            for g in pb::fields(v.as_bytes().ok_or(Error::Malformed("class"))?) {
                match g? {
                    (1, w) => id = w.as_u64(),
                    (2, w) => name = w.as_str()?.to_string(),
                    _ => {}
                }
            }
            let id = id.ok_or(Error::Malformed("class without id"))? as usize;
            if id >= 1 << 16 {
                return Err(Error::TooLarge {
                    what: "class id",
                    size: id as u64,
                    limit: 1 << 16,
                });
            }
            let serializer = *tables
                .by_name
                .get(&name)
                .ok_or(Error::Missing("class serializer"))?;
            let is_pawn = name == "CCSPlayerPawn";
            let is_controller = name == "CCSPlayerController";
            let wanted: &[&str] = if is_pawn {
                &PAWN_PROPS
            } else if is_controller {
                &CONTROLLER_PROPS
            } else {
                &[]
            };
            // A prop the class does not have gets a path no update can produce.
            let kept = wanted
                .iter()
                .map(|p| {
                    tables.path_of(serializer, p).unwrap_or(FieldPath {
                        path: [-2; 7],
                        last: 6,
                    })
                })
                .collect();
            if by_id.len() <= id {
                by_id.resize_with(id + 1, || None);
            }
            by_id[id] = Some(Class {
                serializer,
                kept,
                is_pawn,
                is_controller,
            });
        }
        let n = by_id.len();
        self.classes = by_id
            .into_iter()
            .map(|c| {
                c.unwrap_or(Class {
                    serializer: usize::MAX,
                    kept: vec![],
                    is_pawn: false,
                    is_controller: false,
                })
            })
            .collect();
        self.class_bits = (n as f64).log2().ceil() as u32;
        Ok(())
    }

    fn create_table(&mut self, msg: &[u8], d: &mut Decompressor) -> Result<()> {
        let mut meta = TableMeta {
            name: String::new(),
            fixed: false,
            size_bits: 0,
            flags: 0,
            varint_bits: false,
            keys: vec![],
        };
        let (mut n, mut data, mut compressed) = (0i64, &[][..], false);
        for f in pb::fields(msg) {
            let (k, v) = f?;
            match k {
                1 => meta.name = v.as_str()?.to_string(),
                2 => n = v.as_i32().unwrap_or_default() as i64,
                3 => meta.fixed = v.as_u64().unwrap_or_default() != 0,
                4 => meta.size_bits = v.as_i32().unwrap_or_default(),
                6 => meta.flags = v.as_i32().unwrap_or_default(),
                7 => data = v.as_bytes().ok_or(Error::Malformed("string data"))?,
                9 => compressed = v.as_u64().unwrap_or_default() != 0,
                10 => meta.varint_bits = v.as_u64().unwrap_or_default() != 0,
                _ => {}
            }
        }
        // Fixed-size entries read `user_data_size` bits, as the public parsers do.
        let owned;
        let data = if compressed {
            let frame = frames::Frame {
                command: 0,
                compressed: true,
                tick: 0,
                offset: 0,
                raw: data,
            };
            owned = d.payload(&frame)?.to_vec();
            &owned[..]
        } else {
            data
        };
        parse_table_entries(&mut meta, data, n, &mut self.baselines, d)?;
        self.string_tables.push(meta);
        Ok(())
    }

    fn update_table(&mut self, msg: &[u8], d: &mut Decompressor) -> Result<()> {
        let (mut id, mut n, mut data) = (0usize, 0i64, &[][..]);
        for f in pb::fields(msg) {
            match f? {
                (1, v) => id = v.as_u64().unwrap_or(u64::MAX) as usize,
                (2, v) => n = v.as_i32().unwrap_or_default() as i64,
                (3, v) => data = v.as_bytes().ok_or(Error::Malformed("string data"))?,
                _ => {}
            }
        }
        let mut meta = self
            .string_tables
            .get(id)
            .cloned()
            .ok_or(Error::Missing("string table"))?;
        parse_table_entries(&mut meta, data, n, &mut self.baselines, d)?;
        self.string_tables[id] = meta;
        Ok(())
    }

    /// Decodes one update (paths then values) into entity `id`.
    /// demoparser2's player rule: after each update of a controller, if its pawn handle is valid,
    /// its SteamID is not 0 and its own team is not spectator (1), its pawn is a player, and an
    /// older entry with the same SteamID is dropped. Entries are never removed otherwise.
    fn track_player(&mut self, id: usize) {
        let Some(Some(ent)) = self.entities.get(id) else {
            return;
        };
        if !self.classes[ent.class].is_controller {
            return;
        }
        let Some(handle) = as_u32(&ent.kept[1]) else {
            return;
        };
        if handle == 0x00FF_FFFF || handle == u32::MAX {
            return;
        }
        let steamid = match &ent.kept[0] {
            Some(Value::U64(s)) => *s,
            _ => 0,
        };
        if steamid == 0 || as_u32(&ent.kept[2]) == Some(1) {
            return;
        }
        let pawn = (handle & 0x3FFF) as usize;
        self.players.retain(|&(p, s)| s != steamid && p != pawn);
        self.players.push((pawn, steamid));
    }

    fn update(&mut self, b: &mut Bits, id: usize) -> Result<()> {
        self.decode_update(b, id)?;
        self.track_player(id);
        Ok(())
    }

    fn decode_update(&mut self, b: &mut Bits, id: usize) -> Result<()> {
        let tables = self.tables.as_ref().ok_or(Error::Missing("send tables"))?;
        let ent = self
            .entities
            .get_mut(id)
            .and_then(|e| e.as_mut())
            .ok_or(Error::Missing("entity"))?;
        let class = self.classes.get(ent.class).ok_or(Error::Missing("class"))?;
        if class.serializer == usize::MAX {
            return Err(Error::Missing("class serializer"));
        }
        self.paths.read_paths(b, &mut self.fps)?;
        for fp in &self.fps {
            let field = tables.find(class.serializer, fp)?;
            let dec = match field {
                Field::Value(d) | Field::Pointer(_, d) => *d,
                Field::Vector(_) => Decoder::Unsigned,
                _ => return Err(Error::Malformed("field path to a field without a decoder")),
            };
            let v = dec.decode(b)?;
            self.stats.fields_decoded += 1;
            if let Some(k) = class.kept.iter().position(|p| p == fp) {
                ent.kept[k] = Some(v);
            }
        }
        Ok(())
    }

    fn packet_entities(&mut self, msg: &[u8]) -> Result<()> {
        let (mut updated, mut data, mut pvs_bits) = (0i64, &[][..], 0u64);
        for f in pb::fields(msg) {
            match f? {
                (2, v) => updated = v.as_i32().unwrap_or_default() as i64,
                (7, v) => data = v.as_bytes().ok_or(Error::Malformed("entity data"))?,
                (16, v) => pvs_bits = v.as_u64().unwrap_or_default(),
                _ => {}
            }
        }
        if !(0..=MAX_ENTITIES as i64).contains(&updated) {
            return Err(Error::TooLarge {
                what: "updated entities",
                size: updated.max(0) as u64,
                limit: MAX_ENTITIES as u64,
            });
        }
        self.stats.packet_entities += 1;
        let mut b = Bits::new(data);
        let mut id: i64 = -1;
        for _ in 0..updated {
            id += 1 + b.read_ubitvar()? as i64;
            let slot = usize::try_from(id)
                .ok()
                .filter(|&s| s < MAX_ENTITIES)
                .ok_or(Error::Malformed("entity index"))?;
            match b.read(2)? {
                0b01 | 0b11 => {
                    self.stats.deletes += 1;
                    if let Some(e) = self.entities.get_mut(slot) {
                        *e = None;
                    }
                }
                0b10 => {
                    self.stats.creates += 1;
                    let class = b.read(self.class_bits)? as usize;
                    let _serial = b.read(17)?;
                    let _ = varint_lenient(&mut b)?;
                    if class >= self.classes.len() {
                        return Err(Error::Missing("class id"));
                    }
                    if self.entities.len() <= slot {
                        self.entities.resize(slot + 1, None);
                    }
                    self.entities[slot] = Some(Entity {
                        class,
                        kept: Default::default(),
                    });
                    if let Some(base) = self.baselines.get(&(class as u32)).cloned() {
                        let mut bb = Bits::new(&base);
                        self.update(&mut bb, slot)?;
                    }
                    self.update(&mut b, slot)?;
                }
                _ => {
                    if pvs_bits != 0 && b.read(2)? & 1 == 1 {
                        continue;
                    }
                    self.stats.updates += 1;
                    self.update(&mut b, slot)?;
                }
            }
        }
        Ok(())
    }

    /// One row per tracked player, at the frame tick, as demoparser2 does.
    /// Pawn fields are NaN (or `MISSING`) when the pawn is not known.
    fn collect_rows(&mut self, tick: i32) {
        for &(pawn_id, steamid) in &self.players {
            let none: [Option<Value>; 9] = Default::default();
            let k = match self.entities.get(pawn_id) {
                Some(Some(pawn)) if self.classes[pawn.class].is_pawn => &pawn.kept,
                _ => &none,
            };
            let coord = |cell: &Option<Value>, off: &Option<Value>| -> f32 {
                match (as_u32(cell), as_f32(off)) {
                    (Some(c), Some(o)) => c as f32 * 512.0 - 16384.0 + o,
                    _ => f32::NAN,
                }
            };
            let (pitch, yaw) = match &k[6] {
                Some(Value::Vec3(a)) => (a[0], a[1]),
                _ => (f32::NAN, f32::NAN),
            };
            let r = &mut self.rows;
            r.tick.push(tick);
            r.steamid.push(steamid);
            r.x.push(coord(&k[0], &k[3]));
            r.y.push(coord(&k[1], &k[4]));
            r.z.push(coord(&k[2], &k[5]));
            r.pitch.push(pitch);
            r.yaw.push(yaw);
            r.health.push(as_i(&k[7]).unwrap_or(MISSING));
            r.team.push(as_i(&k[8]).unwrap_or(MISSING));
        }
    }

    pub fn parse(&mut self, bytes: &[u8], limits: &Limits, collect: bool) -> Result<()> {
        let mut d = Decompressor::new(limits);
        // String tables have their own decompressor, so frame payloads are not copied.
        let mut d2 = Decompressor::new(limits);
        let mut scratch = Vec::new();
        for frame in frames::frames(bytes, limits)? {
            let frame = frame?;
            let command = frame.command;
            match command {
                frames::DEM_SEND_TABLES => {
                    let p = d.payload(&frame)?.to_vec();
                    let t = SendTables::parse(&p)?;
                    self.stats.serializers = t.serializers.len();
                    self.tables = Some(t);
                }
                frames::DEM_CLASS_INFO => {
                    let p = d.payload(&frame)?.to_vec();
                    self.class_info(&p)?;
                    self.stats.classes = self.classes.len();
                }
                frames::DEM_PACKET | frames::DEM_SIGNON_PACKET => {
                    let payload = d.payload(&frame)?;
                    let data = frames::packet_data(command, payload)?;
                    frames::for_each_message(data, &mut scratch, |kind, m| {
                        match kind {
                            MSG_TICK => {
                                if let Some(t) = pb::field(m, 1)?.and_then(|v| v.as_u64()) {
                                    self.server_tick = t as i64;
                                }
                            }
                            MSG_CREATE_STRING_TABLE => self.create_table(m, &mut d2)?,
                            MSG_UPDATE_STRING_TABLE => self.update_table(m, &mut d2)?,
                            MSG_CLEAR_STRING_TABLES => self.string_tables.clear(),
                            MSG_PACKET_ENTITIES => self.packet_entities(m)?,
                            _ => {}
                        }
                        Ok(())
                    })?;
                    if collect && command == frames::DEM_PACKET && frame.tick as i64 != self.tick {
                        self.tick = frame.tick as i64;
                        self.collect_rows(frame.tick as i32);
                    }
                }
                // Full packets repeat the state for seeking: a front-to-back parse skips them.
                _ => {}
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Packs a string of '0' / '1' into bytes, first bit in the lowest bit, as the stream reads it.
    fn pack(bits: &str) -> Vec<u8> {
        let mut out = vec![0u8; bits.len().div_ceil(8) + 4];
        for (i, c) in bits.bytes().enumerate() {
            if c == b'1' {
                out[i / 8] |= 1 << (i % 8);
            }
        }
        out
    }

    #[test]
    fn huffman_table_decodes_every_code() {
        let d = PathDecoder::default();
        for (op, code) in HUFFMAN {
            let data = pack(code);
            let mut b = Bits::new(&data);
            assert_eq!(d.next_op(&mut b).unwrap(), op, "code {code}");
            assert_eq!(b.remaining(), data.len() * 8 - code.len());
        }
    }

    #[test]
    fn huffman_codes_are_prefix_free() {
        for (a, ca) in HUFFMAN {
            for (b, cb) in HUFFMAN {
                if a != b {
                    assert!(!cb.starts_with(ca), "{ca} is a prefix of {cb}");
                }
            }
        }
    }

    #[test]
    fn plus_one_then_finish_gives_one_path() {
        // op 0 (PlusOne) is "0", finish is "10": one path, [0].
        let data = pack("010");
        let mut b = Bits::new(&data);
        let mut out = Vec::new();
        PathDecoder::default().read_paths(&mut b, &mut out).unwrap();
        assert_eq!(out.len(), 1);
        assert_eq!(out[0].path[0], 0);
        assert_eq!(out[0].last, 0);
    }

    #[test]
    fn pop_below_root_is_an_error() {
        let mut fp = FieldPath {
            path: [0; 7],
            last: 0,
        };
        assert!(fp.pop(1).is_err());
        let mut fp = FieldPath {
            path: [0; 7],
            last: 6,
        };
        assert!(fp.push(1).is_err());
    }

    #[test]
    fn quantized_float_wide_integer_range_is_refused() {
        // A range of 2^31 with ENCODE_INTEGERS: some parsers loop for ever on it.
        assert!(QFloat::new(8, 8, 0.0, 2.0e9).is_err());
        assert!(QFloat::new(8, 8, 0.0, 100.0).is_ok());
    }

    #[test]
    fn quantized_float_decodes_its_range() {
        let q = QFloat::new(8, 0, 0.0, 255.0).unwrap();
        let data = pack("11111111");
        assert!((q.decode(&mut Bits::new(&data)).unwrap() - 255.0).abs() < 1e-3);
        let data = pack("00000000");
        assert_eq!(q.decode(&mut Bits::new(&data)).unwrap(), 0.0);
    }

    #[test]
    fn field_types_parse_and_depth_is_bounded() {
        let t = parse_type("CNetworkUtlVectorBase< CHandle< CBaseEntity > >", 0).unwrap();
        assert_eq!(t.base, "CNetworkUtlVectorBase");
        assert_eq!(t.generic.as_ref().unwrap().base, "CHandle");
        let t = parse_type("uint32[4]", 0).unwrap();
        assert_eq!(t.count, Some(4));
        let t = parse_type("CBodyComponent*", 0).unwrap();
        assert!(t.pointer);
        let deep = "A< ".repeat(50) + "int32" + &" >".repeat(50);
        assert!(parse_type(&deep, 0).is_err());
    }

    #[test]
    fn bit_coord_zero_and_sign() {
        let data = pack("00");
        assert_eq!(bit_coord(&mut Bits::new(&data)).unwrap(), 0.0);
        // has_int, no frac, negative, int = 0 + 1.
        let data = pack("10100000000000000");
        assert_eq!(bit_coord(&mut Bits::new(&data)).unwrap(), -1.0);
    }
}
