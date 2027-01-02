//! The demo routes, on temporary folders and a small store. No demo file is parsed here.

use axum::body::{Body, to_bytes};
use axum::http::{HeaderValue, Request, StatusCode, header};
use std::path::PathBuf;
use tower::ServiceExt;
use vigilansee_api::web::{ApiConfig, app};
use vigilansee_features::tick::TickVectors;
use vigilansee_store::status::{Stage, write_status};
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

    // The same file again is not queued twice.
    std::fs::remove_file(f.0.join("incoming").join(format!("{hash}.dem")))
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
