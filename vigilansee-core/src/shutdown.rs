//! The signals that stop the scheduler: Ctrl-C (SIGINT) and SIGTERM, which a container
//! runtime sends to stop a container.

use std::io;

/// Starts listening for a shutdown signal and returns a future that completes with the
/// signal's name when one arrives. The handlers are installed before this returns, so a
/// signal sent after the call is never missed. Pass the future to `Scheduler::run`.
#[cfg(unix)]
pub fn signal() -> io::Result<impl Future<Output = &'static str>> {
    use tokio::signal::unix::{SignalKind, signal};

    let mut interrupt = signal(SignalKind::interrupt())?;
    let mut terminate = signal(SignalKind::terminate())?;
    Ok(async move {
        tokio::select! {
            _ = interrupt.recv() => "SIGINT",
            _ = terminate.recv() => "SIGTERM",
        }
    })
}

/// Outside Unix only Ctrl-C is handled. It starts listening at the first poll.
#[cfg(not(unix))]
pub fn signal() -> io::Result<impl Future<Output = &'static str>> {
    Ok(async {
        match tokio::signal::ctrl_c().await {
            Ok(()) => "Ctrl-C",
            Err(_) => "Ctrl-C listener failed",
        }
    })
}
