//! The HTTP API.
//!
//! Demo routes, for testing the pipeline from the portal:
//! - `POST /demos`: one `.dem` file, multipart, at most 1 GiB. A file name of the held-out set is
//!   refused (422) before anything is written. The file is streamed to a hidden file in the
//!   scheduler's incoming folder, hashed on the way (SHA-256), renamed to `<hash>.dem` so the
//!   scheduler picks it up, then recorded as `incoming`. Answers the hash: 202 when queued, 200
//!   with the current stage when that demo was already received.
//! - `GET /demos`: every demo of the status record, with its stage.
//! - `GET /demos/{hash}`: one demo, with each player's name, hashed id and score.
//!
//! The API reads the status record and the SQLite store only. It never opens a demo file: the
//! scheduler, a separate process, does all of that.

use std::path::PathBuf;
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering};

use axum::extract::{DefaultBodyLimit, Multipart, State};
use axum::http::{HeaderValue, Method, StatusCode, header};
use axum::response::{IntoResponse, Response};
use axum::{
    Json, Router,
    routing::{get, post},
};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use tokio::io::AsyncWriteExt;
use tokio::sync::Mutex;
use tower_http::cors::CorsLayer;
use tracing::{info, warn};
use vigilansee_store::held_out::is_held_out;
use vigilansee_store::status::{Stage, Status, create_status, list_statuses, read_status};
use vigilansee_store::{DemoHash, Outcome, SqliteStore, Storage};

/// Largest demo accepted, in bytes (1 GiB), as the scheduler's admission.
pub const MAX_DEMO_BYTES: u64 = 1 << 30;
/// Room for the multipart framing around the file.
const MULTIPART_OVERHEAD: usize = 1 << 20;

pub const INCOMING: &str = "VIGILANSEE_INCOMING";
pub const DATA_DIR: &str = "VIGILANSEE_DATA_DIR";
pub const PORTAL_ORIGIN: &str = "VIGILANSEE_PORTAL_ORIGIN";

/// Where the API puts uploads and reads results, and who may call it from a browser.
#[derive(Debug, Clone)]
pub struct ApiConfig {
    /// The scheduler's incoming folder. Must be on the same file system as the upload's temporary
    /// file, which is written there too.
    pub incoming: PathBuf,
    /// The scheduler's data folder: status record and store.
    pub data_dir: PathBuf,
    /// The only origin CORS allows, the portal's (`http://localhost:3000`).
    pub portal_origin: HeaderValue,
}

impl ApiConfig {
    /// Reads `VIGILANSEE_INCOMING`, `VIGILANSEE_DATA_DIR` and `VIGILANSEE_PORTAL_ORIGIN`. All three
    /// are required.
    pub fn from_env() -> Result<Self, String> {
        let get = |name: &str| match std::env::var(name) {
            Ok(v) if !v.trim().is_empty() => Ok(v),
            _ => Err(format!("{name} is not set")),
        };
        let origin = get(PORTAL_ORIGIN)?;
        Ok(Self {
            incoming: PathBuf::from(get(INCOMING)?),
            data_dir: PathBuf::from(get(DATA_DIR)?),
            portal_origin: HeaderValue::from_str(&origin)
                .map_err(|_| format!("{PORTAL_ORIGIN} is not a valid origin"))?,
        })
    }
}

struct AppState {
    config: ApiConfig,
    /// Opened on first use: the scheduler creates the file.
    store: Mutex<Option<Arc<SqliteStore>>>,
    uploads: AtomicU64,
}

impl AppState {
    async fn store(&self) -> Option<Arc<SqliteStore>> {
        let mut store = self.store.lock().await;
        if store.is_none() {
            let dir = self.config.data_dir.clone();
            *store = tokio::task::spawn_blocking(move || SqliteStore::open_read_only(&dir).ok())
                .await
                .ok()
                .flatten()
                .map(Arc::new);
        }
        store.clone()
    }
}

pub async fn serve(config: ApiConfig) {
    tracing_subscriber::fmt::init();
    if let Err(err) = std::fs::create_dir_all(&config.incoming) {
        eprintln!("cannot create {}: {err}", config.incoming.display());
        std::process::exit(1);
    }
    let listener = tokio::net::TcpListener::bind("0.0.0.0:8080").await.unwrap();
    println!("VigilanSee API listening on 0.0.0.0:8080");
    axum::serve(listener, app(config)).await.unwrap();
}

/// The routes, with CORS for the portal's origin only.
pub fn app(config: ApiConfig) -> Router {
    let cors = CorsLayer::new()
        .allow_origin(config.portal_origin.clone())
        .allow_methods([Method::GET, Method::POST])
        .allow_headers([header::CONTENT_TYPE]);
    let state = Arc::new(AppState {
        config,
        store: Mutex::new(None),
        uploads: AtomicU64::new(0),
    });
    Router::new()
        .route("/", get(root))
        .route("/users", post(create_user))
        .route(
            "/demos",
            post(upload).get(list).layer(DefaultBodyLimit::max(
                MAX_DEMO_BYTES as usize + MULTIPART_OVERHEAD,
            )),
        )
        .route("/demos/{hash}", get(demo))
        .layer(cors)
        .with_state(state)
}

async fn root() -> &'static str {
    "Hello, VigilanSee!"
}

async fn create_user(Json(payload): Json<CreateUser>) -> (StatusCode, Json<User>) {
    let user = User {
        id: 1337,
        username: payload.username,
    };
    (StatusCode::CREATED, Json(user))
}

#[derive(Deserialize)]
struct CreateUser {
    username: String,
}

#[derive(Serialize)]
struct User {
    id: u64,
    username: String,
}

/// An error answer: a status code and `{"error": "..."}`.
struct ApiError(StatusCode, String);

impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        (self.0, Json(serde_json::json!({ "error": self.1 }))).into_response()
    }
}

fn internal(err: impl std::fmt::Display) -> ApiError {
    warn!(%err, "internal error");
    ApiError(StatusCode::INTERNAL_SERVER_ERROR, "internal error".into())
}

#[derive(Serialize)]
struct Uploaded {
    hash: String,
    status: Stage,
}

/// Removes the temporary upload unless it was moved into place.
struct TempUpload(Option<PathBuf>);

impl Drop for TempUpload {
    fn drop(&mut self) {
        if let Some(path) = self.0.take() {
            let _ = std::fs::remove_file(path);
        }
    }
}

/// True when a demo whose status says incoming is neither in `incoming/` nor in quarantine: its
/// upload never reached the scheduler. Incoming is checked first, since admission moves the file
/// from there to quarantine; the status is read again last, in case the scheduler moved on.
/// Quarantine is `<data>/quarantine/<hash>.dem`, as `vigilansee_core::local::Layout` has it.
fn lost(
    data_dir: &std::path::Path,
    target: &std::path::Path,
    hash: &DemoHash,
) -> std::io::Result<bool> {
    if target.exists() {
        return Ok(false);
    }
    if data_dir
        .join("quarantine")
        .join(format!("{hash}.dem"))
        .exists()
    {
        return Ok(false);
    }
    Ok(read_status(data_dir, hash)?.is_some_and(|s| s.stage == Stage::Incoming))
}

async fn upload(
    State(state): State<Arc<AppState>>,
    mut multipart: Multipart,
) -> Result<(StatusCode, Json<Uploaded>), ApiError> {
    let bad = |m: &str| ApiError(StatusCode::BAD_REQUEST, m.to_string());
    let mut field = multipart
        .next_field()
        .await
        .map_err(|e| bad(&e.to_string()))?
        .ok_or_else(|| bad("no file in the request"))?;
    let is_dem = field
        .file_name()
        .is_some_and(|n| n.to_lowercase().ends_with(".dem"));
    if !is_dem {
        return Err(bad("send one .dem file"));
    }
    // The held-out maps must never enter the pipeline. Checked on the original name, before
    // anything is written: once renamed, the file only has its hash.
    if field.file_name().is_some_and(is_held_out) {
        return Err(ApiError(
            StatusCode::UNPROCESSABLE_ENTITY,
            "the file name is one of the held-out set, which never enters the pipeline".into(),
        ));
    }
    let n = state.uploads.fetch_add(1, Ordering::Relaxed);
    let incoming = &state.config.incoming;
    // A hidden name: the scheduler skips it until it is renamed.
    let tmp = incoming.join(format!(".upload-{}-{n}.tmp", std::process::id()));
    let guard = TempUpload(Some(tmp.clone()));
    let mut file = tokio::fs::File::create(&tmp).await.map_err(internal)?;
    let mut hasher = Sha256::new();
    let mut size: u64 = 0;
    while let Some(chunk) = field.chunk().await.map_err(|e| bad(&e.to_string()))? {
        size += chunk.len() as u64;
        if size > MAX_DEMO_BYTES {
            return Err(ApiError(
                StatusCode::PAYLOAD_TOO_LARGE,
                format!("larger than {MAX_DEMO_BYTES} bytes"),
            ));
        }
        hasher.update(&chunk);
        file.write_all(&chunk).await.map_err(internal)?;
    }
    file.flush().await.map_err(internal)?;
    drop(file);
    drop(field);
    if multipart
        .next_field()
        .await
        .map_err(|e| bad(&e.to_string()))?
        .is_some()
    {
        return Err(bad("send one file only"));
    }
    let hash = DemoHash::of_digest(&hasher.finalize().into());
    let data_dir = state.config.data_dir.clone();
    let target = incoming.join(format!("{hash}.dem"));
    let (answer, queued) =
        tokio::task::spawn_blocking(move || -> std::io::Result<(Uploaded, bool)> {
            let mut guard = guard;
            if let Some(status) = read_status(&data_dir, &hash)? {
                // Already received: keep its status, do not queue it again. Unless it still says
                // incoming but the file never got there (an earlier upload failed after its status
                // was written): then publish it again, keeping that status.
                if status.stage != Stage::Incoming || !lost(&data_dir, &target, &hash)? {
                    let known = Uploaded {
                        hash: hash.to_string(),
                        status: status.stage,
                    };
                    return Ok((known, false));
                }
                std::fs::rename(&tmp, &target)?;
                guard.0 = None;
            } else {
                // The rename first: the status says incoming only once the file is there. The
                // scheduler may already have admitted it: a stage it wrote is kept.
                std::fs::rename(&tmp, &target)?;
                guard.0 = None;
                create_status(&data_dir, &hash, Stage::Incoming, None)?;
            }
            let queued = Uploaded {
                hash: hash.to_string(),
                status: Stage::Incoming,
            };
            Ok((queued, true))
        })
        .await
        .map_err(internal)?
        .map_err(internal)?;
    info!(demo = %answer.hash, size, queued, "demo received");
    let code = if queued {
        StatusCode::ACCEPTED
    } else {
        StatusCode::OK
    };
    Ok((code, Json(answer)))
}

#[derive(Serialize)]
struct DemoRow {
    hash: String,
    status: Stage,
    reason: Option<String>,
    /// Seconds since 1970-01-01 UTC.
    updated: u64,
    map: Option<String>,
}

fn row(hash: &DemoHash, status: &Status, map: Option<String>) -> DemoRow {
    DemoRow {
        hash: hash.to_string(),
        status: status.stage,
        reason: status.reason.clone(),
        updated: status.updated,
        map,
    }
}

async fn list(State(state): State<Arc<AppState>>) -> Result<Json<Vec<DemoRow>>, ApiError> {
    let store = state.store().await;
    let data_dir = state.config.data_dir.clone();
    let rows = tokio::task::spawn_blocking(move || -> Result<Vec<DemoRow>, String> {
        let statuses = list_statuses(&data_dir).map_err(|e| e.to_string())?;
        let maps: Vec<_> = match &store {
            Some(store) => store.demos().map_err(|e| e.to_string())?,
            None => vec![],
        };
        Ok(statuses
            .iter()
            .map(|(hash, status)| {
                let map = maps
                    .iter()
                    .find(|m| &m.demo == hash)
                    .and_then(|m| m.map.clone());
                row(hash, status, map)
            })
            .collect())
    })
    .await
    .map_err(internal)?
    .map_err(internal)?;
    Ok(Json(rows))
}

/// What the portal shows when a player has no score.
pub const NO_SCORE: &str = "no score yet";

#[derive(Serialize)]
struct PlayerRow {
    name: Option<String>,
    /// The keyed hash of the player's SteamID.
    player: String,
    /// `1 - typicality`, or none.
    score: Option<f64>,
    /// The score with 3 decimals, or "no score yet".
    shown: String,
    typicality: Option<f64>,
    flagged: Option<bool>,
    /// For a player without a score: how many of their maps were stored before this one.
    earlier_maps: Option<usize>,
}

#[derive(Serialize)]
struct DemoDetail {
    #[serde(flatten)]
    demo: DemoRow,
    players: Vec<PlayerRow>,
}

fn players(
    store: &dyn Storage,
    hash: &DemoHash,
) -> Result<(Option<String>, Vec<PlayerRow>), String> {
    let Some((map, stored)) = store.map(hash).map_err(|e| e.to_string())? else {
        return Ok((None, vec![]));
    };
    let scores = store.scores(hash).map_err(|e| e.to_string())?;
    let mut rows: Vec<PlayerRow> = stored
        .into_iter()
        .map(|p| {
            let outcome = scores
                .iter()
                .find(|s| s.player == p.player)
                .map(|s| &s.outcome);
            let (score, typicality, flagged, earlier) = match outcome {
                Some(Outcome::Scored {
                    score,
                    typicality,
                    flagged,
                    ..
                }) => (Some(*score), Some(*typicality), Some(*flagged), None),
                Some(Outcome::NoHistory { earlier_maps }) => {
                    (None, None, None, Some(*earlier_maps))
                }
                None => (None, None, None, None),
            };
            PlayerRow {
                name: p.name,
                player: p.player.to_string(),
                shown: score.map_or_else(|| NO_SCORE.to_string(), |s| format!("{s:.3}")),
                score,
                typicality,
                flagged,
                earlier_maps: earlier,
            }
        })
        .collect();
    rows.sort_by(|a, b| a.name.cmp(&b.name).then_with(|| a.player.cmp(&b.player)));
    Ok((map.map, rows))
}

async fn demo(
    State(state): State<Arc<AppState>>,
    axum::extract::Path(hash): axum::extract::Path<String>,
) -> Result<Json<DemoDetail>, ApiError> {
    let hash = DemoHash::parse(&hash)
        .map_err(|_| ApiError(StatusCode::BAD_REQUEST, "not a demo hash".into()))?;
    let store = state.store().await;
    let data_dir = state.config.data_dir.clone();
    let found = tokio::task::spawn_blocking(move || -> Result<Option<DemoDetail>, String> {
        let status = read_status(&data_dir, &hash).map_err(|e| e.to_string())?;
        let (map, players) = match &store {
            Some(store) => players(store.as_ref(), &hash)?,
            None => (None, vec![]),
        };
        let Some(status) = status else {
            return Ok(None);
        };
        Ok(Some(DemoDetail {
            demo: row(&hash, &status, map),
            players,
        }))
    })
    .await
    .map_err(internal)?
    .map_err(internal)?;
    found
        .map(Json)
        .ok_or_else(|| ApiError(StatusCode::NOT_FOUND, "no such demo".into()))
}
