//! Intake: moves one untrusted file from `incoming/` into quarantine.
//!
//! First step of the secure demo intake (`docs/reference/demo-intake.md`).
//! It claims each submission with a rename, then validates and publishes a separate
//! read-only copy under its SHA-256. Refusals go to a private rejected directory.
//!
//! What this crate does **not** do, on purpose:
//! - It does not make quarantine `noexec`. That is a property of the volume.
//! - It does not apply per-tester quotas (they need the submitter identity, still undecided).
//! - The signature check filters accidents, not attackers (threat model T1). The sandbox is
//!   the real control.
//!
//! Error messages never contain the original file name, since names can identify players
//! (threat model T7).

use std::ffi::OsStr;
use std::fmt;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::path::{Component, Path, PathBuf};

#[cfg(unix)]
use std::os::unix::fs::{DirBuilderExt, MetadataExt, PermissionsExt};

use sha2::{Digest, Sha256};

/// First eight bytes of an uncompressed CS2 demo.
pub const CS2_MAGIC: &[u8; 8] = b"PBDEMS2\0";
/// First eight bytes of a Source 1 (CS:GO) demo, refused in v1.
const SOURCE1_MAGIC: &[u8; 8] = b"HL2DEMO\0";
/// Prefix of the temporary file written in quarantine before the final rename.
pub const PARTIAL_PREFIX: &str = ".partial-";

const COPY_BUFFER: usize = 64 * 1024;
const CLAIM_PREFIX: &str = "claim-";

/// Why a file was refused. None of these say anything about the file name.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Reason {
    /// Not a single plain file name: contains a separator, `..`, a root, or starts with `.`.
    InvalidName,
    /// A symbolic link, directory, FIFO, socket, device, or (on Unix) a file with several hard links.
    NotRegularFile,
    Empty,
    TooLarge {
        limit: u64,
    },
    /// Does not start with the CS2 demo signature.
    NotCs2Demo,
    /// A Source 1 demo (`HL2DEMO`), not supported in v1.
    Source1Demo,
    /// A compressed archive. v1 accepts uncompressed demos only (threat model T3).
    Compressed(&'static str),
    /// The source changed (size, date or identity) while it was being copied.
    ChangedDuringCopy,
    /// Exactly the same bytes are already in quarantine.
    Duplicate {
        sha256: String,
    },
}

impl fmt::Display for Reason {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Reason::InvalidName => write!(f, "invalid file name"),
            Reason::NotRegularFile => write!(f, "not a regular file"),
            Reason::Empty => write!(f, "empty file"),
            Reason::TooLarge { limit } => write!(f, "file larger than {limit} bytes"),
            Reason::NotCs2Demo => write!(f, "not a CS2 demo"),
            Reason::Source1Demo => write!(f, "Source 1 demo, not supported"),
            Reason::Compressed(format) => write!(f, "compressed file ({format}), not supported"),
            Reason::ChangedDuringCopy => write!(f, "file changed while it was being copied"),
            Reason::Duplicate { sha256 } => write!(f, "already in quarantine as {sha256}"),
        }
    }
}

/// `Rejected` blames the file; `Io` is our own failure (disk full, permissions...) and the
/// file may be retried later.
#[derive(Debug)]
pub enum IntakeError {
    Rejected(Reason),
    Io(io::Error),
}

impl fmt::Display for IntakeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            IntakeError::Rejected(reason) => write!(f, "rejected: {reason}"),
            IntakeError::Io(err) => write!(f, "intake I/O error: {err}"),
        }
    }
}

impl std::error::Error for IntakeError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            IntakeError::Rejected(_) => None,
            IntakeError::Io(err) => Some(err),
        }
    }
}

impl From<io::Error> for IntakeError {
    fn from(err: io::Error) -> Self {
        IntakeError::Io(err)
    }
}

fn reject<T>(reason: Reason) -> Result<T, IntakeError> {
    Err(IntakeError::Rejected(reason))
}

/// A file now in quarantine.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Admitted {
    /// Lowercase hex SHA-256 of the content. Also the file name in quarantine.
    pub sha256: String,
    pub size: u64,
    pub path: PathBuf,
}

/// The spool directories and size limit. The caller owns their permissions and retention.
#[derive(Debug, Clone)]
pub struct Intake {
    incoming: PathBuf,
    quarantine: PathBuf,
    rejected: PathBuf,
    pending: PathBuf,
    max_size: u64,
}

impl Intake {
    /// Directories must exist and be disjoint. Incoming and rejected must be on the
    /// same filesystem. Only the intake service should be able to modify rejected or quarantine.
    pub fn new(
        incoming: impl Into<PathBuf>,
        quarantine: impl Into<PathBuf>,
        rejected: impl Into<PathBuf>,
        max_size: u64,
    ) -> io::Result<Self> {
        let incoming = incoming.into().canonicalize()?;
        let quarantine = quarantine.into().canonicalize()?;
        let rejected = rejected.into().canonicalize()?;
        let directories = [&incoming, &quarantine, &rejected];
        for (index, dir) in directories.iter().enumerate() {
            if !dir.is_dir() {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidInput,
                    "intake directories must be directories",
                ));
            }
            if directories[..index]
                .iter()
                .any(|other| dir.starts_with(other) || other.starts_with(dir))
            {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidInput,
                    "intake directories must be disjoint",
                ));
            }
        }
        #[cfg(unix)]
        if incoming.metadata()?.dev() != rejected.metadata()?.dev() {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "incoming and rejected must be on the same filesystem",
            ));
        }
        let pending = rejected.join(".pending");
        let mut builder = fs::DirBuilder::new();
        #[cfg(unix)]
        builder.mode(0o700);
        match builder.create(&pending) {
            Ok(()) => {}
            Err(error)
                if error.kind() == io::ErrorKind::AlreadyExists
                    && fs::symlink_metadata(&pending)?.is_dir() => {}
            Err(error) => return Err(error),
        }
        // A previous attempt may have created .pending but failed to sync its parent.
        sync_directory(&rejected)?;
        Ok(Intake {
            incoming,
            quarantine,
            rejected,
            pending,
            max_size,
        })
    }

    /// Claims `incoming/<name>`. Success publishes `quarantine/<sha256>` and discards
    /// the claimed original. A refused submission is kept in `rejected/<claim>/` with
    /// its reason. An unfinished claim can be retried from `.pending/`.
    ///
    /// `name` must be a single non-hidden component. Producers publish complete
    /// submissions by renaming a hidden temporary file into place.
    pub fn admit(&self, name: &OsStr) -> Result<Admitted, IntakeError> {
        if !is_plain_name(name) {
            return reject(Reason::InvalidName);
        }
        let mut builder = tempfile::Builder::new();
        builder.prefix(CLAIM_PREFIX).rand_bytes(16);
        #[cfg(unix)]
        builder.permissions(fs::Permissions::from_mode(0o700));
        let slot = builder.tempdir_in(&self.pending)?;
        // Sync the new directory entry before moving the input into it.
        sync_directory(&self.pending)?;
        fs::rename(self.incoming.join(name), slot.path().join("input"))?;
        let slot = slot.keep();
        self.finish_claim(&slot)
    }

    /// Retry claims that still have an input in `.pending/`. Call at startup
    /// while no intake worker is running. An I/O error on one claim is returned
    /// alongside the other claims' results.
    pub fn recover_pending(&self) -> io::Result<Vec<Result<Admitted, IntakeError>>> {
        let entries = fs::read_dir(&self.pending)?.collect::<io::Result<Vec<_>>>()?;
        let mut results = Vec::new();
        for entry in entries {
            if !entry
                .file_name()
                .as_encoded_bytes()
                .starts_with(CLAIM_PREFIX.as_bytes())
            {
                continue;
            }
            match entry.file_type() {
                Ok(kind) if kind.is_dir() => {}
                Ok(_) => continue,
                Err(error) => {
                    results.push(Err(error.into()));
                    continue;
                }
            }
            let slot = entry.path();
            // A failed rename can leave an unpublished reason. The retry decides
            // again, and a duplicate may no longer be in quarantine.
            if let Err(error) = fs::remove_file(slot.join("reason.txt"))
                && error.kind() != io::ErrorKind::NotFound
            {
                results.push(Err(error.into()));
                continue;
            }
            match fs::symlink_metadata(slot.join("input")) {
                Ok(_) => results.push(self.finish_claim(&slot)),
                Err(error) if error.kind() == io::ErrorKind::NotFound => {
                    if let Err(error) =
                        fs::remove_dir(slot).and_then(|()| sync_directory(&self.pending))
                    {
                        results.push(Err(error.into()));
                    }
                }
                Err(error) => results.push(Err(error.into())),
            }
        }
        Ok(results)
    }

    fn finish_claim(&self, slot: &Path) -> Result<Admitted, IntakeError> {
        // Sync both sides of the rename before processing the claim, including on retry.
        sync_directory(slot)?;
        sync_directory(&self.incoming)?;

        let input = slot.join("input");
        match self.quarantine_copy(&input) {
            Ok(admitted) => {
                fs::remove_file(input)?;
                fs::remove_dir(slot)?;
                sync_directory(&self.pending)?;
                Ok(admitted)
            }
            Err(IntakeError::Rejected(reason)) => {
                let mut record = File::create(slot.join("reason.txt"))?;
                writeln!(record, "{reason}")?;
                record.sync_all()?;
                sync_directory(slot)?;
                let name = slot.file_name().ok_or_else(|| {
                    io::Error::new(io::ErrorKind::InvalidInput, "missing intake claim name")
                })?;
                fs::rename(slot, self.rejected.join(name))?;
                sync_directory(&self.rejected)?;
                sync_directory(&self.pending)?;
                reject(reason)
            }
            Err(error) => Err(error),
        }
    }

    fn quarantine_copy(&self, input: &Path) -> Result<Admitted, IntakeError> {
        let (source, opened) = open_regular_file(input)?;

        let declared = opened.len();
        if declared == 0 {
            return reject(Reason::Empty);
        }
        if declared > self.max_size {
            return reject(Reason::TooLarge {
                limit: self.max_size,
            });
        }

        // Dropped (and deleted) on every early return below.
        let mut partial = tempfile::Builder::new()
            .prefix(PARTIAL_PREFIX)
            .tempfile_in(&self.quarantine)?;
        let copied = copy_and_hash(&source, partial.as_file_mut(), self.max_size)?;

        if copied.size > self.max_size {
            return reject(Reason::TooLarge {
                limit: self.max_size,
            });
        }
        let closed = source.metadata()?;
        if copied.size != declared
            || closed.len() != declared
            || closed.modified().ok() != opened.modified().ok()
        {
            return reject(Reason::ChangedDuringCopy);
        }
        check_signature(&copied.head[..copied.head_len])?;

        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            partial
                .as_file()
                .set_permissions(fs::Permissions::from_mode(0o400))?;
        }
        partial.as_file().sync_all()?;

        let sha256 = to_hex(&copied.sha256);
        let path = self.quarantine.join(&sha256);
        match partial.persist_noclobber(&path) {
            Ok(_) => {}
            Err(err) if err.error.kind() == io::ErrorKind::AlreadyExists => {
                // A previous claim may have published the name but failed to sync it.
                // Remove our temporary copy before syncing the directory.
                drop(err.file);
                sync_directory(&self.quarantine)?;
                return reject(Reason::Duplicate { sha256 });
            }
            Err(err) => return Err(IntakeError::Io(err.error)),
        }
        sync_directory(&self.quarantine)?;

        Ok(Admitted {
            sha256,
            size: copied.size,
            path,
        })
    }
}

fn sync_directory(path: &Path) -> io::Result<()> {
    #[cfg(unix)]
    File::open(path)?.sync_all()?;
    #[cfg(not(unix))]
    let _ = path;
    Ok(())
}

/// One normal path component, not hidden. `..`, `a/b`, `/x`, `C:\x` and `.partial` all fail.
fn is_plain_name(name: &OsStr) -> bool {
    let mut components = Path::new(name).components();
    let single_normal = matches!(
        (components.next(), components.next()),
        (Some(Component::Normal(part)), None) if part == name
    );
    single_normal && !name.as_encoded_bytes().starts_with(b".")
}

/// Opens without following links (Unix) and checks the opened file is the one we inspected.
fn open_regular_file(path: &Path) -> Result<(File, fs::Metadata), IntakeError> {
    let inspected = fs::symlink_metadata(path)?;
    if !inspected.file_type().is_file() {
        return reject(Reason::NotRegularFile);
    }

    let mut options = OpenOptions::new();
    options.read(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        // NOFOLLOW: a link swapped in after the check fails with ELOOP.
        // NONBLOCK: a FIFO swapped in after the check cannot block us.
        options.custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK);
    }
    let file = match options.open(path) {
        Ok(file) => file,
        #[cfg(unix)]
        Err(err) if err.raw_os_error() == Some(libc::ELOOP) => {
            return reject(Reason::NotRegularFile);
        }
        Err(err) => return Err(err.into()),
    };

    let opened = file.metadata()?;
    if !opened.is_file() {
        return reject(Reason::NotRegularFile);
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        if (opened.dev(), opened.ino()) != (inspected.dev(), inspected.ino()) {
            return reject(Reason::ChangedDuringCopy);
        }
        if opened.nlink() != 1 {
            return reject(Reason::NotRegularFile);
        }
    }
    Ok((file, opened))
}

struct Copied {
    size: u64,
    sha256: [u8; 32],
    head: [u8; 8],
    head_len: usize,
}

/// Copies at most `max_size + 1` bytes, so a file growing during the copy is noticed without
/// reading it all.
fn copy_and_hash(source: impl Read, mut dest: impl Write, max_size: u64) -> io::Result<Copied> {
    let mut reader = source.take(max_size.saturating_add(1));
    let mut hasher = Sha256::new();
    let mut buffer = vec![0u8; COPY_BUFFER];
    let mut head = [0u8; 8];
    let mut head_len = 0;
    let mut size: u64 = 0;
    loop {
        let read = match reader.read(&mut buffer) {
            Ok(0) => break,
            Ok(read) => read,
            Err(err) if err.kind() == io::ErrorKind::Interrupted => continue,
            Err(err) => return Err(err),
        };
        let chunk = &buffer[..read];
        let take = (head.len() - head_len).min(chunk.len());
        head[head_len..head_len + take].copy_from_slice(&chunk[..take]);
        head_len += take;
        hasher.update(chunk);
        dest.write_all(chunk)?;
        size += read as u64;
    }
    dest.flush()?;
    Ok(Copied {
        size,
        sha256: hasher.finalize().into(),
        head,
        head_len,
    })
}

fn check_signature(head: &[u8]) -> Result<(), IntakeError> {
    const COMPRESSED: &[(&[u8], &str)] = &[
        (&[0x1f, 0x8b], "gzip"),
        (b"BZh", "bzip2"),
        (&[0x28, 0xb5, 0x2f, 0xfd], "zstd"),
        (&[0xfd, b'7', b'z', b'X', b'Z', 0x00], "xz"),
        (b"PK\x03\x04", "zip"),
        (&[b'7', b'z', 0xbc, 0xaf, 0x27, 0x1c], "7z"),
        (b"Rar!", "rar"),
    ];
    if head == CS2_MAGIC {
        return Ok(());
    }
    if head == SOURCE1_MAGIC {
        return reject(Reason::Source1Demo);
    }
    for (magic, format) in COMPRESSED {
        if head.starts_with(magic) {
            return reject(Reason::Compressed(format));
        }
    }
    reject(Reason::NotCs2Demo)
}

fn to_hex(bytes: &[u8]) -> String {
    use std::fmt::Write as _;
    let mut hex = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        let _ = write!(hex, "{byte:02x}");
    }
    hex
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::ffi::OsString;
    use tempfile::TempDir;

    const LIMIT: u64 = 1024;

    struct Dirs {
        _root: TempDir,
        incoming: PathBuf,
        quarantine: PathBuf,
        rejected: PathBuf,
        intake: Intake,
    }

    fn setup() -> Dirs {
        let root = tempfile::tempdir().unwrap();
        let incoming = root.path().join("incoming");
        let quarantine = root.path().join("quarantine");
        let rejected = root.path().join("rejected");
        fs::create_dir(&incoming).unwrap();
        fs::create_dir(&quarantine).unwrap();
        fs::create_dir(&rejected).unwrap();
        let intake = Intake::new(&incoming, &quarantine, &rejected, LIMIT).unwrap();
        Dirs {
            _root: root,
            incoming,
            quarantine,
            rejected,
            intake,
        }
    }

    fn demo(body_len: usize) -> Vec<u8> {
        let mut bytes = CS2_MAGIC.to_vec();
        bytes.extend((0..body_len).map(|i| (i % 251) as u8));
        bytes
    }

    impl Dirs {
        fn put(&self, name: &str, bytes: &[u8]) {
            fs::write(self.incoming.join(name), bytes).unwrap();
        }

        fn admit(&self, name: &str) -> Result<Admitted, IntakeError> {
            self.intake.admit(OsStr::new(name))
        }

        fn quarantine_names(&self) -> Vec<String> {
            let mut names: Vec<String> = fs::read_dir(&self.quarantine)
                .unwrap()
                .map(|entry| entry.unwrap().file_name().into_string().unwrap())
                .collect();
            names.sort();
            names
        }
    }

    fn reason(result: Result<Admitted, IntakeError>) -> Reason {
        match result {
            Err(IntakeError::Rejected(reason)) => reason,
            other => panic!("expected a rejection, got {other:?}"),
        }
    }

    #[test]
    fn admits_a_demo_under_its_hash() {
        let dirs = setup();
        let bytes = demo(500);
        dirs.put("match.dem", &bytes);

        let admitted = dirs.admit("match.dem").unwrap();

        let expected = to_hex(&Sha256::digest(&bytes));
        assert_eq!(admitted.sha256, expected);
        assert_eq!(admitted.size, bytes.len() as u64);
        assert_eq!(admitted.path, dirs.quarantine.join(&expected));
        assert_eq!(fs::read(&admitted.path).unwrap(), bytes);
        assert_eq!(dirs.quarantine_names(), vec![expected]);
        assert!(fs::read_dir(&dirs.incoming).unwrap().next().is_none());
    }

    #[test]
    fn rejected_input_and_reason_are_published_together() {
        let dirs = setup();
        dirs.put("bad.dem", b"invalid input");
        assert_eq!(reason(dirs.admit("bad.dem")), Reason::NotCs2Demo);
        assert!(fs::read_dir(&dirs.incoming).unwrap().next().is_none());
        let rejected: Vec<_> = fs::read_dir(&dirs.rejected)
            .unwrap()
            .map(|entry| entry.unwrap().path())
            .filter(|path| path.file_name().unwrap() != ".pending")
            .collect();
        assert_eq!(rejected.len(), 1);
        assert_eq!(
            fs::read(rejected[0].join("input")).unwrap(),
            b"invalid input"
        );
        assert_eq!(
            fs::read_to_string(rejected[0].join("reason.txt")).unwrap(),
            "not a CS2 demo\n"
        );
    }

    #[test]
    fn infrastructure_error_retains_claim_for_recovery() {
        let dirs = setup();
        let bytes = demo(13);
        dirs.put("original.dem", &bytes);
        fs::remove_dir(&dirs.quarantine).unwrap();
        assert!(matches!(
            dirs.admit("original.dem"),
            Err(IntakeError::Io(_))
        ));
        assert!(fs::read_dir(&dirs.incoming).unwrap().next().is_none());
        fs::create_dir(&dirs.quarantine).unwrap();
        let results = dirs.intake.recover_pending().unwrap();
        assert_eq!(results.len(), 1);
        assert_eq!(fs::read(&results[0].as_ref().unwrap().path).unwrap(), bytes);
        assert!(dirs.intake.recover_pending().unwrap().is_empty());
    }

    #[test]
    fn retry_can_admit_a_previously_rejected_duplicate() {
        let dirs = setup();
        let bytes = demo(13);
        dirs.put("original.dem", &bytes);
        let original = dirs.admit("original.dem").unwrap();
        let slot = dirs.intake.pending.join("claim-retry");
        fs::create_dir(&slot).unwrap();
        fs::write(slot.join("input"), &bytes).unwrap();

        // Prevent publication after the rejection reason has been written.
        let blocked = dirs.rejected.join("claim-retry");
        fs::write(&blocked, b"occupied").unwrap();
        assert!(matches!(
            dirs.intake.finish_claim(&slot),
            Err(IntakeError::Io(_))
        ));
        assert!(slot.join("reason.txt").is_file());

        fs::remove_file(blocked).unwrap();
        fs::remove_file(original.path).unwrap();
        let results = dirs.intake.recover_pending().unwrap();
        assert_eq!(results.len(), 1);
        assert_eq!(fs::read(&results[0].as_ref().unwrap().path).unwrap(), bytes);
        assert!(dirs.intake.recover_pending().unwrap().is_empty());
    }

    #[test]
    fn recovery_reports_a_failed_claim_alongside_a_successful_one() {
        let dirs = setup();
        let ready = dirs.intake.pending.join("claim-ready");
        fs::create_dir(&ready).unwrap();
        let bytes = demo(13);
        fs::write(ready.join("input"), &bytes).unwrap();
        let incomplete = dirs.intake.pending.join("claim-incomplete");
        fs::create_dir(&incomplete).unwrap();
        fs::write(incomplete.join("marker"), b"").unwrap();

        let results = dirs.intake.recover_pending().unwrap();
        assert_eq!(results.len(), 2);
        let admitted = results
            .iter()
            .find_map(|result| result.as_ref().ok())
            .unwrap();
        assert_eq!(fs::read(&admitted.path).unwrap(), bytes);
        assert!(
            results
                .iter()
                .any(|result| matches!(result, Err(IntakeError::Io(_))))
        );
        assert!(incomplete.is_dir());
    }

    #[test]
    fn two_workers_cannot_claim_the_same_submission() {
        let dirs = setup();
        dirs.put("match.dem", &demo(64));
        let (one, two) = std::thread::scope(|scope| {
            let one = scope.spawn(|| dirs.admit("match.dem"));
            let two = scope.spawn(|| dirs.admit("match.dem"));
            (one.join().unwrap(), two.join().unwrap())
        });
        assert_eq!([one, two].iter().filter(|result| result.is_ok()).count(), 1);
        assert_eq!(dirs.quarantine_names().len(), 1);
    }

    #[test]
    fn hex_is_lowercase_sha256() {
        // SHA-256 of "abc", from FIPS 180-2.
        assert_eq!(
            to_hex(&Sha256::digest(b"abc")),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
    }

    #[test]
    fn rejects_files_that_are_not_cs2_demos() {
        let cases: &[(&[u8], Reason)] = &[
            (b"MZ\x90\x00 an executable", Reason::NotCs2Demo),
            (b"#!/bin/sh\nrm -rf /\n", Reason::NotCs2Demo),
            (b"PBD", Reason::NotCs2Demo),
            (b"pbdems2\0 wrong case", Reason::NotCs2Demo),
            (b"HL2DEMO\0 source one", Reason::Source1Demo),
            (b"\x1f\x8b\x08 gzip", Reason::Compressed("gzip")),
            (b"BZh91AY bzip2", Reason::Compressed("bzip2")),
            (b"\x28\xb5\x2f\xfd zstd", Reason::Compressed("zstd")),
            (b"PK\x03\x04 zip", Reason::Compressed("zip")),
            (b"\xfd7zXZ\x00 xz", Reason::Compressed("xz")),
        ];
        let dirs = setup();
        for (i, (bytes, expected)) in cases.iter().enumerate() {
            let name = format!("sample{i}.dem");
            dirs.put(&name, bytes);
            assert_eq!(&reason(dirs.admit(&name)), expected, "case {i}");
        }
        assert!(dirs.quarantine_names().is_empty(), "nothing left behind");
    }

    #[test]
    fn rejects_an_empty_file() {
        let dirs = setup();
        dirs.put("empty.dem", b"");
        assert_eq!(reason(dirs.admit("empty.dem")), Reason::Empty);
    }

    #[test]
    fn size_limit_is_inclusive() {
        let dirs = setup();
        dirs.put("exact.dem", &demo(LIMIT as usize - CS2_MAGIC.len()));
        dirs.put("over.dem", &demo(LIMIT as usize - CS2_MAGIC.len() + 1));

        assert!(dirs.admit("exact.dem").is_ok());
        assert_eq!(
            reason(dirs.admit("over.dem")),
            Reason::TooLarge { limit: LIMIT }
        );
        assert_eq!(dirs.quarantine_names().len(), 1);
    }

    #[test]
    fn copy_stops_one_byte_after_the_limit() {
        // A source that keeps growing is cut off instead of being read to the end.
        let endless = io::repeat(0x41);
        let mut sink = Vec::new();
        let copied = copy_and_hash(endless, &mut sink, LIMIT).unwrap();
        assert_eq!(copied.size, LIMIT + 1);
        assert_eq!(sink.len() as u64, LIMIT + 1);
    }

    #[test]
    fn rejects_names_that_are_not_a_single_plain_name() {
        let dirs = setup();
        dirs.put("real.dem", &demo(10));
        let mut names = vec![
            "",
            ".",
            "..",
            "../real.dem",
            "../../x.dem",
            "incoming/../real.dem",
            "a/b.dem",
            "/etc/passwd",
            ".hidden.dem",
            ".partial-x",
        ];
        if cfg!(windows) {
            names.extend(["..\\real.dem", "C:\\x.dem", "C:x.dem", "a\\b.dem"]);
        }
        for name in names {
            assert_eq!(reason(dirs.admit(name)), Reason::InvalidName, "{name:?}");
        }
    }

    #[test]
    fn rejects_a_directory() {
        let dirs = setup();
        fs::create_dir(dirs.incoming.join("folder.dem")).unwrap();
        assert_eq!(reason(dirs.admit("folder.dem")), Reason::NotRegularFile);
    }

    #[test]
    fn missing_file_is_our_error_not_a_rejection() {
        let dirs = setup();
        assert!(matches!(dirs.admit("absent.dem"), Err(IntakeError::Io(_))));
    }

    #[test]
    fn exact_duplicate_is_reported_once() {
        let dirs = setup();
        let bytes = demo(100);
        dirs.put("first.dem", &bytes);
        dirs.put("renamed copy.dem", &bytes);

        let first = dirs.admit("first.dem").unwrap();
        assert_eq!(
            reason(dirs.admit("renamed copy.dem")),
            Reason::Duplicate {
                sha256: first.sha256.clone()
            }
        );
        assert_eq!(dirs.quarantine_names(), vec![first.sha256]);
        assert!(fs::read_dir(&dirs.incoming).unwrap().next().is_none());
    }

    #[test]
    fn errors_do_not_contain_the_file_name() {
        let dirs = setup();
        let name = "76561198000000000_PlayerName.dem";
        dirs.put(name, b"not a demo");
        let message = dirs.admit(name).unwrap_err().to_string();
        assert!(!message.contains("7656119"), "{message}");
        assert!(!message.contains("PlayerName"), "{message}");
    }

    #[test]
    fn intake_needs_three_disjoint_existing_directories() {
        let dirs = setup();
        assert!(Intake::new(&dirs.incoming, &dirs.incoming, &dirs.rejected, LIMIT).is_err());
        assert!(
            Intake::new(
                dirs.incoming.join("nope"),
                &dirs.quarantine,
                &dirs.rejected,
                LIMIT
            )
            .is_err()
        );
        dirs.put("file.dem", &demo(1));
        assert!(
            Intake::new(
                dirs.incoming.join("file.dem"),
                &dirs.quarantine,
                &dirs.rejected,
                LIMIT
            )
            .is_err()
        );
        let nested = dirs.incoming.join("nested");
        fs::create_dir(&nested).unwrap();
        assert!(Intake::new(&dirs.incoming, &nested, &dirs.rejected, LIMIT).is_err());
    }

    #[test]
    fn unicode_names_are_accepted() {
        let dirs = setup();
        // The name is only data: accents and emoji must not cause a rejection or a panic.
        let name = OsString::from("caf\u{e9} \u{1F600}.dem");
        fs::write(dirs.incoming.join(&name), demo(5)).unwrap();
        assert!(dirs.intake.admit(&name).is_ok());
    }

    #[cfg(unix)]
    mod unix {
        use super::*;
        use std::ffi::CString;
        use std::os::unix::ffi::OsStrExt;
        use std::os::unix::fs::{PermissionsExt, symlink};

        #[test]
        fn retry_syncs_the_parent_of_an_existing_pending_directory() {
            let dirs = setup();
            fs::remove_dir(&dirs.intake.pending).unwrap();
            let open = || Intake::new(&dirs.incoming, &dirs.quarantine, &dirs.rejected, LIMIT);
            // Allow creating .pending but deny opening its parent for fsync.
            let original = dirs.rejected.metadata().unwrap().permissions();
            fs::set_permissions(&dirs.rejected, fs::Permissions::from_mode(0o300)).unwrap();
            if File::open(&dirs.rejected).is_ok() {
                fs::set_permissions(&dirs.rejected, original).unwrap();
                eprintln!("skipping permission test: this user can still open the directory");
                return;
            }
            let first = open();
            let retry = open();
            fs::set_permissions(&dirs.rejected, original).unwrap();

            assert!(dirs.intake.pending.is_dir());
            for result in [first, retry] {
                assert!(
                    matches!(result, Err(err) if err.kind() == io::ErrorKind::PermissionDenied)
                );
            }
            open().unwrap();
        }

        #[test]
        fn recovery_keeps_the_claim_until_incoming_can_be_synced() {
            let dirs = setup();
            let bytes = demo(13);
            dirs.put("submitted.dem", &bytes);

            // Allow the rename but prevent opening incoming for fsync.
            let original = dirs.incoming.metadata().unwrap().permissions();
            fs::set_permissions(&dirs.incoming, fs::Permissions::from_mode(0o300)).unwrap();
            let Err(probe) = File::open(&dirs.incoming) else {
                fs::set_permissions(&dirs.incoming, original).unwrap();
                eprintln!("skipping permission test: this user can still open the directory");
                return;
            };
            let first = dirs.admit("submitted.dem");
            let retry = dirs.intake.recover_pending();
            fs::set_permissions(&dirs.incoming, original).unwrap();

            let denied = io::ErrorKind::PermissionDenied;
            assert_eq!(probe.kind(), denied);
            assert!(matches!(first, Err(IntakeError::Io(err)) if err.kind() == denied));
            let retry = retry.unwrap();
            assert!(
                matches!(retry.as_slice(), [Err(IntakeError::Io(err))] if err.kind() == denied),
                "expected pending recovery to report PermissionDenied, got {retry:?}"
            );
            assert!(!dirs.incoming.join("submitted.dem").exists());
            assert!(dirs.quarantine_names().is_empty());
            let pending = fs::read_dir(&dirs.intake.pending)
                .unwrap()
                .collect::<io::Result<Vec<_>>>()
                .unwrap();
            assert_eq!(pending.len(), 1);
            assert_eq!(fs::read(pending[0].path().join("input")).unwrap(), bytes);

            let restored = dirs.intake.recover_pending().unwrap();
            let [Ok(admitted)] = restored.as_slice() else {
                panic!("expected one successful recovery, got {restored:?}");
            };
            assert_eq!(fs::read(&admitted.path).unwrap(), bytes);
            assert_eq!(dirs.quarantine_names(), vec![admitted.sha256.clone()]);
            assert!(!pending[0].path().exists());
            assert!(dirs.intake.recover_pending().unwrap().is_empty());
        }

        #[test]
        fn recovery_keeps_the_claim_until_quarantine_can_be_synced() {
            let dirs = setup();
            let bytes = demo(13);
            dirs.put("submitted.dem", &bytes);
            // Permit publication but prevent opening the directory for fsync.
            let original = dirs.quarantine.metadata().unwrap().permissions();
            fs::set_permissions(&dirs.quarantine, fs::Permissions::from_mode(0o300)).unwrap();
            let Err(probe) = File::open(&dirs.quarantine) else {
                fs::set_permissions(&dirs.quarantine, original).unwrap();
                eprintln!("skipping permission test: this user can still open the directory");
                return;
            };
            let hash = to_hex(&Sha256::digest(&bytes));
            let first = dirs.admit("submitted.dem");
            let published = fs::read(dirs.quarantine.join(&hash));
            let retry = dirs.intake.recover_pending();
            fs::set_permissions(&dirs.quarantine, original).unwrap();

            let denied = io::ErrorKind::PermissionDenied;
            assert_eq!(probe.kind(), denied);
            assert_eq!(published.unwrap(), bytes);
            assert!(matches!(first, Err(IntakeError::Io(err)) if err.kind() == denied));
            assert!(matches!(
                retry.unwrap().as_slice(),
                [Err(IntakeError::Io(err))] if err.kind() == denied
            ));
            let mut restored = dirs.intake.recover_pending().unwrap();
            assert_eq!(restored.len(), 1);
            assert_eq!(
                reason(restored.pop().unwrap()),
                Reason::Duplicate { sha256: hash }
            );
            assert!(dirs.intake.recover_pending().unwrap().is_empty());
        }

        #[test]
        fn rejects_a_symlink_even_to_a_valid_demo() {
            let dirs = setup();
            let outside = dirs._root.path().join("outside.dem");
            fs::write(&outside, demo(10)).unwrap();
            symlink(&outside, dirs.incoming.join("link.dem")).unwrap();
            assert_eq!(reason(dirs.admit("link.dem")), Reason::NotRegularFile);
        }

        #[test]
        fn rejects_a_fifo_without_blocking() {
            let dirs = setup();
            let path = dirs.incoming.join("pipe.dem");
            let c_path = CString::new(path.as_os_str().as_bytes()).unwrap();
            assert_eq!(unsafe { libc::mkfifo(c_path.as_ptr(), 0o600) }, 0);
            assert_eq!(reason(dirs.admit("pipe.dem")), Reason::NotRegularFile);
        }

        #[test]
        fn rejects_a_hard_linked_file() {
            let dirs = setup();
            let outside = dirs._root.path().join("outside.dem");
            fs::write(&outside, demo(10)).unwrap();
            fs::hard_link(&outside, dirs.incoming.join("hard.dem")).unwrap();
            assert_eq!(reason(dirs.admit("hard.dem")), Reason::NotRegularFile);
        }

        #[test]
        fn rejects_a_device() {
            assert!(matches!(
                open_regular_file(Path::new("/dev/zero")),
                Err(IntakeError::Rejected(Reason::NotRegularFile))
            ));
        }

        #[test]
        fn quarantined_copy_is_read_only() {
            let dirs = setup();
            dirs.put("match.dem", &demo(10));
            let admitted = dirs.admit("match.dem").unwrap();
            let mode = fs::metadata(&admitted.path).unwrap().permissions().mode();
            assert_eq!(mode & 0o777, 0o400);
        }
    }
}
