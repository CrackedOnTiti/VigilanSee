//! Runs the scheduler until Ctrl-C or SIGTERM. See `docs/how-to/run-the-scheduler.md`.

use std::process::ExitCode;

use tracing::{error, info};
use vigilansee_core::dry_run::{DryRunAdmit, DryRunParse, DryRunScore, DryRunStore};
use vigilansee_core::scheduler::{Resources, Scheduler};
use vigilansee_core::settings::{Settings, Stages};
use vigilansee_core::shutdown;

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

    let scheduler = match settings.stages {
        Stages::DryRun => {
            info!("stages: dry run, nothing is parsed, stored or scored");
            Scheduler::new(
                settings.config.clone(),
                resources,
                DryRunAdmit {
                    incoming: settings.config.incoming.clone(),
                },
                DryRunParse,
                DryRunStore,
                DryRunScore,
            )
        }
    };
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
