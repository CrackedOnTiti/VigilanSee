//! The demo routes, on temporary folders and a small store. No demo file is parsed here.

use axum::body::{Body, to_bytes};
use axum::http::{HeaderValue, Request, StatusCode, header};
use std::path::PathBuf;
use tower::ServiceExt;
use vigilansee_api::web::{ApiConfig, app};
use vigilansee_features::tick::TickVectors;
use vigilansee_store::status::{Stage, read_status, write_status};
use vigilansee_store::{
    DemoHash, IdKey, MapRecord, Outcome, ScoreRecord, SqliteStore, Storage, StoredPlayer, Vectors,
};

const PORTAL: &str = "http://localhost:3000";
const BOUNDARY: &str = "vigilansee-test-boundary";

struct Folders(PathBuf);

impl Folders {
    fn new(name: &str) -> Self {
        let root =
            std::env::temp_dir().join(format!("vigilansee-api-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        std::fs::create_dir_all(root.join("incoming")).unwrap_or_else(|e| panic!("{e}"));
        std::fs::create_dir_all(root.join("data")).unwrap_or_else(|e| panic!("{e}"));
        Self(root)
    }

    fn config(&self) -> ApiConfig {
        ApiConfig {
            incoming: self.0.join("incoming"),
            data_dir: self.0.join("data"),
            portal_origin: HeaderValue::from_static(PORTAL),
        }
    }
}

impl Drop for Folders {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn multipart(files: &[(&str, &[u8])]) -> Request<Body> {
    let mut body = Vec::new();
    for (name, bytes) in files {
        body.extend_from_slice(
            format!(
                "--{BOUNDARY}\r\nContent-Disposition: form-data; name=\"demo\"; filename=\"{name}\"\r\nContent-Type: application/octet-stream\r\n\r\n"
            )
            .as_bytes(),
        );
        body.extend_from_slice(bytes);
        body.extend_from_slice(b"\r\n");
    }
    body.extend_from_slice(format!("--{BOUNDARY}--\r\n").as_bytes());
    Request::post("/demos")
        .header(
            header::CONTENT_TYPE,
            format!("multipart/form-data; boundary={BOUNDARY}"),
        )
        .body(Body::from(body))
        .unwrap_or_else(|e| panic!("{e}"))
}

async fn send(config: ApiConfig, request: Request<Body>) -> (StatusCode, serde_json::Value) {
    let response = app(config)
        .oneshot(request)
        .await
        .unwrap_or_else(|e| panic!("{e}"));
    let status = response.status();
    let bytes = to_bytes(response.into_body(), usize::MAX)
        .await
        .unwrap_or_else(|e| panic!("{e}"));
    (status, serde_json::from_slice(&bytes).unwrap_or_default())
}

fn get(path: &str) -> Request<Body> {
    Request::get(path)
        .body(Body::empty())
        .unwrap_or_else(|e| panic!("{e}"))
}

#[tokio::test]
async fn an_upload_lands_in_incoming_under_its_hash() {
    let f = Folders::new("upload");
    let bytes = b"PBDEMS2\0a small demo";
    let (status, body) = send(f.config(), multipart(&[("private name.dem", bytes)])).await;
    assert_eq!(status, StatusCode::ACCEPTED);
    let hash = DemoHash::of_bytes(bytes);
    assert_eq!(body["hash"], hash.as_str());
    assert_eq!(body["status"], "incoming");
    let files: Vec<_> = std::fs::read_dir(f.0.join("incoming"))
        .unwrap_or_else(|e| panic!("{e}"))
        .flatten()
        .map(|e| e.file_name().to_string_lossy().into_owned())
        .collect();
    assert_eq!(files, vec![format!("{hash}.dem")]);

    // The same file again is not queued twice. Admission has moved the first one to quarantine.
    let quarantine = f.0.join("data/quarantine");
    std::fs::create_dir_all(&quarantine).unwrap_or_else(|e| panic!("{e}"));
    std::fs::rename(
        f.0.join("incoming").join(format!("{hash}.dem")),
        quarantine.join(format!("{hash}.dem")),
    )
    .unwrap_or_else(|e| panic!("{e}"));
    let (status, body) = send(f.config(), multipart(&[("again.dem", bytes)])).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(body["status"], "incoming");
    assert_eq!(
        std::fs::read_dir(f.0.join("incoming"))
            .unwrap_or_else(|e| panic!("{e}"))
            .count(),
        0
    );

    let (status, list) = send(f.config(), get("/demos")).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(list[0]["hash"], hash.as_str());
    assert_eq!(list[0]["status"], "incoming");
}

fn incoming_files(f: &Folders) -> Vec<String> {
    let mut names: Vec<_> = std::fs::read_dir(f.0.join("incoming"))
        .unwrap_or_else(|e| panic!("{e}"))
        .flatten()
        .map(|e| e.file_name().to_string_lossy().into_owned())
        .collect();
    names.sort();
    names
}

fn stage(f: &Folders, hash: &DemoHash) -> Option<Stage> {
    read_status(&f.0.join("data"), hash)
        .unwrap_or_else(|e| panic!("{e}"))
        .map(|s| s.stage)
}

/// A directory at the destination makes the rename fail. No status is written, so once it is
/// removed the same bytes are queued.
#[tokio::test]
async fn a_failed_rename_writes_no_status_and_a_retry_queues_the_file() {
    let f = Folders::new("rename");
    let bytes = b"PBDEMS2\0synthetic rename";
    let hash = DemoHash::of_bytes(bytes);
    let target = f.0.join("incoming").join(format!("{hash}.dem"));
    std::fs::create_dir(&target).unwrap_or_else(|e| panic!("{e}"));
    let (status, _) = send(f.config(), multipart(&[("a.dem", bytes)])).await;
    assert_eq!(status, StatusCode::INTERNAL_SERVER_ERROR);
    assert_eq!(stage(&f, &hash), None);
    assert_eq!(incoming_files(&f), vec![format!("{hash}.dem")]);

    std::fs::remove_dir(&target).unwrap_or_else(|e| panic!("{e}"));
    let (status, body) = send(f.config(), multipart(&[("a.dem", bytes)])).await;
    assert_eq!(status, StatusCode::ACCEPTED);
    assert_eq!(body["status"], "incoming");
    assert_eq!(std::fs::read(&target).unwrap_or_default(), bytes);
    assert_eq!(stage(&f, &hash), Some(Stage::Incoming));
}

/// A status that says incoming with the file nowhere is published again. A file in incoming or
/// in quarantine, or a later stage, is left as it is.
#[tokio::test]
async fn an_incoming_status_without_its_file_is_republished_and_later_stages_are_kept() {
    let f = Folders::new("republish");
    let data = f.0.join("data");
    let bytes = b"PBDEMS2\0synthetic lost";
    let hash = DemoHash::of_bytes(bytes);
    write_status(&data, &hash, Stage::Incoming, None).unwrap_or_else(|e| panic!("{e}"));
    let (status, _) = send(f.config(), multipart(&[("a.dem", bytes)])).await;
    assert_eq!(status, StatusCode::ACCEPTED);
    assert_eq!(incoming_files(&f), vec![format!("{hash}.dem")]);
    assert_eq!(stage(&f, &hash), Some(Stage::Incoming));
    // Now it is in incoming: not queued again.
    let (status, _) = send(f.config(), multipart(&[("a.dem", bytes)])).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(incoming_files(&f), vec![format!("{hash}.dem")]);

    // Admission moved it to quarantine but has not written its stage yet: not queued again.
    let quarantine = data.join("quarantine");
    std::fs::create_dir_all(&quarantine).unwrap_or_else(|e| panic!("{e}"));
    std::fs::rename(
        f.0.join("incoming").join(format!("{hash}.dem")),
        quarantine.join(format!("{hash}.dem")),
    )
    .unwrap_or_else(|e| panic!("{e}"));
    let (status, body) = send(f.config(), multipart(&[("a.dem", bytes)])).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(body["status"], "incoming");
    assert!(incoming_files(&f).is_empty());

    // A stage the scheduler wrote is never replaced, even with no file in sight.
    let other = b"PBDEMS2\0synthetic stored";
    let other_hash = DemoHash::of_bytes(other);
    write_status(&data, &other_hash, Stage::Stored, None).unwrap_or_else(|e| panic!("{e}"));
    let (status, body) = send(f.config(), multipart(&[("b.dem", other)])).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(body["status"], "stored");
    assert!(incoming_files(&f).is_empty());
    assert_eq!(stage(&f, &other_hash), Some(Stage::Stored));
}

/// Synthetic bytes under a held-out name: refused before anything is written.
#[tokio::test]
async fn a_held_out_file_name_is_refused_before_anything_is_written() {
    let f = Folders::new("held-out");
    let bytes = b"PBDEMS2\0synthetic bytes, not a held-out map";
    let (status, body) = send(f.config(), multipart(&[("synthetic-heldout.dem", bytes)])).await;
    assert_eq!(status, StatusCode::UNPROCESSABLE_ENTITY);
    assert!(
        body["error"]
            .as_str()
            .is_some_and(|e| e.contains("held-out"))
    );
    assert!(incoming_files(&f).is_empty());
    assert_eq!(stage(&f, &DemoHash::of_bytes(bytes)), None);
    assert!(!f.0.join("data/status").exists());
}

#[tokio::test]
async fn other_files_and_several_files_are_refused() {
    let f = Folders::new("refused");
    let (status, _) = send(f.config(), multipart(&[("notes.txt", b"x")])).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    let (status, _) = send(f.config(), multipart(&[("a.dem", b"x"), ("b.dem", b"y")])).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    let (status, _) = send(f.config(), multipart(&[])).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    // Nothing is left behind, not even a temporary file.
    assert_eq!(
        std::fs::read_dir(f.0.join("incoming"))
            .unwrap_or_else(|e| panic!("{e}"))
            .count(),
        0
    );
}

fn vectors() -> Vectors {
    Vectors {
        habits_buy: vec![Some(1.0)],
        tick: TickVectors {
            inspect: vec![1],
            jump: vec![1],
            movement: vec![1],
        },
    }
}

#[tokio::test]
async fn a_demo_shows_each_player_with_a_score_or_no_score_yet() {
    let f = Folders::new("detail");
    let data = f.0.join("data");
    let key = IdKey::new(vec![1u8; 32]).unwrap_or_else(|e| panic!("{e}"));
    let demo = DemoHash::of_bytes(b"demo");
    let (a, b) = (
        key.player("76500000000000001"),
        key.player("76500000000000002"),
    );
    {
        let store = SqliteStore::open(&data).unwrap_or_else(|e| panic!("{e}"));
        let player = |id: &vigilansee_store::PlayerId, name: &str| StoredPlayer {
            player: id.clone(),
            name: Some(name.into()),
            vectors: vectors(),
        };
        let map = MapRecord {
            demo: demo.clone(),
            map: Some("de_dust2".into()),
        };
        store
            .put_map(&map, &[player(&a, "alpha"), player(&b, "bravo")])
            .unwrap_or_else(|e| panic!("{e}"));
        let scores = [
            ScoreRecord {
                demo: demo.clone(),
                player: a.clone(),
                reference: "test".into(),
                outcome: Outcome::Scored {
                    profile: vec![],
                    distance: -1.2,
                    typicality: 0.25,
                    score: 0.75,
                    flagged: false,
                },
            },
            ScoreRecord {
                demo: demo.clone(),
                player: b.clone(),
                reference: "test".into(),
                outcome: Outcome::NoHistory { earlier_maps: 1 },
            },
        ];
        store
            .put_scores(&demo, &scores)
            .unwrap_or_else(|e| panic!("{e}"));
    }
    write_status(&data, &demo, Stage::Scored, None).unwrap_or_else(|e| panic!("{e}"));

    let (status, body) = send(f.config(), get(&format!("/demos/{demo}"))).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(body["status"], "scored");
    assert_eq!(body["map"], "de_dust2");
    let players = body["players"].as_array().cloned().unwrap_or_default();
    assert_eq!(players.len(), 2);
    assert_eq!(players[0]["name"], "alpha");
    assert_eq!(players[0]["player"], a.as_str());
    assert_eq!(players[0]["score"], 0.75);
    assert_eq!(players[0]["shown"], "0.750");
    assert_eq!(players[1]["name"], "bravo");
    assert!(players[1]["score"].is_null());
    assert_eq!(players[1]["shown"], "no score yet");
    assert_eq!(players[1]["earlier_maps"], 1);
    let text = body.to_string();
    assert!(!text.contains("76500000000000001"));

    let (status, list) = send(f.config(), get("/demos")).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(list[0]["map"], "de_dust2");

    let (status, _) = send(f.config(), get("/demos/not-a-hash")).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    let other = DemoHash::of_bytes(b"other");
    let (status, _) = send(f.config(), get(&format!("/demos/{other}"))).await;
    assert_eq!(status, StatusCode::NOT_FOUND);
}

#[tokio::test]
async fn a_rejected_demo_shows_its_reason() {
    let f = Folders::new("rejected");
    let demo = DemoHash::of_bytes(b"old");
    write_status(
        &f.0.join("data"),
        &demo,
        Stage::Rejected,
        Some("not a CS2 demo (no PBDEMS2 header)"),
    )
    .unwrap_or_else(|e| panic!("{e}"));
    let (_, body) = send(f.config(), get(&format!("/demos/{demo}"))).await;
    assert_eq!(body["status"], "rejected");
    assert_eq!(body["reason"], "not a CS2 demo (no PBDEMS2 header)");
    assert_eq!(body["players"].as_array().map(Vec::len), Some(0));
}

/// With one allowed origin the API always names that origin; a browser on any other origin
/// then refuses to hand the answer to its page.
#[tokio::test]
async fn cors_names_the_portal_origin_only() {
    let f = Folders::new("cors");
    for origin in [PORTAL, "http://elsewhere.example"] {
        let request = Request::get("/demos")
            .header(header::ORIGIN, origin)
            .body(Body::empty())
            .unwrap_or_else(|e| panic!("{e}"));
        let response = app(f.config())
            .oneshot(request)
            .await
            .unwrap_or_else(|e| panic!("{e}"));
        let allowed = response
            .headers()
            .get(header::ACCESS_CONTROL_ALLOW_ORIGIN)
            .cloned();
        assert_eq!(allowed, Some(HeaderValue::from_static(PORTAL)), "{origin}");
    }
}
