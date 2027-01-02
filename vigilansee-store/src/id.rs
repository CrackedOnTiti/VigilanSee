//! Identities: the demo hash and the keyed hash of a player.
//!
//! A raw SteamID is never stored. [`IdKey::player`] turns it into an HMAC-SHA256 under a key that
//! lives outside the data (`VIGILANSEE_ID_KEY`). The same player always gets the same id under the
//! same key, and the id cannot be linked back to the SteamID without the key.

use crate::StoreError;
use hmac::{Hmac, Mac};
use sha2::Sha256;
use std::fmt;

/// The environment variable that holds the key.
pub const ID_KEY_VAR: &str = "VIGILANSEE_ID_KEY";
/// Shortest key accepted, in bytes. HMAC-SHA256 takes any length; 32 bytes is its block of output.
pub const MIN_KEY_BYTES: usize = 32;

fn hex(bytes: &[u8]) -> String {
    const DIGITS: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for b in bytes {
        out.push(char::from(DIGITS[usize::from(b >> 4)]));
        out.push(char::from(DIGITS[usize::from(b & 0x0f)]));
    }
    out
}

fn is_hash(text: &str) -> bool {
    text.len() == 64 && text.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
}

/// The key of the player hash, held as a keyed HMAC ready to use. Its bytes are never printed.
#[derive(Clone)]
pub struct IdKey(Hmac<Sha256>);

impl fmt::Debug for IdKey {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("IdKey(..)")
    }
}

impl IdKey {
    /// A key of at least `MIN_KEY_BYTES` bytes.
    pub fn new(bytes: impl Into<Vec<u8>>) -> Result<Self, StoreError> {
        let bytes = bytes.into();
        if bytes.len() < MIN_KEY_BYTES {
            return Err(StoreError::IdKey(format!(
                "{ID_KEY_VAR} must hold at least {MIN_KEY_BYTES} bytes"
            )));
        }
        Hmac::<Sha256>::new_from_slice(&bytes)
            .map(Self)
            .map_err(|e| StoreError::IdKey(e.to_string()))
    }

    /// The key from `VIGILANSEE_ID_KEY`. Missing, empty or short is an error: the caller refuses to
    /// start.
    pub fn from_env() -> Result<Self, StoreError> {
        match std::env::var(ID_KEY_VAR) {
            Ok(value) if !value.is_empty() => Self::new(value.into_bytes()),
            Ok(_) => Err(StoreError::IdKey(format!("{ID_KEY_VAR} is empty"))),
            Err(_) => Err(StoreError::IdKey(format!("{ID_KEY_VAR} is not set"))),
        }
    }

    /// The player id of a SteamID (its text, as the extractor writes it).
    pub fn player(&self, steamid: &str) -> PlayerId {
        let mut mac = self.0.clone();
        mac.update(steamid.as_bytes());
        PlayerId(hex(&mac.finalize().into_bytes()))
    }
}

/// A player's keyed hash: 64 lowercase hex digits.
#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct PlayerId(String);

impl PlayerId {
    /// Read back a stored id. Fails if it is not 64 lowercase hex digits.
    pub fn parse(text: &str) -> Result<Self, StoreError> {
        if is_hash(text) {
            Ok(Self(text.to_string()))
        } else {
            Err(StoreError::Corrupt(format!("bad player id {text:?}")))
        }
    }

    pub fn as_str(&self) -> &str {
        &self.0
    }
}

impl fmt::Display for PlayerId {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

/// A demo's identity: the SHA-256 of its bytes, 64 lowercase hex digits.
#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct DemoHash(String);

impl DemoHash {
    /// Fails if `text` is not 64 lowercase hex digits.
    pub fn parse(text: &str) -> Result<Self, StoreError> {
        if is_hash(text) {
            Ok(Self(text.to_string()))
        } else {
            Err(StoreError::BadHash(text.to_string()))
        }
    }

    /// The hash of some bytes.
    pub fn of_bytes(bytes: &[u8]) -> Self {
        use sha2::Digest;
        Self(hex(&Sha256::digest(bytes)))
    }

    /// The hash of a file, read in blocks.
    pub fn of_file(path: &std::path::Path) -> std::io::Result<Self> {
        use sha2::Digest;
        use std::io::Read;
        let mut file = std::fs::File::open(path)?;
        let mut hasher = Sha256::new();
        let mut block = vec![0u8; 1 << 20];
        loop {
            let n = file.read(&mut block)?;
            if n == 0 {
                break;
            }
            hasher.update(&block[..n]);
        }
        Ok(Self(hex(&hasher.finalize())))
    }

    /// The hash of a finished SHA-256 digest.
    pub fn of_digest(digest: &[u8; 32]) -> Self {
        Self(hex(digest))
    }

    pub fn as_str(&self) -> &str {
        &self.0
    }
}

impl fmt::Display for DemoHash {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn key() -> IdKey {
        IdKey::new(vec![7u8; MIN_KEY_BYTES]).unwrap_or_else(|e| panic!("{e}"))
    }

    #[test]
    fn the_same_player_gets_the_same_id_and_another_key_another_id() {
        let a = key().player("100");
        assert_eq!(a, key().player("100"));
        assert_ne!(a, key().player("101"));
        let other = IdKey::new(vec![8u8; MIN_KEY_BYTES]).unwrap_or_else(|e| panic!("{e}"));
        assert_ne!(a, other.player("100"));
        assert!(is_hash(a.as_str()));
        let long = key().player("76500000000000042");
        assert!(!long.as_str().contains("76500000000000042"));
    }

    #[test]
    fn hmac_matches_rfc_4231_case_2() {
        // RFC 4231, test case 2: key "Jefe", data "what do ya want for nothing?".
        let mut mac = Hmac::<Sha256>::new_from_slice(b"Jefe").unwrap_or_else(|e| panic!("{e}"));
        mac.update(b"what do ya want for nothing?");
        assert_eq!(
            hex(&mac.finalize().into_bytes()),
            "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"
        );
    }

    #[test]
    fn short_keys_and_bad_hashes_are_refused() {
        assert!(IdKey::new(b"short".to_vec()).is_err());
        assert!(DemoHash::parse("ABC").is_err());
        assert!(DemoHash::parse(&"A".repeat(64)).is_err());
        assert!(DemoHash::parse(&"a".repeat(64)).is_ok());
        assert_eq!(
            DemoHash::of_bytes(b"abc").as_str(),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
    }

    #[test]
    fn the_key_is_not_printed() {
        assert_eq!(format!("{:?}", key()), "IdKey(..)");
    }
}
