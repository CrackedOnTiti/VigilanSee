//! Scheduler tests with fake stages: no network, no container, no real demo.
//!
//! A test demo is a small file whose content is its demo id. The fake admission follows the
//! `Admit` contract: it moves the file out of `incoming/`, to `quarantine/<id>` if admitted,
//! to `rejected/<name>` with a `<name>.reason` file if not. When told a demo was rejected
//! after admission, it moves `quarantine/<id>` to `rejected/<id>` with `<id>.reason`. Its
//! record of finished demos lives in `Shared`, so it survives a scheduler restart: pending
//! demos are those in `quarantine/` that were never finished.

use std::collections::HashSet;
use std::ffi::OsStr;
use std::io;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Arc, Condvar, Mutex, OnceLock, mpsc};
use std::time::{Duration, Instant};

use tokio::sync::oneshot;
use tracing_subscriber::fmt::MakeWriter;
use vigilansee_core::scheduler::{
    Admit, Admitted, Config, DemoId, Failure, Outcome, Parse, Parsed, Resources, RunError,
    Scheduler, Score, Store,
};

const GIB: u64 = 1024 * 1024 * 1024;
const SCAN: Duration = Duration::from_millis(10);
const TIMEOUT: Duration = Duration::from_secs(10);

/// A directory under the system temp dir with `incoming/`, `quarantine/` and `rejected/`,
/// removed on drop.
struct TempDir(PathBuf);

impl TempDir {
    fn new(test: &str) -> Self {
        let path =
            std::env::temp_dir().join(format!("vigilansee-core-{}-{}", std::process::id(), test));
        let _ = std::fs::remove_dir_all(&path);
        for sub in ["incoming", "quarantine", "rejected"] {
            std::fs::create_dir_all(path.join(sub)).unwrap();
        }
        TempDir(path)
    }

    /// Writes the file next to `incoming/`, then renames it in, so a scan never sees it half
    /// written.
    fn drop_demo(&self, file: &str, id: &str) {
        let staging = self.0.join(file);
        std::fs::write(&staging, id).unwrap();
        std::fs::rename(&staging, self.0.join("incoming").join(file)).unwrap();
    }

    fn list(&self, sub: &str) -> Vec<String> {
        let mut names: Vec<String> = std::fs::read_dir(self.0.join(sub))
            .unwrap()
            .map(|entry| entry.unwrap().file_name().into_string().unwrap())
            .collect();
        names.sort();
        names
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

/// What the fake stages saw.
#[derive(Default)]
struct Shared {
    /// Holds `incoming/`, `quarantine/` and `rejected/`.
    root: PathBuf,
    parse_delay: Duration,
    active_parses: AtomicUsize,
    max_active_parses: AtomicUsize,
    parse_calls: Mutex<Vec<String>>,
    scored: Mutex<Vec<String>>,
    /// Scoring sends each demo id here when it starts.
    score_started_tx: Mutex<Option<mpsc::Sender<String>>>,
    /// The parse of demo "b" waits here for scoring of demo "a" to start.
    score_started_rx: Mutex<Option<mpsc::Receiver<String>>>,
    a_scored_while_b_parsed: AtomicBool,
    stored: Mutex<Vec<String>>,
    /// Demo ids whose first parse blocks until `release` is called.
    hold: Mutex<HashSet<String>>,
    released: (Mutex<bool>, Condvar),
    /// Parse timeout of the scheduler; zero means the default, `TIMEOUT`.
    parse_timeout: Duration,
    /// Demo ids `finish` was called for, with the outcome.
    finished: Mutex<Vec<(String, Outcome)>>,
    /// Every parse panics.
    panic_in_parse: AtomicBool,
    /// Every store panics. The store runs on the worker task, so the worker dies.
    panic_in_store: AtomicBool,
    /// File names whose first admission fails and leaves the file in `incoming/`.
    fail_admit_once: Mutex<HashSet<String>>,
    /// File names passed to `admit`, in call order.
    admit_calls: Mutex<Vec<String>>,
    /// Demo ids whose scoring panics. Scoring runs on its own task, so that task ends.
    panic_in_score: Mutex<HashSet<String>>,
    /// Demo ids whose scoring returns an error.
    fail_score: Mutex<HashSet<String>>,
    /// File name whose admission waits until a scoring panic has happened.
    admit_waits_for_score_panic: Mutex<Option<String>>,
    /// Set while a scoring panic unwinds.
    score_panicked: (Mutex<bool>, Condvar),
    /// File names whose admission blocks until `release_admission` is called.
    hold_admission: Mutex<HashSet<String>>,
    pending_gate: Mutex<Option<(oneshot::Sender<()>, std::sync::mpsc::Receiver<()>)>>,
    admission_released: (Mutex<bool>, Condvar),
}

/// Sets `Shared::score_panicked` when dropped during a panic.
struct PanicFlag<'a>(&'a Shared);

impl Drop for PanicFlag<'_> {
    fn drop(&mut self) {
        if std::thread::panicking() {
            let (panicked, signal) = &self.0.score_panicked;
            *panicked.lock().unwrap() = true;
            signal.notify_all();
        }
    }
}

/// One fake for all four stages.
#[derive(Clone)]
struct Fake(Arc<Shared>);

impl Admit for Fake {
    fn admit(&self, name: &OsStr) -> Result<Admitted, Failure> {
        let root = &self.0.root;
        let file = name.to_string_lossy().into_owned();
        self.0.admit_calls.lock().unwrap().push(file.clone());
        if self
            .0
            .admit_waits_for_score_panic
            .lock()
            .unwrap()
            .as_deref()
            == Some(file.as_str())
        {
            let (panicked, signal) = &self.0.score_panicked;
            let guard = panicked.lock().unwrap();
            // Bounded, so a failed test does not leave a thread blocked forever.
            let _ = signal
                .wait_timeout_while(guard, TIMEOUT, |panicked| !*panicked)
                .unwrap();
            // The scoring task is still unwinding: let it end before this admission returns.
            std::thread::sleep(Duration::from_millis(50));
        }
        if self.0.hold_admission.lock().unwrap().remove(&file) {
            let (released, signal) = &self.0.admission_released;
            let guard = released.lock().unwrap();
            // Bounded, so a failed test does not leave a thread blocked forever.
            let _ = signal
                .wait_timeout_while(guard, TIMEOUT, |released| !*released)
                .unwrap();
        }
        if self.0.fail_admit_once.lock().unwrap().remove(&file) {
            return Err(Failure("disk busy".into()));
        }
        let source = root.join("incoming").join(name);
        let id = std::fs::read_to_string(&source).map_err(|err| Failure(err.to_string()))?;
        if id == "reject" {
            let reason = "not a demo";
            let rejected = root.join("rejected");
            std::fs::rename(&source, rejected.join(name)).unwrap();
            let mut reason_file = name.to_os_string();
            reason_file.push(".reason");
            std::fs::write(rejected.join(reason_file), reason).unwrap();
            return Err(Failure(format!("{name:?} {reason}")));
        }
        let path = root.join("quarantine").join(&id);
        std::fs::rename(&source, &path).unwrap();
        Ok(Admitted {
            id: DemoId(id),
            path,
        })
    }

    fn finish(&self, demo: &Admitted, outcome: &Outcome) -> Result<(), Failure> {
        let id = &demo.id.0;
        if let Some(reason) = outcome.reason() {
            let rejected = self.0.root.join("rejected");
            std::fs::rename(&demo.path, rejected.join(id)).unwrap();
            std::fs::write(rejected.join(format!("{id}.reason")), reason).unwrap();
        }
        self.0
            .finished
            .lock()
            .unwrap()
            .push((id.clone(), outcome.clone()));
        Ok(())
    }

    fn pending(&self) -> Result<Vec<Admitted>, Failure> {
        if let Some((started, release)) = self.0.pending_gate.lock().unwrap().take() {
            started.send(()).unwrap();
            release.recv_timeout(TIMEOUT).unwrap();
        }
        let finished: HashSet<String> = self
            .0
            .finished
            .lock()
            .unwrap()
            .iter()
            .map(|(id, _)| id.clone())
            .collect();
        let quarantine = self.0.root.join("quarantine");
        let mut ids: Vec<String> = std::fs::read_dir(&quarantine)
            .unwrap()
            .map(|entry| entry.unwrap().file_name().into_string().unwrap())
            .filter(|id| !finished.contains(id))
            .collect();
        ids.sort();
        Ok(ids
            .into_iter()
            .map(|id| Admitted {
                path: quarantine.join(&id),
                id: DemoId(id),
            })
            .collect())
    }
}

impl Parse for Fake {
    fn parse(&self, demo: &Admitted) -> Result<Vec<u8>, Failure> {
        let s = &self.0;
        s.parse_calls.lock().unwrap().push(demo.id.0.clone());
        if s.panic_in_parse.load(Ordering::SeqCst) {
            panic!("parser bug");
        }
        let active = s.active_parses.fetch_add(1, Ordering::SeqCst) + 1;
        s.max_active_parses.fetch_max(active, Ordering::SeqCst);

        if demo.id.0 == "b"
            && let Some(rx) = s.score_started_rx.lock().unwrap().as_ref()
            && rx.recv_timeout(Duration::from_secs(5)).as_deref() == Ok("a")
        {
            s.a_scored_while_b_parsed.store(true, Ordering::SeqCst);
        }
        std::thread::sleep(s.parse_delay);
        if s.hold.lock().unwrap().remove(&demo.id.0) {
            let (released, signal) = &s.released;
            let guard = released.lock().unwrap();
            // Bounded, so a failed test does not leave a thread blocked forever.
            let _ = signal
                .wait_timeout_while(guard, TIMEOUT, |released| !*released)
                .unwrap();
        }

        s.active_parses.fetch_sub(1, Ordering::SeqCst);
        if demo.id.0 == "broken" {
            return Err(Failure("corrupt header".into()));
        }
        Ok(demo.id.0.clone().into_bytes())
    }
}

impl Store for Fake {
    async fn store(&self, parsed: Parsed) -> Result<(), Failure> {
        if self.0.panic_in_store.load(Ordering::SeqCst) {
            panic!("store bug");
        }
        self.0.stored.lock().unwrap().push(parsed.id.0);
        Ok(())
    }
}

impl Score for Fake {
    async fn score(&self, id: &DemoId) -> Result<(), Failure> {
        if let Some(tx) = self.0.score_started_tx.lock().unwrap().as_ref() {
            let _ = tx.send(id.0.clone());
        }
        if self.0.panic_in_score.lock().unwrap().contains(&id.0) {
            let _flag = PanicFlag(&self.0);
            panic!("score bug");
        }
        if self.0.fail_score.lock().unwrap().contains(&id.0) {
            return Err(Failure("no players".into()));
        }
        self.0.scored.lock().unwrap().push(id.0.clone());
        Ok(())
    }
}

fn scheduler(fake: &Fake, pool: u64) -> Scheduler<Fake, Fake, Fake, Fake> {
    let config = Config {
        incoming: fake.0.root.join("incoming"),
        scan_interval: SCAN,
        memory_per_job: GIB,
        cpus_per_job: 1,
        parse_timeout: if fake.0.parse_timeout.is_zero() {
            TIMEOUT
        } else {
            fake.0.parse_timeout
        },
        sandbox_timeout: Duration::from_millis(1),
    };
    let resources = Resources {
        free_memory: pool * GIB,
        cores: 64,
    };
    let scheduler = Scheduler::new(
        config,
        resources,
        fake.clone(),
        fake.clone(),
        fake.clone(),
        fake.clone(),
    )
    .unwrap();
    assert_eq!(scheduler.pool_size(), pool as usize);
    scheduler
}

/// Runs the scheduler until `done` holds, then for a few more scans, then shuts it down.
async fn run_until(
    scheduler: Scheduler<Fake, Fake, Fake, Fake>,
    shared: &Shared,
    done: impl Fn(&Shared) -> bool,
) {
    let (stop_tx, stop_rx) = oneshot::channel::<()>();
    let task = tokio::spawn(scheduler.run(async {
        let _ = stop_rx.await;
    }));
    wait_for(shared, done).await;
    tokio::time::sleep(SCAN * 5).await;
    stop_tx.send(()).unwrap();
    task.await.unwrap().unwrap();
}

async fn wait_for(shared: &Shared, done: impl Fn(&Shared) -> bool) {
    let start = Instant::now();
    while !done(shared) {
        assert!(start.elapsed() < TIMEOUT, "timed out");
        tokio::time::sleep(Duration::from_millis(5)).await;
    }
}

fn scored(shared: &Shared) -> Vec<String> {
    let mut scored = shared.scored.lock().unwrap().clone();
    scored.sort();
    scored
}

fn parse_calls(shared: &Shared) -> Vec<String> {
    let mut calls = shared.parse_calls.lock().unwrap().clone();
    calls.sort();
    calls
}

fn fake(dir: &TempDir, parse_delay: Duration) -> Fake {
    logs();
    Fake(Arc::new(Shared {
        root: dir.0.clone(),
        parse_delay,
        ..Shared::default()
    }))
}

fn finished(shared: &Shared) -> Vec<String> {
    let mut ids: Vec<String> = shared
        .finished
        .lock()
        .unwrap()
        .iter()
        .map(|(id, _)| id.clone())
        .collect();
    ids.sort();
    ids
}

/// Lets every held parse finish.
fn release(shared: &Shared) {
    let (released, signal) = &shared.released;
    *released.lock().unwrap() = true;
    signal.notify_all();
}

fn release_admission(shared: &Shared) {
    let (released, signal) = &shared.admission_released;
    *released.lock().unwrap() = true;
    signal.notify_all();
}

fn admit_calls(shared: &Shared) -> Vec<String> {
    shared.admit_calls.lock().unwrap().clone()
}

fn stored(shared: &Shared) -> Vec<String> {
    let mut stored = shared.stored.lock().unwrap().clone();
    stored.sort();
    stored
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn never_more_than_n_parses_at_once() {
    let dir = TempDir::new("pool");
    for i in 0..8 {
        dir.drop_demo(&format!("{i}.dem"), &format!("demo{i}"));
    }
    let fake = fake(&dir, Duration::from_millis(50));

    run_until(scheduler(&fake, 2), &fake.0, |s| scored(s).len() == 8).await;

    assert_eq!(fake.0.max_active_parses.load(Ordering::SeqCst), 2);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn every_file_is_processed_exactly_once() {
    let dir = TempDir::new("once");
    // Only the visible files are ready for admission.
    dir.drop_demo(".pending-private.dem", "c");
    dir.drop_demo("a.dem", "a");
    dir.drop_demo("b.dem", "b");
    // Same content under another name: same demo id.
    dir.drop_demo("a-copy.dem", "a");
    let fake = fake(&dir, Duration::ZERO);
    let shared = fake.0.clone();

    let (stop_tx, stop_rx) = oneshot::channel::<()>();
    let task = tokio::spawn(scheduler(&fake, 2).run(async {
        let _ = stop_rx.await;
    }));
    wait_for(&shared, |s| scored(s).len() >= 2).await;
    assert_eq!(dir.list("incoming"), [".pending-private.dem"]);
    assert_eq!(scored(&shared), ["a", "b"]);
    // A new file dropped while the scheduler runs, and demo "a" dropped again on a later
    // scan under another name.
    let incoming = dir.0.join("incoming");
    std::fs::rename(
        incoming.join(".pending-private.dem"),
        incoming.join("published-private.dem"),
    )
    .unwrap();
    dir.drop_demo("a-again.dem", "a");
    wait_for(&shared, |s| {
        scored(s).len() == 3 && dir.list("incoming").is_empty()
    })
    .await;
    stop_tx.send(()).unwrap();
    task.await.unwrap().unwrap();

    assert_eq!(parse_calls(&shared), ["a", "b", "c"]);
    assert_eq!(scored(&shared), ["a", "b", "c"]);
    let logs = logs().text();
    for name in [
        ".pending-private.dem",
        "published-private.dem",
        "a-again.dem",
    ] {
        assert!(!logs.contains(name), "{name}");
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn a_failed_admission_is_retried_on_a_later_scan_and_processed_once() {
    let dir = TempDir::new("admit-retry");
    dir.drop_demo("1.dem", "flaky");
    dir.drop_demo("2.dem", "b");
    dir.drop_demo("3.dem", "c");
    let fake = fake(&dir, Duration::ZERO);
    fake.0
        .fail_admit_once
        .lock()
        .unwrap()
        .insert("1.dem".into());

    run_until(scheduler(&fake, 2), &fake.0, |s| scored(s).len() == 3).await;

    // The first scan admits "2.dem" and "3.dem" right after the failure; "1.dem" stays in
    // incoming/ and is admitted on a later scan.
    assert_eq!(
        *fake.0.admit_calls.lock().unwrap(),
        ["1.dem", "2.dem", "3.dem", "1.dem"]
    );
    assert_eq!(parse_calls(&fake.0), ["b", "c", "flaky"]);
    assert_eq!(stored(&fake.0), ["b", "c", "flaky"]);
    assert_eq!(scored(&fake.0), ["b", "c", "flaky"]);
    assert_eq!(finished(&fake.0), ["b", "c", "flaky"]);
    assert!(dir.list("incoming").is_empty());
    assert_eq!(dir.list("quarantine"), ["b", "c", "flaky"]);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn incoming_is_empty_after_a_scan() {
    let dir = TempDir::new("consumed");
    dir.drop_demo("1.dem", "a");
    dir.drop_demo("2.dem", "reject");
    dir.drop_demo("3.dem", "b");
    let fake = fake(&dir, Duration::ZERO);

    run_until(scheduler(&fake, 1), &fake.0, |s| scored(s).len() == 2).await;

    assert!(dir.list("incoming").is_empty());
    assert_eq!(dir.list("quarantine"), ["a", "b"]);
    assert_eq!(dir.list("rejected"), ["2.dem", "2.dem.reason"]);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn a_parse_failure_is_logged_and_the_next_demo_runs() {
    let dir = TempDir::new("failure");
    dir.drop_demo("1.dem", "broken");
    dir.drop_demo("2-failure-test.dem", "reject");
    dir.drop_demo("3.dem", "good");
    let fake = fake(&dir, Duration::ZERO);

    run_until(scheduler(&fake, 1), &fake.0, |s| !scored(s).is_empty()).await;

    assert_eq!(parse_calls(&fake.0), ["broken", "good"]);
    assert_eq!(scored(&fake.0), ["good"]);
    // Refused by admission, then by the parser: both end in `rejected/` with a reason.
    assert_eq!(
        dir.list("rejected"),
        [
            "2-failure-test.dem",
            "2-failure-test.dem.reason",
            "broken",
            "broken.reason"
        ]
    );
    let reason = std::fs::read_to_string(dir.0.join("rejected/broken.reason")).unwrap();
    assert_eq!(reason, "corrupt header");
    assert_eq!(dir.list("quarantine"), ["good"]);
    assert_eq!(
        *fake.0.finished.lock().unwrap(),
        [
            (
                "broken".to_string(),
                Outcome::Rejected(Failure("corrupt header".into()))
            ),
            ("good".to_string(), Outcome::Stored)
        ]
    );
    // The log holds the output of every test in this binary; these lines are only this test's.
    let logs = logs().text();
    assert!(
        logs.contains("job finished demo=broken result=rejected reason=corrupt header"),
        "{logs}"
    );
    assert!(logs.contains("admission failed"), "{logs}");
    assert!(!logs.contains("2-failure-test.dem"), "{logs}");
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn scoring_of_a_starts_before_parsing_of_b_finishes() {
    let dir = TempDir::new("overlap");
    dir.drop_demo("1.dem", "a");
    dir.drop_demo("2.dem", "b");
    let fake = fake(&dir, Duration::ZERO);
    let (tx, rx) = mpsc::channel();
    *fake.0.score_started_tx.lock().unwrap() = Some(tx);
    *fake.0.score_started_rx.lock().unwrap() = Some(rx);

    // One parse worker: "b" is parsed after "a", and its parse waits for scoring of "a".
    run_until(scheduler(&fake, 1), &fake.0, |s| scored(s).len() == 2).await;

    assert!(fake.0.a_scored_while_b_parsed.load(Ordering::SeqCst));
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn a_parse_past_the_timeout_is_rejected_and_the_next_demo_runs() {
    let dir = TempDir::new("timeout");
    dir.drop_demo("1.dem", "hangs");
    dir.drop_demo("2.dem", "after-hang");
    logs();
    let fake = Fake(Arc::new(Shared {
        root: dir.0.clone(),
        parse_timeout: Duration::from_millis(200),
        hold: Mutex::new(HashSet::from(["hangs".to_string()])),
        ..Shared::default()
    }));

    // One worker: "after-hang" only runs if the worker gave up on "hangs".
    run_until(scheduler(&fake, 1), &fake.0, |s| {
        scored(s) == ["after-hang"]
    })
    .await;

    assert_eq!(parse_calls(&fake.0), ["after-hang", "hangs"]);
    assert_eq!(stored(&fake.0), ["after-hang"]);
    assert_eq!(dir.list("rejected"), ["hangs", "hangs.reason"]);
    let reason = std::fs::read_to_string(dir.0.join("rejected/hangs.reason")).unwrap();
    assert_eq!(reason, "parse timed out after 200ms");
    let logs = logs().text();
    assert!(
        logs.contains("job finished demo=hangs result=timed out timeout_ms=200"),
        "{logs}"
    );
    release(&fake.0);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn demos_left_pending_are_processed_once_after_a_restart() {
    let dir = TempDir::new("restart");
    // What an earlier run left: two admitted demos never finished, one finished.
    for id in ["left-1", "left-2", "done-earlier"] {
        std::fs::write(dir.0.join("quarantine").join(id), id).unwrap();
    }
    let fake = fake(&dir, Duration::ZERO);
    fake.0
        .finished
        .lock()
        .unwrap()
        .push(("done-earlier".into(), Outcome::Stored));
    // "left-2" is also dropped again, so the first scan sees it too.
    dir.drop_demo("again.dem", "left-2");
    dir.drop_demo("fresh.dem", "fresh");

    run_until(scheduler(&fake, 2), &fake.0, |s| scored(s).len() == 3).await;

    assert_eq!(parse_calls(&fake.0), ["fresh", "left-1", "left-2"]);
    assert_eq!(stored(&fake.0), ["fresh", "left-1", "left-2"]);
    assert_eq!(scored(&fake.0), ["fresh", "left-1", "left-2"]);
    assert_eq!(
        finished(&fake.0),
        ["done-earlier", "fresh", "left-1", "left-2"]
    );
    assert!(dir.list("incoming").is_empty());
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn killing_the_scheduler_during_a_job_loses_no_demo_and_repeats_none() {
    let dir = TempDir::new("kill");
    for id in ["a", "b", "c"] {
        dir.drop_demo(&format!("{id}.dem"), id);
    }
    let fake = fake(&dir, Duration::ZERO);
    fake.0.hold.lock().unwrap().insert("b".into());

    // First run, one worker: "a" is done, "b" is being parsed, "c" waits. Then it is killed:
    // the task is aborted without its shutdown path, as a killed process would be.
    let task = tokio::spawn(scheduler(&fake, 1).run(std::future::pending::<()>()));
    wait_for(&fake.0, |s| {
        scored(s) == ["a"] && parse_calls(s) == ["a", "b"]
    })
    .await;
    task.abort();
    assert!(task.await.unwrap_err().is_cancelled());
    // The killed parse of "b" returns into nothing.
    release(&fake.0);
    assert_eq!(stored(&fake.0), ["a"]);

    // Restart on the same state.
    run_until(scheduler(&fake, 1), &fake.0, |s| scored(s).len() == 3).await;

    assert_eq!(stored(&fake.0), ["a", "b", "c"]);
    assert_eq!(scored(&fake.0), ["a", "b", "c"]);
    assert_eq!(finished(&fake.0), ["a", "b", "c"]);
    // "b" was parsed twice: the killed attempt and the one after the restart.
    assert_eq!(parse_calls(&fake.0), ["a", "b", "b", "c"]);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn no_new_parse_starts_after_the_shutdown_signal() {
    let (stop_tx, stop_rx) = oneshot::channel::<()>();
    stops_after_the_running_job(
        "shutdown",
        async {
            let _ = stop_rx.await;
        },
        move || stop_tx.send(()).unwrap(),
    )
    .await;
}

#[cfg(unix)]
#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn sigterm_stops_the_scheduler_like_ctrl_c() {
    // The handlers are installed here, so the SIGTERM below does not end the test process.
    let signal = vigilansee_core::shutdown::signal().unwrap();
    stops_after_the_running_job(
        "sigterm",
        async {
            assert_eq!(signal.await, "SIGTERM");
        },
        || {
            let status = std::process::Command::new("kill")
                .args(["-TERM", &std::process::id().to_string()])
                .status()
                .unwrap();
            assert!(status.success());
        },
    )
    .await;
}

/// Runs "a", "b" and "c" with one worker, triggers the shutdown while "a" is parsed, and
/// checks that "a" ends normally and nothing else starts.
async fn stops_after_the_running_job(
    name: &str,
    shutdown: impl Future<Output = ()> + Send + 'static,
    trigger: impl FnOnce(),
) {
    let dir = TempDir::new(name);
    for id in ["a", "b", "c"] {
        dir.drop_demo(&format!("{id}.dem"), id);
    }
    let fake = fake(&dir, Duration::ZERO);
    fake.0.hold.lock().unwrap().insert("a".into());

    let task = tokio::spawn(scheduler(&fake, 1).run(shutdown));
    // One worker: "a" is being parsed, "b" and "c" are queued.
    wait_for(&fake.0, |s| {
        parse_calls(s) == ["a"] && s.root.join("incoming").read_dir().unwrap().count() == 0
    })
    .await;
    trigger();
    // Give the scheduler time to see the signal before "a" ends.
    tokio::time::sleep(SCAN * 5).await;
    release(&fake.0);
    task.await.unwrap().unwrap();

    // The running job finished, nothing else started.
    assert_eq!(parse_calls(&fake.0), ["a"]);
    assert_eq!(stored(&fake.0), ["a"]);
    assert_eq!(scored(&fake.0), ["a"]);
    // "b" and "c" wait in quarantine for the next start.
    let pending: Vec<String> = fake
        .pending()
        .unwrap()
        .into_iter()
        .map(|d| d.id.0)
        .collect();
    assert_eq!(pending, ["b", "c"]);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn a_parse_that_panics_ends_its_demo_but_not_the_worker() {
    let dir = TempDir::new("parse-panic");
    for id in ["p1", "p2", "p3"] {
        dir.drop_demo(&format!("{id}.dem"), id);
    }
    let fake = fake(&dir, Duration::ZERO);
    fake.0.panic_in_parse.store(true, Ordering::SeqCst);

    // One worker: it only reaches "p2" and "p3" if it survived the panic on the one before.
    run_until(scheduler(&fake, 1), &fake.0, |s| parse_calls(s).len() == 3).await;

    assert_eq!(parse_calls(&fake.0), ["p1", "p2", "p3"]);
    assert!(stored(&fake.0).is_empty());
    // Not judged: the demos stay in quarantine for the next start.
    assert!(finished(&fake.0).is_empty());
    assert_eq!(pending_ids(&fake), ["p1", "p2", "p3"]);
    assert!(
        logs()
            .text()
            .contains("job finished demo=p1 result=not judged reason=parse panicked")
    );
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn no_demo_is_admitted_once_every_parse_worker_is_dead() {
    let dir = TempDir::new("dead-workers");
    for id in ["d1", "d2", "d3"] {
        dir.drop_demo(&format!("{id}.dem"), id);
    }
    let fake = fake(&dir, Duration::ZERO);
    fake.0.panic_in_store.store(true, Ordering::SeqCst);

    // Two workers. The first scan admits all three demos; "d1" and "d2" each kill a worker,
    // "d3" stays queued.
    let task = tokio::spawn(scheduler(&fake, 2).run(std::future::pending::<()>()));
    wait_for(&fake.0, |s| parse_calls(s).len() == 2).await;
    tokio::time::sleep(SCAN * 5).await;
    // Dropped after the last worker died: nothing could parse it.
    dir.drop_demo("late.dem", "late");
    tokio::time::sleep(SCAN * 10).await;

    assert_eq!(
        dir.list("incoming"),
        ["late.dem"],
        "admitted with no worker left"
    );
    assert_eq!(parse_calls(&fake.0), ["d1", "d2"]);
    // Admitted before the failure was seen: still in quarantine for restart recovery.
    assert_eq!(pending_ids(&fake), ["d1", "d2", "d3"]);
    assert!(
        task.is_finished(),
        "the scheduler kept running with no worker"
    );
    assert_eq!(task.await.unwrap(), Err(RunError::NoParseWorkerLeft));
    assert!(logs().text().contains("no parse worker is left"));
}

fn pending_ids(fake: &Fake) -> Vec<String> {
    fake.pending()
        .unwrap()
        .into_iter()
        .map(|demo| demo.id.0)
        .collect()
}

/// The log output of the whole test binary, captured by one global subscriber. A subscriber
/// set per test with `set_default` misses events when tests run in parallel, because
/// `tracing` caches per callsite whether anyone listens.
fn logs() -> &'static Captured {
    static LOGS: OnceLock<Captured> = OnceLock::new();
    LOGS.get_or_init(|| {
        let logs = Captured::default();
        tracing_subscriber::fmt()
            .with_writer(logs.clone())
            .with_max_level(tracing::Level::DEBUG)
            .with_ansi(false)
            .init();
        logs
    })
}

/// Collects log output in memory.
#[derive(Clone, Default)]
struct Captured(Arc<Mutex<Vec<u8>>>);

impl Captured {
    fn text(&self) -> String {
        String::from_utf8(self.0.lock().unwrap().clone()).unwrap()
    }
}

impl io::Write for Captured {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        self.0.lock().unwrap().extend_from_slice(buf);
        Ok(buf.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

impl<'a> MakeWriter<'a> for Captured {
    type Writer = Captured;

    fn make_writer(&'a self) -> Self::Writer {
        self.clone()
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn each_job_is_logged_by_hash_and_result_never_by_name() {
    let dir = TempDir::new("job-log");
    dir.drop_demo("private-job-name.dem", "logged");
    let fake = fake(&dir, Duration::ZERO);

    run_until(scheduler(&fake, 1), &fake.0, |s| scored(s) == ["logged"]).await;

    let logs = logs().text();
    assert!(logs.contains("job started demo=logged"), "{logs}");
    assert!(
        logs.contains("job finished demo=logged result=stored elapsed_ms="),
        "{logs}"
    );
    assert!(!logs.contains("private-job-name"), "{logs}");
}

/// How long a test waits for the scheduler to stop on its own after scoring died.
const SCORING_DEATH_SEEN_WITHIN: Duration = Duration::from_secs(2);

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn a_scoring_panic_with_no_further_input_stops_the_scheduler() {
    let dir = TempDir::new("score-panic");
    dir.drop_demo("1.dem", "last");
    let fake = fake(&dir, Duration::ZERO);
    fake.0.panic_in_score.lock().unwrap().insert("last".into());

    // No shutdown signal is ever sent: the scheduler must stop by itself.
    let run = scheduler(&fake, 2).run(std::future::pending::<()>());
    let result = tokio::time::timeout(TIMEOUT, run)
        .await
        .expect("the scheduler kept running after scoring died");

    assert_eq!(result, Err(RunError::ScoringStopped));
    assert_eq!(stored(&fake.0), ["last"]);
    assert_eq!(finished(&fake.0), ["last"]);
    assert!(scored(&fake.0).is_empty());
    assert!(logs().text().contains("scoring stopped"));
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn the_scheduler_fails_soon_after_scoring_dies() {
    let dir = TempDir::new("score-panic-soon");
    let fake = fake(&dir, Duration::ZERO);
    fake.0.panic_in_score.lock().unwrap().insert("last".into());
    let shared = fake.0.clone();

    let task = tokio::spawn(scheduler(&fake, 2).run(std::future::pending::<()>()));
    dir.drop_demo("1.dem", "last");
    wait_for(&shared, |s| stored(s) == ["last"]).await;
    let stored_at = Instant::now();
    let result = tokio::time::timeout(TIMEOUT, task)
        .await
        .expect("the scheduler kept running after scoring died")
        .unwrap();

    assert_eq!(result, Err(RunError::ScoringStopped));
    assert!(stored_at.elapsed() < SCORING_DEATH_SEEN_WITHIN);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn a_scoring_panic_during_shutdown_makes_stop_return_an_error() {
    let dir = TempDir::new("score-panic-shutdown");
    dir.drop_demo("1.dem", "late");
    let fake = fake(&dir, Duration::ZERO);
    fake.0.hold.lock().unwrap().insert("late".into());
    fake.0.panic_in_score.lock().unwrap().insert("late".into());
    let shared = fake.0.clone();

    let (stop_tx, stop_rx) = oneshot::channel::<()>();
    let task = tokio::spawn(scheduler(&fake, 1).run(async {
        let _ = stop_rx.await;
    }));
    // The job is running when the signal comes; it is stored and scored during shutdown.
    wait_for(&shared, |s| parse_calls(s) == ["late"]).await;
    stop_tx.send(()).unwrap();
    tokio::time::sleep(SCAN * 5).await;
    release(&shared);
    let result = tokio::time::timeout(TIMEOUT, task)
        .await
        .expect("shutdown did not end")
        .unwrap();

    assert_eq!(result, Err(RunError::ScoringStopped));
    assert_eq!(stored(&shared), ["late"]);
    assert!(scored(&shared).is_empty());
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn no_admission_or_parse_starts_once_scoring_is_gone() {
    let dir = TempDir::new("score-panic-admission");
    for (file, id) in [("1.dem", "first"), ("2.dem", "second"), ("3.dem", "third")] {
        dir.drop_demo(file, id);
    }
    let fake = fake(&dir, Duration::ZERO);
    fake.0.panic_in_score.lock().unwrap().insert("first".into());
    // The scan admits "1.dem", then waits in the admission of "2.dem" until scoring of
    // "first" has panicked. That admission may finish; nothing may start after it.
    *fake.0.admit_waits_for_score_panic.lock().unwrap() = Some("2.dem".into());
    let shared = fake.0.clone();

    let run = scheduler(&fake, 1).run(std::future::pending::<()>());
    let result = tokio::time::timeout(TIMEOUT, run)
        .await
        .expect("the scheduler kept running after scoring died");

    assert_eq!(result, Err(RunError::ScoringStopped));
    assert_eq!(*shared.admit_calls.lock().unwrap(), ["1.dem", "2.dem"]);
    assert_eq!(
        dir.list("incoming"),
        ["3.dem"],
        "admitted after scoring died"
    );
    assert_eq!(parse_calls(&shared), ["first"], "parsed after scoring died");
    // Admitted while scoring died: still in quarantine for restart recovery.
    assert_eq!(pending_ids(&fake), ["second"]);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn a_scoring_error_only_ends_that_demo() {
    let dir = TempDir::new("score-error");
    dir.drop_demo("1.dem", "a");
    let fake = fake(&dir, Duration::ZERO);
    fake.0.fail_score.lock().unwrap().insert("a".into());
    let shared = fake.0.clone();

    let (stop_tx, stop_rx) = oneshot::channel::<()>();
    let task = tokio::spawn(scheduler(&fake, 2).run(async {
        let _ = stop_rx.await;
    }));
    wait_for(&shared, |s| stored(s) == ["a"]).await;
    // The scheduler is still running and scores the next demo.
    dir.drop_demo("2.dem", "b");
    wait_for(&shared, |s| scored(s) == ["b"]).await;
    assert!(!task.is_finished());
    stop_tx.send(()).unwrap();
    assert_eq!(task.await.unwrap(), Ok(()));

    assert_eq!(stored(&shared), ["a", "b"]);
    assert_eq!(finished(&shared), ["a", "b"]);
    assert!(logs().text().contains("scoring failed"));
}

/// One worker, three demos in `incoming/`. The admission of "a.dem" blocks, and the shutdown
/// comes while it runs. That admission finishes; nothing is admitted or parsed after it.
async fn shut_down_during_an_admission(dir: &TempDir) -> Fake {
    for id in ["a", "b", "c"] {
        dir.drop_demo(&format!("{id}.dem"), id);
    }
    let fake = fake(dir, Duration::ZERO);
    fake.0.hold_admission.lock().unwrap().insert("a.dem".into());
    let shared = fake.0.clone();

    let (stop_tx, stop_rx) = oneshot::channel::<()>();
    let task = tokio::spawn(scheduler(&fake, 1).run(async {
        let _ = stop_rx.await;
    }));
    wait_for(&shared, |s| admit_calls(s) == ["a.dem"]).await;
    stop_tx.send(()).unwrap();
    tokio::time::sleep(SCAN * 5).await;
    release_admission(&shared);
    let result = tokio::time::timeout(TIMEOUT, task)
        .await
        .expect("shutdown did not end")
        .unwrap();

    assert_eq!(result, Ok(()));
    assert_eq!(
        admit_calls(&shared),
        ["a.dem"],
        "admitted after the shutdown"
    );
    assert!(parse_calls(&shared).is_empty(), "parsed after the shutdown");
    assert_eq!(dir.list("incoming"), ["b.dem", "c.dem"]);
    // Admitted during the shutdown: still in quarantine for restart recovery.
    assert_eq!(pending_ids(&fake), ["a"]);
    fake
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn a_shutdown_during_an_admission_admits_and_parses_nothing_more() {
    let dir = TempDir::new("shutdown-admission");
    shut_down_during_an_admission(&dir).await;
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn the_demo_admitted_during_a_shutdown_is_resumed_once_at_the_next_start() {
    let dir = TempDir::new("shutdown-admission-restart");
    let fake = shut_down_during_an_admission(&dir).await;

    run_until(scheduler(&fake, 1), &fake.0, |s| scored(s).len() == 3).await;

    assert_eq!(parse_calls(&fake.0), ["a", "b", "c"]);
    assert_eq!(stored(&fake.0), ["a", "b", "c"]);
    assert_eq!(finished(&fake.0), ["a", "b", "c"]);
    assert!(dir.list("incoming").is_empty());
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn shutdown_during_recovery_leaves_pending_demos_for_the_next_start() {
    let dir = TempDir::new("shutdown-recovery");
    for id in ["recovery-a", "recovery-b"] {
        std::fs::write(dir.0.join("quarantine").join(id), id).unwrap();
    }
    let fake = fake(&dir, Duration::ZERO);
    let (started, listing) = oneshot::channel();
    let (release, gate) = std::sync::mpsc::channel();
    *fake.0.pending_gate.lock().unwrap() = Some((started, gate));
    let (stop, shutdown) = oneshot::channel();
    let task = tokio::spawn(scheduler(&fake, 1).run(async { shutdown.await.unwrap() }));

    tokio::time::timeout(TIMEOUT, listing)
        .await
        .unwrap()
        .unwrap();
    stop.send(()).unwrap();
    release.send(()).unwrap();
    assert_eq!(
        tokio::time::timeout(TIMEOUT, task).await.unwrap().unwrap(),
        Ok(())
    );
    // The stop may reach a worker before it parses an incorrectly queued demo.
    assert!(!logs().text().contains("recovery-a"));
    assert!(parse_calls(&fake.0).is_empty());
    assert_eq!(pending_ids(&fake), ["recovery-a", "recovery-b"]);

    run_until(scheduler(&fake, 1), &fake.0, |s| scored(s).len() == 2).await;
    assert_eq!(parse_calls(&fake.0), ["recovery-a", "recovery-b"]);
    assert_eq!(finished(&fake.0), ["recovery-a", "recovery-b"]);
    assert!(logs().text().contains("recovery-a"));
}
