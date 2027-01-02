//! Where a demo sits in our naming conventions, its play date, and the held-out guard.
//! Same rules as `ml/ticks/transform.py` (`DemoId`) and `ml/ticks/extract_ticks.py` (`played_on`).

use crate::error::{ExtractError, io};
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;

/// Path names of the held-out PGL Major Singapore 2026 set, as `bench/run.py` and the experiments
/// refuse them. There is no list of held-out hashes in the repository to check against.
const HELD_OUT: [&str; 3] = ["singapore", "heldout", "held_out"];

/// Refuse any path that names the held-out set (case-insensitive, anywhere in the path).
pub fn check_not_held_out(path: &Path) -> Result<(), ExtractError> {
    let text = path.to_string_lossy().to_lowercase();
    if HELD_OUT.iter().any(|name| text.contains(name)) {
        return Err(ExtractError::HeldOut(path.to_path_buf()));
    }
    Ok(())
}

/// `<match>/<map_game>[-pN].dem`, as in `ml/extract.py` and `ml/common.py`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DemoId {
    /// Parent folder of the `.dem`.
    pub match_folder: String,
    /// File stem without `-pN`.
    pub map_game: String,
    /// N of `-pN`, 0 when the map is a single file.
    pub part: i8,
    /// `<match>__<stem>`, the key of `data/fingerprints/<match>__<stem>.csv`.
    pub demo_id: String,
}

impl DemoId {
    pub fn of(path: &Path) -> Result<Self, ExtractError> {
        let bad = || ExtractError::BadPath(path.to_path_buf());
        let stem = path.file_stem().and_then(|s| s.to_str()).ok_or_else(bad)?;
        let match_folder = path
            .parent()
            .and_then(|p| p.file_name())
            .and_then(|s| s.to_str())
            .ok_or_else(bad)?;
        let (map_game, part) = split_part(stem);
        // transform.py keeps any N; the schema stores it as int8, so a larger N is refused here.
        let part = i8::try_from(part.unwrap_or(0)).map_err(|_| bad())?;
        Ok(Self {
            match_folder: match_folder.to_string(),
            map_game: map_game.to_string(),
            part,
            demo_id: format!("{match_folder}__{stem}"),
        })
    }

    pub fn output_dir(&self, root: &Path) -> PathBuf {
        root.join(&self.match_folder).join(&self.map_game)
    }

    pub fn output_path(&self, root: &Path, table: &str) -> PathBuf {
        let suffix = if self.part != 0 {
            format!("-p{}", self.part)
        } else {
            String::new()
        };
        self.output_dir(root)
            .join(format!("{table}{suffix}.parquet"))
    }

    /// The folder that marks this part as incomplete while it is written.
    pub fn staging_dir(&self, root: &Path) -> PathBuf {
        self.output_dir(root)
            .join(format!(".writing-{}", self.part))
    }
}

/// `re.search(r"-p(\d+)$", stem)`: the stem without the suffix, and N. An N too large for u64 is
/// kept in the stem, as no real split map has one.
fn split_part(stem: &str) -> (&str, Option<u64>) {
    let digits = stem.len() - stem.trim_end_matches(|c: char| c.is_ascii_digit()).len();
    let head = &stem[..stem.len() - digits];
    if digits == 0 || !head.ends_with("-p") {
        return (stem, None);
    }
    match stem[stem.len() - digits..].parse::<u64>() {
        Ok(n) => (&head[..head.len() - 2], Some(n)),
        Err(_) => (stem, None),
    }
}

/// Day the match was played = the `.dem` file's modification date, in UTC, ISO format.
pub fn played_on(path: &Path) -> Result<String, ExtractError> {
    let modified = path
        .metadata()
        .and_then(|m| m.modified())
        .map_err(io(path))?;
    let secs = match modified.duration_since(UNIX_EPOCH) {
        Ok(d) => d.as_secs() as i64,
        Err(e) => -(e.duration().as_secs_f64().ceil() as i64),
    };
    let (y, m, d) = civil_from_days(secs.div_euclid(86_400));
    Ok(format!("{y:04}-{m:02}-{d:02}"))
}

/// Days since 1970-01-01 to (year, month, day), proleptic Gregorian (Howard Hinnant's algorithm).
fn civil_from_days(z: i64) -> (i64, u32, u32) {
    let z = z + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    (yoe + era * 400 + i64::from(m <= 2), m, d)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn demo_id_follows_the_python_rules() {
        let id = DemoId::of(Path::new("data/demos/some-match/a-vs-b-m1-dust2-p02.dem")).unwrap();
        assert_eq!(id.match_folder, "some-match");
        assert_eq!(id.map_game, "a-vs-b-m1-dust2");
        assert_eq!(id.part, 2);
        assert_eq!(id.demo_id, "some-match__a-vs-b-m1-dust2-p02");
        let out = Path::new("out");
        assert_eq!(
            id.output_path(out, "ticks"),
            Path::new("out/some-match/a-vs-b-m1-dust2/ticks-p2.parquet")
        );
        let single = DemoId::of(Path::new("m/x-p.dem")).unwrap();
        assert_eq!((single.map_game.as_str(), single.part), ("x-p", 0));
        assert_eq!(
            single.output_path(out, "demo"),
            Path::new("out/m/x-p/demo.parquet")
        );
    }

    #[test]
    fn a_path_without_a_match_folder_is_refused() {
        assert!(matches!(
            DemoId::of(Path::new("/")),
            Err(ExtractError::BadPath(_))
        ));
    }

    #[test]
    fn held_out_names_are_refused() {
        for name in [
            "x/PGL-Major-Singapore-2026/a.dem",
            "data/heldout_singapore/m/a.dem",
            "held_out/a.dem",
        ] {
            assert!(
                matches!(
                    check_not_held_out(Path::new(name)),
                    Err(ExtractError::HeldOut(_))
                ),
                "{name}"
            );
        }
        assert!(check_not_held_out(Path::new("data/demos/iem-cologne/a.dem")).is_ok());
    }

    #[test]
    fn civil_dates() {
        assert_eq!(civil_from_days(0), (1970, 1, 1));
        assert_eq!(civil_from_days(20_546), (2026, 4, 3));
        assert_eq!(civil_from_days(-1), (1969, 12, 31));
        assert_eq!(civil_from_days(11_016), (2000, 2, 29));
    }
}
