//! The scheduler with the local stages, end to end, on small synthetic demos: no network, no real
//! demo, no real SteamID.
//!
//! Admission, store and score are the real local stages. Parse is a stand-in that writes small
//! synthetic tables in place of the extractor's, since no real demo can be generated here. The
//! extractor itself is tested in `vigilansee-extract`.

use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Duration;

use arrow::array::{ArrayRef, BooleanArray, Float32Array, Float64Array, Int16Array, Int32Array};
use arrow::array::{RecordBatch, StringArray};
use arrow::datatypes::{Field, Schema};
use parquet::arrow::ArrowWriter;
use vigilansee_core::engine::ScoringReference;
use vigilansee_core::local::{CS2_MAGIC, Layout, LocalAdmit, LocalScore, LocalStore};
use vigilansee_core::scheduler::{Admitted, Config, Failure, Parse, Resources, Scheduler};
use vigilansee_features::FINGERPRINT_COLUMNS;
use vigilansee_store::status::{Stage, read_status};
use vigilansee_store::{DemoHash, IdKey, Outcome, SqliteStore, Storage};

const GIB: u64 = 1024 * 1024 * 1024;
/// Fake SteamIDs: the 765 prefix of real accounts with a made-up tail.
const PLAYERS: [&str; 2] = ["76500000000000001", "76500000000000002"];

struct TempDir(PathBuf);

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn write(path: &Path, columns: Vec<(&str, ArrayRef)>) {
    let fields: Vec<Field> = columns
        .iter()
        .map(|(n, a)| Field::new(*n, a.data_type().clone(), true))
        .collect();
    let batch = RecordBatch::try_new(
        Arc::new(Schema::new(fields)),
        columns.into_iter().map(|(_, a)| a).collect(),
    )
    .unwrap_or_else(|e| panic!("{e}"));
    let file = std::fs::File::create(path).unwrap_or_else(|e| panic!("{e}"));
    let mut w = ArrowWriter::try_new(file, batch.schema(), None).unwrap_or_else(|e| panic!("{e}"));
    w.write(&batch).unwrap_or_else(|e| panic!("{e}"));
    w.close().unwrap_or_else(|e| panic!("{e}"));
}

/// Stand-in for the extractor: a synthetic demo is the CS2 header then one byte, its seed. The
/// tables get habits,buy values near the reference means and a few ticks per player.
struct SyntheticParse {
    layout: Layout,
    mean: Vec<f64>,
    std: Vec<f64>,
}

impl Parse for SyntheticParse {
    fn parse(&self, demo: &Admitted) -> Result<Vec<u8>, Failure> {
        let bytes = std::fs::read(&demo.path).map_err(|e| Failure(e.to_string()))?;
        let seed = f64::from(bytes[CS2_MAGIC.len()]);
        let dir = self.layout.tables(&demo.id.0);
        std::fs::create_dir_all(&dir).map_err(|e| Failure(e.to_string()))?;

        let n = 40;
        let mut sid = vec![];
        let mut tick = vec![];
        let mut phase = vec![];
        let mut vx = vec![];
        let mut jump = vec![];
        let mut inspect = vec![];
        for (p, id) in PLAYERS.iter().enumerate() {
            for t in 0..n {
                sid.push(*id);
                tick.push(t);
                phase.push(if t == 0 { "freeze" } else { "live" });
                vx.push(if (t + p as i32) % 3 == 0 {
                    0.0f32
                } else {
                    250.0
                });
                jump.push(t % (5 + p as i32 + seed as i32) == 1);
                inspect.push(t == 7 + p as i32);
            }
        }
        let len = sid.len();
        write(
            &dir.join("ticks.parquet"),
            vec![
                ("steamid", Arc::new(StringArray::from(sid))),
                ("tick", Arc::new(Int32Array::from(tick))),
                ("round", Arc::new(Int16Array::from(vec![0i16; len]))),
                ("phase", Arc::new(StringArray::from(phase))),
                ("alive", Arc::new(BooleanArray::from(vec![true; len]))),
                ("vx", Arc::new(Float32Array::from(vx))),
                ("vy", Arc::new(Float32Array::from(vec![0.0f32; len]))),
                ("yaw", Arc::new(Float32Array::from(vec![0.0f32; len]))),
                ("btn_inspect", Arc::new(BooleanArray::from(inspect))),
                ("btn_jump", Arc::new(BooleanArray::from(jump))),
                (
                    "btn_scroll_jump",
                    Arc::new(BooleanArray::from(vec![false; len])),
                ),
            ],
        );
        let mut columns: Vec<(&str, ArrayRef)> = vec![
            ("player", Arc::new(StringArray::from(PLAYERS.to_vec()))),
            (
                "name",
                Arc::new(StringArray::from(vec!["player one", "player two"])),
            ),
        ];
        for (i, c) in FINGERPRINT_COLUMNS.iter().enumerate() {
            let values: Vec<f64> = (0..PLAYERS.len())
                .map(|p| self.mean[i] + self.std[i] * 0.1 * (seed + p as f64))
                .collect();
            columns.push((c, Arc::new(Float64Array::from(values))));
        }
        write(&dir.join("fingerprint.parquet"), columns);
        write(
            &dir.join("demo.parquet"),
            vec![("map", Arc::new(StringArray::from(vec!["de_synthetic"])))],
        );
        Ok(Vec::new())
    }
}

fn reference_path() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("reference/reference-v2.json")
}

/// Means and spreads of the reference's habits,buy columns, in `FINGERPRINT_COLUMNS` order.
fn baseline() -> (Vec<f64>, Vec<f64>) {
    let text = std::fs::read_to_string(reference_path()).unwrap_or_else(|e| panic!("{e}"));
    let v: serde_json::Value = serde_json::from_str(&text).unwrap_or_else(|e| panic!("{e}"));
    let b = &v["baseline"];
    let mut mean = vec![0.0; FINGERPRINT_COLUMNS.len()];
    let mut std = vec![1.0; FINGERPRINT_COLUMNS.len()];
    for (j, column) in b["columns"].as_array().into_iter().flatten().enumerate() {
        if let Some(i) = FINGERPRINT_COLUMNS
            .iter()
            .position(|c| Some(*c) == column.as_str())
        {
            mean[i] = b["mean"][j].as_f64().unwrap_or(0.0);
            std[i] = b["std"][j].as_f64().unwrap_or(1.0);
        }
    }
    (mean, std)
}

fn synthetic_demo(seed: u8) -> Vec<u8> {
    let mut bytes = CS2_MAGIC.to_vec();
    bytes.push(seed);
    bytes
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn three_demos_of_the_same_players_give_two_without_history_then_a_score() {
    let root =
        TempDir(std::env::temp_dir().join(format!("vigilansee-pipeline-{}", std::process::id())));
    let _ = std::fs::remove_dir_all(&root.0);
    let incoming = root.0.join("incoming");
    let data = root.0.join("data");
    std::fs::create_dir_all(&incoming).unwrap_or_else(|e| panic!("{e}"));
    let layout = Layout::new(&data);

    let key = IdKey::new(vec![9u8; 32]).unwrap_or_else(|e| panic!("{e}"));
    let storage: Arc<dyn Storage> =
        Arc::new(SqliteStore::open(&data).unwrap_or_else(|e| panic!("{e}")));
    let reference =
        Arc::new(ScoringReference::load(&reference_path()).unwrap_or_else(|e| panic!("{e}")));
    let (mean, std) = baseline();
    let config = Config {
        incoming: incoming.clone(),
        scan_interval: Duration::from_millis(10),
        memory_per_job: GIB,
        cpus_per_job: 1,
        parse_timeout: Duration::from_secs(20),
        sandbox_timeout: Duration::from_secs(10),
    };
    let scheduler = Scheduler::new(
        config,
        Resources {
            free_memory: 4 * GIB,
            cores: 2,
        },
        LocalAdmit::new(incoming.clone(), layout.clone(), storage.clone())
            .unwrap_or_else(|e| panic!("{e}")),
        SyntheticParse {
            layout: layout.clone(),
            mean,
            std,
        },
        LocalStore::new(layout.clone(), storage.clone(), key.clone()),
        LocalScore::new(layout.clone(), storage.clone(), reference),
    )
    .unwrap_or_else(|e| panic!("{e}"));

    let hashes: Vec<DemoHash> = (1..=3)
        .map(|s| DemoHash::of_bytes(&synthetic_demo(s)))
        .collect();
    let driver = {
        let (storage, incoming, hashes) = (storage.clone(), incoming.clone(), hashes.clone());
        async move {
            // One demo at a time, so the storage order is the drop order.
            for (seed, hash) in (1u8..).zip(&hashes) {
                std::fs::write(
                    incoming.join(format!("tester-upload-{seed}.dem")),
                    synthetic_demo(seed),
                )
                .unwrap_or_else(|e| panic!("{e}"));
                for _ in 0..2000 {
                    if storage.scores(hash).is_ok_and(|s| !s.is_empty()) {
                        break;
                    }
                    tokio::time::sleep(Duration::from_millis(10)).await;
                }
            }
            std::fs::write(incoming.join("not-a-demo.dem"), b"HL2DEMO\0old")
                .unwrap_or_else(|e| panic!("{e}"));
            for _ in 0..2000 {
                if std::fs::read_dir(&incoming).is_ok_and(|mut d| d.next().is_none()) {
                    break;
                }
                tokio::time::sleep(Duration::from_millis(10)).await;
            }
        }
    };
    tokio::time::timeout(Duration::from_secs(60), scheduler.run(driver))
        .await
        .unwrap_or_else(|_| panic!("the pipeline did not finish"))
        .unwrap_or_else(|e| panic!("{e}"));

    let ids: Vec<_> = PLAYERS.iter().map(|s| key.player(s)).collect();
    for hash in &hashes[..2] {
        let scores = storage.scores(hash).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(scores.len(), 2);
        for s in &scores {
            assert!(matches!(s.outcome, Outcome::NoHistory { .. }), "{s:?}");
        }
    }
    let last = storage.scores(&hashes[2]).unwrap_or_else(|e| panic!("{e}"));
    assert_eq!(last.len(), 2);
    for s in &last {
        assert!(ids.contains(&s.player));
        match &s.outcome {
            Outcome::Scored {
                profile,
                score,
                typicality,
                ..
            } => {
                assert_eq!(profile, &vec![hashes[1].clone(), hashes[0].clone()]);
                assert!((0.0..=1.0).contains(score));
                assert_eq!(*score, 1.0 - typicality);
            }
            other => panic!("{other:?}"),
        }
    }
    let (map, players) = storage
        .map(&hashes[2])
        .unwrap_or_else(|e| panic!("{e}"))
        .unwrap_or_else(|| panic!("stored"));
    assert_eq!(map.map.as_deref(), Some("de_synthetic"));
    assert!(
        players
            .iter()
            .any(|p| p.name.as_deref() == Some("player one"))
    );

    // Quarantine keeps the three demos under their hash; the tables are gone; nothing pending.
    for hash in &hashes {
        assert!(layout.quarantined(hash.as_str()).exists());
        assert!(!layout.tables(hash.as_str()).exists());
    }
    let pending = std::fs::read_to_string(layout.pending_file()).unwrap_or_default();
    assert_eq!(pending.trim(), "{}");
    // The CS:GO file was refused with a reason.
    let refused = DemoHash::of_bytes(b"HL2DEMO\0old");
    assert!(
        std::fs::read_to_string(layout.reason(refused.as_str()))
            .is_ok_and(|r| r.contains("not a CS2 demo"))
    );
    // The status record has each demo's last stage.
    for hash in &hashes {
        let status = read_status(&data, hash).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(status.map(|s| s.stage), Some(Stage::Scored));
    }
    let status = read_status(&data, &refused).unwrap_or_else(|e| panic!("{e}"));
    assert_eq!(status.as_ref().map(|s| s.stage), Some(Stage::Rejected));
    assert!(
        status
            .and_then(|s| s.reason)
            .is_some_and(|r| r.contains("not a CS2 demo"))
    );
    // No raw SteamID and no upload name in the store.
    drop(storage);
    for entry in std::fs::read_dir(&data)
        .unwrap_or_else(|e| panic!("{e}"))
        .flatten()
    {
        if entry.path().is_file() {
            let bytes = std::fs::read(entry.path()).unwrap_or_default();
            for needle in PLAYERS
                .iter()
                .map(|s| s.as_bytes())
                .chain([b"tester-upload".as_slice()])
            {
                assert!(
                    !bytes.windows(needle.len()).any(|w| w == needle),
                    "{}",
                    entry.path().display()
                );
            }
        }
    }
}
