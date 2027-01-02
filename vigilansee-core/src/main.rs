//! Runs the scheduler until Ctrl-C or SIGTERM. See `docs/how-to/run-the-scheduler.md`.

use std::path::Path;
use std::process::ExitCode;
use std::sync::Arc;

use tracing::{error, info};
use vigilansee_core::dry_run::{DryRunAdmit, DryRunParse, DryRunScore, DryRunStore};
use vigilansee_core::engine::{ScoringReference, score_unscored};
use vigilansee_core::local::{Layout, LocalAdmit, LocalParse, LocalScore, LocalStore};
use vigilansee_core::scheduler::{
    Admit, Config, ConfigError, Parse, Resources, Scheduler, Score, Store,
};
use vigilansee_core::settings::{Settings, Stages};
use vigilansee_core::shutdown;
use vigilansee_store::{IdKey, SqliteStore, Storage};

#[tokio::main]
async fn main() -> ExitCode {
    tracing_subscriber::fmt().init();

    let settings = match Settings::from_env() {
        Ok(settings) => settings,
        Err(err) => {
            error!(%err, "cannot read the settings");
            return ExitCode::FAILURE;
        }
    };
    let resources = match Resources::detect() {
        Ok(resources) => resources,
        Err(err) => {
            error!(%err, "cannot read free memory and cores");
            return ExitCode::FAILURE;
        }
    };

    let config = settings.config.clone();
    match &settings.stages {
        Stages::DryRun => {
            info!("stages: dry run, nothing is parsed, stored or scored");
            let admit = DryRunAdmit {
                incoming: config.incoming.clone(),
            };
            run(Scheduler::new(
                config,
                resources,
                admit,
                DryRunParse,
                DryRunStore,
                DryRunScore,
            ))
            .await
        }
        Stages::Local {
            data_dir,
            reference,
        } => match local(config, resources, data_dir, reference) {
            Ok(scheduler) => run(Ok(scheduler)).await,
            Err(err) => {
                error!(%err, "cannot start the local stages");
                ExitCode::FAILURE
            }
        },
    }
}

type LocalScheduler = Scheduler<LocalAdmit, LocalParse, LocalStore, LocalScore>;

/// The local stages. Refuses to start without a player id key, a valid reference or a store.
fn local(
    config: Config,
    resources: Resources,
    data_dir: &Path,
    reference: &Path,
) -> Result<LocalScheduler, Box<dyn std::error::Error>> {
    let key = IdKey::from_env()?;
    std::fs::create_dir_all(&config.incoming)?;
    let reference = Arc::new(ScoringReference::load(reference)?);
    let storage: Arc<dyn Storage> = Arc::new(SqliteStore::open(data_dir)?);
    let caught_up = score_unscored(storage.as_ref(), &reference)?;
    if caught_up > 0 {
        info!(
            demos = caught_up,
            "scored the demos stored but not scored by an earlier run"
        );
    }
    let layout = Layout::new(data_dir);
    info!(
        reference = reference.version(),
        profile_size = reference.profile_size(),
        "stages: local, no sandbox"
    );
    let admit = LocalAdmit::new(config.incoming.clone(), layout.clone(), storage.clone())?;
    Ok(Scheduler::new(
        config,
        resources,
        admit,
        LocalParse::new(layout.clone()),
        LocalStore::new(layout.clone(), storage.clone(), key),
        LocalScore::new(layout, storage, reference),
    )?)
}

async fn run<A: Admit, P: Parse, S: Store, C: Score>(
    scheduler: Result<Scheduler<A, P, S, C>, ConfigError>,
) -> ExitCode {
    let scheduler = match scheduler {
        Ok(scheduler) => scheduler,
        Err(err) => {
            error!(%err, "invalid scheduler settings");
            return ExitCode::FAILURE;
        }
    };

    let signal = match shutdown::signal() {
        Ok(signal) => signal,
        Err(err) => {
            error!(%err, "cannot listen for shutdown signals");
            return ExitCode::FAILURE;
        }
    };
    let result = scheduler
        .run(async {
            let signal = signal.await;
            info!(signal, "shutdown signal received");
        })
        .await;
    match result {
        Ok(()) => {
            info!("stopped");
            ExitCode::SUCCESS
        }
        // Exits non-zero so a supervisor restarts it; restart recovery then picks up the
        // pending demos.
        Err(err) => {
            error!(%err, "stopped on a failure");
            ExitCode::FAILURE
        }
    }
}
