//! Takes each demo dropped in `incoming/` through four stages: admit, parse, store, score.
//!
//! At startup, the scheduler first queues the demos an earlier run admitted but did not
//! finish. Then it scans `incoming/` on a timer. It skips hidden files until the producer
//! renames them. Admission gives each demo a hash. A hash is processed once per session.
//! Admitted demos wait for one of N parse workers. A parse that takes longer than the parse
//! timeout ends the demo as timed out, and the worker takes the next one. A parsed demo is
//! stored, then sent to
//! scoring through a channel, so scoring can run while other demos are being parsed.
//! One failure does not stop the others. Admission logs omit file names and error text.
//!
//! Each demo's job is logged twice, by hash only: `job started`, then `job finished` with its
//! result and duration. The timestamps of the two lines give its start and end.

use std::collections::HashSet;
use std::ffi::{OsStr, OsString};
use std::fmt;
use std::future::Future;
use std::io;
use std::path::{Path, PathBuf};
use std::pin::Pin;
use std::sync::Arc;
use std::task::Poll;
use std::time::{Duration, Instant};

use tokio::sync::{Mutex, mpsc, watch};
use tokio::task::{JoinSet, spawn_blocking};
use tokio::time::{MissedTickBehavior, interval, timeout};
use tracing::{debug, error, info, warn};

/// Identifies a demo by the hash of its content.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct DemoId(pub String);

impl fmt::Display for DemoId {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

/// A demo that passed admission.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Admitted {
    pub id: DemoId,
    /// Where the admitted copy is. This is what gets parsed.
    pub path: PathBuf,
}

/// The output of parsing one demo.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Parsed {
    pub id: DemoId,
    pub output: Vec<u8>,
}

/// Why a stage refused or failed on a demo. Admission errors may contain private names.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Failure(pub String);

impl fmt::Display for Failure {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

/// How a demo's job ended. Scoring is not part of the job.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Outcome {
    /// Parsed and stored.
    Stored,
    /// The parser refused the demo, for this reason.
    Rejected(Failure),
    /// The parse did not answer within the parse timeout, which is given here.
    TimedOut(Duration),
}

impl Outcome {
    /// Why the demo was refused, to keep next to it in `rejected/`. `None` when stored.
    pub fn reason(&self) -> Option<String> {
        match self {
            Outcome::Stored => None,
            Outcome::Rejected(reason) => Some(reason.to_string()),
            Outcome::TimedOut(limit) => Some(format!("parse timed out after {limit:?}")),
        }
    }
}

/// Turns a file in `incoming/` into an admitted demo, or rejects it, and is told how each
/// admitted demo ended. Blocking: the scheduler calls it with `spawn_blocking`.
///
/// Admit consumes the file: when it returns, the file is no longer in `incoming/`. An
/// admitted file is moved to quarantine. A rejected file is moved to `rejected/` with the
/// reason. The scheduler never deletes or moves files itself.
pub trait Admit: Send + Sync + 'static {
    /// `name` is the file name inside `incoming/`.
    fn admit(&self, name: &OsStr) -> Result<Admitted, Failure>;

    /// Admitted demos whose job has not ended: in quarantine and not yet passed to `finish`.
    /// The scheduler calls it once at startup, before the first scan, and queues each one.
    ///
    /// Contract for the intake:
    /// - Return every demo admitted by an earlier run and not yet passed to `finish`,
    ///   including one admitted just before the service was killed. Quarantine alone does not
    ///   say which demos are done: the intake keeps that record.
    /// - Also complete admissions interrupted before quarantine, and return those demos.
    ///   `vigilansee-intake`'s `recover_pending()` does this part.
    /// - A demo may also be in `incoming/` again: the scheduler keeps one per hash.
    fn pending(&self) -> Result<Vec<Admitted>, Failure>;

    /// Ends the job of an admitted demo. Called once per demo, with its outcome.
    ///
    /// Contract for the intake: on `Stored`, the demo is done; on any other outcome, move it
    /// from quarantine to `rejected/` with the reason. A demo whose store or parse failed on
    /// our side is not passed here: it stays in quarantine, waiting for a later run.
    fn finish(&self, demo: &Admitted, outcome: &Outcome) -> Result<(), Failure>;
}

/// Parses one admitted demo. Blocking: the scheduler runs it with `spawn_blocking`.
///
/// The scheduler waits at most `Config::parse_timeout` for an answer. When it gives up, the
/// call keeps running on its thread: the scheduler cannot kill it. Ending the work is the
/// sandbox's job, with its own time limit, which is why the parse timeout must be above it.
pub trait Parse: Send + Sync + 'static {
    fn parse(&self, demo: &Admitted) -> Result<Vec<u8>, Failure>;
}

/// Writes the parsed output of one demo.
///
/// A demo can reach `store` twice: if the service is killed after `store` and before
/// `Admit::finish`, the demo is still pending at the next start and is parsed again. Storing
/// a `DemoId` that is already stored must not duplicate it.
pub trait Store: Send + Sync + 'static {
    fn store(&self, parsed: Parsed) -> impl Future<Output = Result<(), Failure>> + Send;
}

/// Scores the players of one stored demo.
pub trait Score: Send + Sync + 'static {
    fn score(&self, id: &DemoId) -> impl Future<Output = Result<(), Failure>> + Send;
}

/// Scheduler settings.
#[derive(Debug, Clone)]
pub struct Config {
    /// Directory where demos are dropped.
    pub incoming: PathBuf,
    /// Time between two listings of `incoming/`.
    pub scan_interval: Duration,
    /// Memory one parse job needs, in bytes. Must not be zero.
    pub memory_per_job: u64,
    /// CPU cores one parse job needs. Must not be zero.
    pub cpus_per_job: usize,
    /// How long the scheduler waits for one parse before ending the demo as timed out.
    ///
    /// The scheduler stops waiting but cannot kill the work: the parse keeps its thread, and
    /// its container, until the sandbox's own time limit ends it. Set this above
    /// `sandbox_timeout`, so the sandbox has already stopped the container when the scheduler
    /// gives up and the pool never runs more than N parses.
    pub parse_timeout: Duration,
    /// The sandbox's time limit for one parse, as configured in the sandbox. Only used to
    /// check `parse_timeout`.
    pub sandbox_timeout: Duration,
}

impl Config {
    /// Refuses settings the scheduler cannot run with.
    pub fn check(&self) -> Result<(), ConfigError> {
        if self.memory_per_job == 0 {
            return Err(ConfigError::ZeroMemoryPerJob);
        }
        if self.cpus_per_job == 0 {
            return Err(ConfigError::ZeroCpusPerJob);
        }
        if self.parse_timeout <= self.sandbox_timeout {
            return Err(ConfigError::ParseTimeoutNotAboveSandbox {
                parse_timeout: self.parse_timeout,
                sandbox_timeout: self.sandbox_timeout,
            });
        }
        Ok(())
    }
}

/// What the machine has, read once at startup.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Resources {
    /// Available memory, in bytes.
    pub free_memory: u64,
    pub cores: usize,
}

impl Resources {
    /// Reads `MemAvailable` from `/proc/meminfo` and the number of cores the process may use.
    pub fn detect() -> io::Result<Self> {
        let meminfo = std::fs::read_to_string("/proc/meminfo")?;
        let free_memory = meminfo
            .lines()
            .find_map(|line| line.strip_prefix("MemAvailable:"))
            .and_then(|rest| rest.trim().strip_suffix("kB"))
            .and_then(|kb| kb.trim().parse::<u64>().ok())
            .map(|kb| kb * 1024)
            .ok_or_else(|| io::Error::other("MemAvailable not found in /proc/meminfo"))?;
        let cores = std::thread::available_parallelism()?.get();
        Ok(Resources { free_memory, cores })
    }
}

/// A configuration the scheduler cannot run with.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ConfigError {
    ZeroMemoryPerJob,
    ZeroCpusPerJob,
    ParseTimeoutNotAboveSandbox {
        parse_timeout: Duration,
        sandbox_timeout: Duration,
    },
}

impl fmt::Display for ConfigError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ConfigError::ZeroMemoryPerJob => f.write_str("memory_per_job must not be zero"),
            ConfigError::ZeroCpusPerJob => f.write_str("cpus_per_job must not be zero"),
            ConfigError::ParseTimeoutNotAboveSandbox {
                parse_timeout,
                sandbox_timeout,
            } => write!(
                f,
                "parse_timeout ({parse_timeout:?}) must be above the sandbox time limit \
                 ({sandbox_timeout:?}): the scheduler cannot stop a parse, so it must give up \
                 only after the sandbox has stopped it"
            ),
        }
    }
}

impl std::error::Error for ConfigError {}

/// Why `Scheduler::run` stopped on its own, without a shutdown signal.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum RunError {
    /// Every parse worker has stopped, so no admitted demo could be parsed any more.
    NoParseWorkerLeft,
    /// The scoring task ended with a panic or was cancelled, while running or during
    /// shutdown. A stored demo whose scoring was lost is not scored again by this run.
    ScoringStopped,
}

impl fmt::Display for RunError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            RunError::NoParseWorkerLeft => f.write_str(
                "no parse worker is left: scanning stopped, admitted demos stay in quarantine \
                 for the next start",
            ),
            RunError::ScoringStopped => f.write_str(
                "the scoring task stopped: scanning stopped, stored demos may not have been \
                 scored",
            ),
        }
    }
}

impl std::error::Error for RunError {}

/// `N = max(1, min(free_memory / memory_per_job, cores / cpus_per_job))`.
pub fn pool_size(config: &Config, resources: &Resources) -> Result<usize, ConfigError> {
    let by_memory = resources
        .free_memory
        .checked_div(config.memory_per_job)
        .ok_or(ConfigError::ZeroMemoryPerJob)?;
    let by_cpu = resources
        .cores
        .checked_div(config.cpus_per_job)
        .ok_or(ConfigError::ZeroCpusPerJob)?;
    let by_memory = usize::try_from(by_memory).unwrap_or(usize::MAX);
    Ok(by_memory.min(by_cpu).max(1))
}

/// Owns the queue of demos and the parse worker pool.
pub struct Scheduler<A, P, S, C> {
    config: Config,
    pool_size: usize,
    admit: Arc<A>,
    parse: Arc<P>,
    store: Arc<S>,
    score: Arc<C>,
}

impl<A: Admit, P: Parse, S: Store, C: Score> Scheduler<A, P, S, C> {
    /// Computes the pool size once and logs it.
    pub fn new(
        config: Config,
        resources: Resources,
        admit: A,
        parse: P,
        store: S,
        score: C,
    ) -> Result<Self, ConfigError> {
        config.check()?;
        let pool_size = pool_size(&config, &resources)?;
        info!(
            pool_size,
            free_memory = resources.free_memory,
            cores = resources.cores,
            memory_per_job = config.memory_per_job,
            cpus_per_job = config.cpus_per_job,
            parse_timeout_ms = config.parse_timeout.as_millis(),
            "parse pool size"
        );
        Ok(Scheduler {
            config,
            pool_size,
            admit: Arc::new(admit),
            parse: Arc::new(parse),
            store: Arc::new(store),
            score: Arc::new(score),
        })
    }

    pub fn pool_size(&self) -> usize {
        self.pool_size
    }

    /// Scans `incoming/` until `shutdown` completes. Then stops scanning and starts no new
    /// parse. Jobs already running finish or time out, stored demos are scored, and it
    /// returns. Demos still queued stay in quarantine: `Admit::pending` returns them at the
    /// next start.
    ///
    /// Shutdown is also watched during a scan. Once it is seen, the workers are told to stop
    /// at once, the admission in flight finishes and its demo stays in quarantine, and the
    /// files after it stay in `incoming/`.
    ///
    /// A parse that panics only ends its own demo: it runs on a blocking task, and the worker
    /// goes on. A worker dies if something else in its loop panics (a store, for instance) or
    /// if scoring is gone. Each death is logged. When the last worker is gone, `run` stops
    /// scanning, since a demo admitted then would never be parsed, and returns
    /// `RunError::NoParseWorkerLeft`. Demos already admitted stay in quarantine. Dead workers
    /// are not respawned: whatever killed them would likely kill the next ones, and a restart
    /// of the process (by a supervisor or a container restart policy) runs restart recovery,
    /// which picks up every pending demo.
    ///
    /// Scoring runs on its own task. A `Score` error only ends the scoring of that demo. If the
    /// task itself ends (a `Score` call panics), `run` sees it at once, stops scanning and
    /// shuts down as above, then returns `RunError::ScoringStopped`. From then on no new
    /// admission and no new parse starts: an admission already in flight may finish, its demo
    /// stays in quarantine and the files after it stay in `incoming/`. It returns the same error
    /// if the scoring task ends with a panic during shutdown. When both happen,
    /// `NoParseWorkerLeft` is returned and the scoring failure is logged.
    pub async fn run(self, shutdown: impl Future<Output = ()>) -> Result<(), RunError> {
        let (stop_tx, stop_rx) = watch::channel(false);
        let (parse_tx, parse_rx) = mpsc::unbounded_channel::<Admitted>();
        let parse_rx = Arc::new(Mutex::new(parse_rx));
        let (score_tx, score_rx) = mpsc::unbounded_channel::<DemoId>();

        let mut workers = JoinSet::new();
        for _ in 0..self.pool_size {
            workers.spawn(parse_worker(
                parse_rx.clone(),
                stop_rx.clone(),
                score_tx.clone(),
                self.admit.clone(),
                self.parse.clone(),
                self.store.clone(),
                self.config.parse_timeout,
            ));
        }
        // Lets the scan see that scoring is gone without keeping the scoring queue open.
        let scoring = score_tx.downgrade();
        drop(score_tx);
        let mut scorer = tokio::spawn(score_loop(score_rx, self.score.clone()));
        // Set once the scoring task has been joined, so it is never polled again.
        let mut scorer_joined = false;

        let mut seen = HashSet::new();
        tokio::pin!(shutdown);
        let mut stopping = self
            .resume_pending(&mut seen, &parse_tx, shutdown.as_mut())
            .await;
        let mut ticker = interval(self.config.scan_interval);
        ticker.set_missed_tick_behavior(MissedTickBehavior::Delay);
        let mut alive = self.pool_size;
        let outcome = loop {
            if stopping {
                break Ok(());
            }
            tokio::select! {
                // A dead worker is seen before the next scan can admit anything.
                biased;
                _ = &mut shutdown => stopping = true,
                Some(result) = workers.join_next() => {
                    alive -= 1;
                    match result {
                        Err(err) => error!(%err, alive, "parse worker died"),
                        Ok(()) => error!(alive, "parse worker stopped"),
                    }
                    if alive == 0 {
                        break Err(RunError::NoParseWorkerLeft);
                    }
                }
                result = &mut scorer, if !scorer_joined => {
                    scorer_joined = true;
                    match result {
                        Err(err) => {
                            error!(%err, "scoring stopped");
                            break Err(RunError::ScoringStopped);
                        }
                        // Only when every sender is gone, that is every worker: the branch
                        // above reports it.
                        Ok(()) => debug!("scoring finished, no parse worker can send"),
                    }
                }
                _ = ticker.tick() => {
                    stopping = self.scan(&mut seen, &parse_tx, &scoring, shutdown.as_mut(), &stop_tx).await;
                }
            }
        };

        match &outcome {
            Ok(()) => {
                info!("shutting down: no new parse starts, running jobs finish or time out")
            }
            Err(err) => error!(%err, "stopping"),
        }
        // `stop_tx` lives until the workers are joined, so they only see `true`.
        let _ = stop_tx.send(true);
        drop(parse_tx);
        while let Some(result) = workers.join_next().await {
            if let Err(err) = result {
                error!(%err, "parse worker stopped");
            }
        }
        if !scorer_joined && let Err(err) = scorer.await {
            error!(%err, "scoring stopped");
            if outcome.is_ok() {
                return Err(RunError::ScoringStopped);
            }
        }
        outcome
    }

    /// Queues the demos an earlier run admitted but did not finish, once each.
    /// Returns true if shutdown was observed, as in scan.
    async fn resume_pending<F: Future<Output = ()>>(
        &self,
        seen: &mut HashSet<DemoId>,
        parse_tx: &mpsc::UnboundedSender<Admitted>,
        mut shutdown: Pin<&mut F>,
    ) -> bool {
        let admit = self.admit.clone();
        let demos = match spawn_blocking(move || admit.pending()).await {
            Ok(Ok(demos)) => demos,
            // Admission errors may contain private names: the reason is not logged.
            Ok(Err(_)) => {
                error!("cannot list pending demos, they wait for the next start");
                return false;
            }
            Err(_) => {
                error!("pending task failed, pending demos wait for the next start");
                return false;
            }
        };
        info!(
            pending = demos.len(),
            "demos left pending by an earlier run"
        );
        for demo in demos {
            // pending() can block. Check even before the first recovered demo.
            if has_completed(shutdown.as_mut()).await {
                return true;
            }
            enqueue(seen, parse_tx, demo, "resumed");
        }
        false
    }

    /// Lists `incoming/` once and queues every demo not seen before in this session. Stops
    /// before the next admission once scoring is gone: the admission in flight may finish,
    /// the files after it stay in `incoming/`.
    ///
    /// Also stops once `shutdown` completes, before or during an admission. It then tells the
    /// workers to stop at once, lets the admission in flight finish, and returns `true`.
    /// `shutdown` is not polled again after that.
    async fn scan<F: Future<Output = ()>>(
        &self,
        seen: &mut HashSet<DemoId>,
        parse_tx: &mpsc::UnboundedSender<Admitted>,
        scoring: &mpsc::WeakUnboundedSender<DemoId>,
        mut shutdown: Pin<&mut F>,
        stop_tx: &watch::Sender<bool>,
    ) -> bool {
        let names = match list_files(&self.config.incoming) {
            Ok(names) => names,
            Err(err) => {
                warn!(%err, dir = %self.config.incoming.display(), "cannot list incoming");
                return false;
            }
        };
        if !names.is_empty() {
            info!(waiting = names.len(), "files in incoming");
        }

        for name in names {
            if scoring_gone(scoring) {
                warn!("scoring is gone, scan stopped");
                return false;
            }
            if has_completed(shutdown.as_mut()).await {
                let _ = stop_tx.send(true);
                return true;
            }
            let admit = self.admit.clone();
            let mut admission = spawn_blocking(move || admit.admit(&name));
            let mut stopping = false;
            let result = tokio::select! {
                biased;
                _ = shutdown.as_mut() => {
                    // No new parse from now on; the admission itself is not cut in half.
                    let _ = stop_tx.send(true);
                    stopping = true;
                    admission.await
                }
                result = &mut admission => result,
            };
            match result {
                Ok(Ok(demo)) => enqueue(seen, parse_tx, demo, "admitted"),
                Ok(Err(_)) => warn!("admission failed"),
                Err(_) => error!("admission task failed"),
            }
            if stopping {
                return true;
            }
        }
        false
    }
}

/// True if `future` has completed, without waiting for it.
async fn has_completed<F: Future<Output = ()>>(mut future: Pin<&mut F>) -> bool {
    std::future::poll_fn(|cx| Poll::Ready(future.as_mut().poll(cx).is_ready())).await
}

/// True once the scoring queue is closed (the scoring task ended) or has no sender left
/// (every parse worker is gone).
fn scoring_gone(scoring: &mpsc::WeakUnboundedSender<DemoId>) -> bool {
    scoring.upgrade().is_none_or(|tx| tx.is_closed())
}

/// Queues a demo unless its hash was already queued in this session.
fn enqueue(
    seen: &mut HashSet<DemoId>,
    parse_tx: &mpsc::UnboundedSender<Admitted>,
    demo: Admitted,
    how: &str,
) {
    if seen.insert(demo.id.clone()) {
        info!(demo = %demo.id, "{how}");
        // The queue stays open until `run` returns, so this cannot fail. A demo queued after
        // the workers were told to stop is not parsed: it stays in quarantine.
        let _ = parse_tx.send(demo);
    } else {
        debug!(demo = %demo.id, "already processed");
    }
}

/// Published regular files directly in `dir`, sorted by name.
fn list_files(dir: &Path) -> io::Result<Vec<OsString>> {
    let mut names = Vec::new();
    for entry in std::fs::read_dir(dir)? {
        let entry = entry?;
        let name = entry.file_name();
        if !name.as_encoded_bytes().starts_with(b".") && entry.file_type()?.is_file() {
            names.push(name);
        }
    }
    names.sort();
    Ok(names)
}

/// Takes admitted demos from the shared queue, parses and stores each, hands the outcome back
/// to admission, then sends a stored demo to scoring. Stops before taking a demo once `stop`
/// is set.
async fn parse_worker<A: Admit, P: Parse, S: Store>(
    queue: Arc<Mutex<mpsc::UnboundedReceiver<Admitted>>>,
    mut stop: watch::Receiver<bool>,
    score_tx: mpsc::UnboundedSender<DemoId>,
    admit: Arc<A>,
    parse: Arc<P>,
    store: Arc<S>,
    parse_timeout: Duration,
) {
    loop {
        let next = {
            let mut queue = queue.lock().await;
            tokio::select! {
                biased;
                _ = stop.wait_for(|stop| *stop) => None,
                demo = queue.recv() => demo,
            }
        };
        let Some(demo) = next else {
            return;
        };
        // The signal may come while this worker waited for the queue lock.
        if *stop.borrow() {
            return;
        }
        // No new parse once scoring is gone. The worker stays alive until the stop signal, so
        // `run` reports the scoring failure, not a lost worker. The demo stays in quarantine.
        if score_tx.is_closed() {
            error!(demo = %demo.id, "scoring is gone, the demo stays in quarantine");
            let _ = stop.wait_for(|stop| *stop).await;
            return;
        }
        let id = demo.id.clone();
        let started = Instant::now();
        info!(demo = %id, "job started");
        let end = run_job(demo.clone(), &parse, &store, parse_timeout).await;
        log_job_end(&id, &end, started);

        let JobEnd::Done(outcome) = end else {
            continue;
        };
        let admission = admit.clone();
        let stored = outcome == Outcome::Stored;
        match spawn_blocking(move || admission.finish(&demo, &outcome)).await {
            Ok(Ok(())) => {}
            // Admission errors may contain private names: only the hash is logged.
            Ok(Err(_)) => error!(demo = %id, "finish failed, the demo stays in quarantine"),
            Err(_) => error!(demo = %id, "finish task failed, the demo stays in quarantine"),
        }

        if stored && score_tx.send(id).is_err() {
            error!("scoring is gone, parse worker stops");
            return;
        }
    }
}

/// How one demo's job ended.
enum JobEnd {
    /// The demo was judged: admission is told.
    Done(Outcome),
    /// Our side failed (store error, parser panic). The demo is not judged and stays in
    /// quarantine.
    Kept(String),
}

/// Parses then stores one demo. Gives up on the parse after `parse_timeout`; the parse itself
/// keeps running until the sandbox stops it (see `Config::parse_timeout`).
async fn run_job<P: Parse, S: Store>(
    demo: Admitted,
    parse: &Arc<P>,
    store: &Arc<S>,
    parse_timeout: Duration,
) -> JobEnd {
    let id = demo.id.clone();
    let parser = parse.clone();
    let output = match timeout(parse_timeout, spawn_blocking(move || parser.parse(&demo))).await {
        Err(_) => return JobEnd::Done(Outcome::TimedOut(parse_timeout)),
        Ok(Ok(Ok(output))) => output,
        Ok(Ok(Err(reason))) => return JobEnd::Done(Outcome::Rejected(reason)),
        Ok(Err(err)) => return JobEnd::Kept(format!("parse panicked: {err}")),
    };
    match store.store(Parsed { id, output }).await {
        Ok(()) => JobEnd::Done(Outcome::Stored),
        Err(reason) => JobEnd::Kept(format!("store failed: {reason}")),
    }
}

/// The `job finished` line: hash, result, reason if any, and duration. Never a file name.
fn log_job_end(id: &DemoId, end: &JobEnd, started: Instant) {
    let elapsed_ms = started.elapsed().as_millis();
    match end {
        JobEnd::Done(Outcome::Stored) => {
            info!(demo = %id, result = %"stored", elapsed_ms, "job finished")
        }
        JobEnd::Done(Outcome::Rejected(reason)) => {
            warn!(demo = %id, result = %"rejected", %reason, elapsed_ms, "job finished")
        }
        JobEnd::Done(Outcome::TimedOut(limit)) => {
            let timeout_ms = limit.as_millis();
            warn!(demo = %id, result = %"timed out", timeout_ms, elapsed_ms, "job finished")
        }
        JobEnd::Kept(reason) => {
            error!(demo = %id, result = %"not judged", %reason, elapsed_ms, "job finished")
        }
    }
}

/// Scores stored demos one by one, as they arrive.
async fn score_loop<C: Score>(mut rx: mpsc::UnboundedReceiver<DemoId>, score: Arc<C>) {
    while let Some(id) = rx.recv().await {
        match score.score(&id).await {
            Ok(()) => info!(demo = %id, "scored"),
            Err(reason) => warn!(demo = %id, %reason, "scoring failed"),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const GIB: u64 = 1024 * 1024 * 1024;

    fn config(memory_per_job: u64, cpus_per_job: usize) -> Config {
        Config {
            incoming: PathBuf::from("incoming"),
            scan_interval: Duration::from_secs(1),
            memory_per_job,
            cpus_per_job,
            parse_timeout: Duration::from_secs(11),
            sandbox_timeout: Duration::from_secs(10),
        }
    }

    fn resources(free_memory: u64, cores: usize) -> Resources {
        Resources { free_memory, cores }
    }

    #[test]
    fn memory_can_limit_the_pool() {
        assert_eq!(
            pool_size(&config(2 * GIB, 1), &resources(5 * GIB, 8)),
            Ok(2)
        );
    }

    #[test]
    fn cores_can_limit_the_pool() {
        assert_eq!(pool_size(&config(GIB, 2), &resources(16 * GIB, 6)), Ok(3));
    }

    #[test]
    fn pool_has_at_least_one_worker() {
        assert_eq!(pool_size(&config(4 * GIB, 4), &resources(GIB, 2)), Ok(1));
    }

    #[test]
    fn zero_per_job_values_are_refused() {
        assert_eq!(
            pool_size(&config(0, 1), &resources(GIB, 2)),
            Err(ConfigError::ZeroMemoryPerJob)
        );
        assert_eq!(
            pool_size(&config(GIB, 0), &resources(GIB, 2)),
            Err(ConfigError::ZeroCpusPerJob)
        );
    }

    #[test]
    fn a_valid_config_passes_the_check() {
        assert_eq!(config(GIB, 1).check(), Ok(()));
    }

    #[test]
    fn the_parse_timeout_must_be_above_the_sandbox_limit() {
        for parse_timeout in [Duration::from_secs(10), Duration::from_secs(9)] {
            let config = Config {
                parse_timeout,
                ..config(GIB, 1)
            };
            let err = config.check().unwrap_err();
            assert_eq!(
                err,
                ConfigError::ParseTimeoutNotAboveSandbox {
                    parse_timeout,
                    sandbox_timeout: Duration::from_secs(10),
                }
            );
            assert!(err.to_string().contains("above the sandbox time limit"));
        }
    }

    #[test]
    fn the_check_refuses_zero_per_job_values() {
        assert_eq!(config(0, 1).check(), Err(ConfigError::ZeroMemoryPerJob));
        assert_eq!(config(GIB, 0).check(), Err(ConfigError::ZeroCpusPerJob));
    }

    #[test]
    fn a_timed_out_demo_gets_a_reason() {
        assert_eq!(Outcome::Stored.reason(), None);
        assert_eq!(
            Outcome::TimedOut(Duration::from_millis(1500)).reason(),
            Some("parse timed out after 1.5s".to_string())
        );
    }
}
