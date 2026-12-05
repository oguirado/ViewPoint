//! Best-effort raw measurements. The writer owns the stream and never uses
//! product state, and request handlers never wait for the writer.
use crate::journal::sha256_hex;
use serde_json::{json, Value};
use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
use std::sync::mpsc;
use std::sync::{Arc, Mutex, TryLockError};
use std::thread;
use std::time::{Duration, Instant};

const COMPONENT: &str = "core.serve";
const QUEUE_CAPACITY: usize = 1024;
// A stalled sink may delay a seal, never pin it.
const SEAL_DEADLINE: Duration = Duration::from_secs(2);
const NS_PER_SEC: u64 = 1_000_000_000;
const MAX_CORR_BYTES: usize = 128;
const MIN_KEY_TOKEN: usize = 32;

// Diagnostics never use `eprintln!`: std re-panics when a print fails, so a
// closed stderr would turn an unmeasurable sink into a dead server.
fn warn(message: std::fmt::Arguments<'_>) {
    let _ = writeln!(io::stderr(), "{message}");
}

#[derive(Clone, Copy)]
struct Clock {
    anchor: Instant,
    anchor_ns: u64,
}

impl Clock {
    fn new() -> Option<Self> {
        if !cfg!(target_os = "linux") {
            return None;
        }
        let anchor = Instant::now();
        Some(Self {
            anchor,
            anchor_ns: parse_monotonic(&format!("{anchor:?}"))?,
        })
    }

    fn now(self) -> u64 {
        self.anchor_ns + self.anchor.elapsed().as_nanos() as u64
    }
}

// Linux std uses CLOCK_MONOTONIC. Only the initial sample needs to read the
// raw timespec from Debug. Refuse an unknown representation.
pub(crate) fn parse_monotonic(value: &str) -> Option<u64> {
    let (seconds, nanos) = value
        .strip_prefix("Instant { tv_sec: ")?
        .strip_suffix(" }")?
        .split_once(", tv_nsec: ")?;
    let seconds: u64 = seconds.parse().ok()?;
    let nanos: u64 = nanos.parse().ok()?;
    if nanos >= NS_PER_SEC {
        return None;
    }
    seconds.checked_mul(NS_PER_SEC)?.checked_add(nanos)
}

pub(crate) fn monotonic_ns() -> Option<u64> {
    Some(Clock::new()?.anchor_ns)
}

#[derive(Clone, Copy)]
pub(crate) enum Censor {
    Timeout,
    Drop,
    Backpressure,
}

impl Censor {
    fn reason(self) -> &'static str {
        match self {
            Self::Timeout => "timeout",
            Self::Drop => "drop",
            Self::Backpressure => "backpressure",
        }
    }
}

struct Row {
    time: u64,
    fields: Value,
}

#[derive(Clone, Copy)]
pub(crate) enum RunStatus {
    Ok,
    Error,
    Killed,
}

impl RunStatus {
    fn text(self) -> &'static str {
        match self {
            Self::Ok => "ok",
            Self::Error => "error",
            Self::Killed => "killed",
        }
    }
}

struct Seal {
    status: RunStatus,
    deadline: Instant,
}

struct Producer {
    rows: mpsc::SyncSender<Row>,
    seal: mpsc::SyncSender<Seal>,
    sealed: mpsc::Receiver<bool>,
}

pub(crate) struct Sink {
    producer: Mutex<Option<Producer>>,
    dropped: Arc<AtomicU64>,
    clock: Clock,
    home: Option<String>,
}

impl Sink {
    pub(crate) fn open(config: &impl serde::Serialize) -> Option<Arc<Self>> {
        // The only disabled-path work is checking the opt-in at startup.
        let root = std::env::var_os("VP_MEAS_DIR")?;
        if root.is_empty() {
            // Silence here would be indistinguishable from a deliberate
            // unmeasured run.
            warn(format_args!(
                "core measurement disabled: VP_MEAS_DIR is empty"
            ));
            return None;
        }
        let run_id = std::env::var("VP_MEAS_RUN").unwrap_or_default();
        match Self::open_at(Path::new(&root), &run_id, config) {
            Ok(sink) => Some(sink),
            Err(reason) => {
                // An enabled emitter that cannot write must not look like an
                // unmeasured one.
                warn(format_args!("core measurement disabled: {reason}"));
                None
            }
        }
    }

    pub(crate) fn open_at(
        root: &Path,
        run_id: &str,
        config: &impl serde::Serialize,
    ) -> std::result::Result<Arc<Self>, String> {
        let build = option_env!("VP_CORE_BUILD_COMMIT").ok_or("VP_CORE_BUILD_COMMIT missing")?;
        let clock = Clock::new().ok_or("monotonic clock unavailable")?;
        let home = std::env::var("HOME").ok().filter(|value| !value.is_empty());
        // The run id is also the artifact name, so it obeys the same component
        // rule the journal applies to its own paths.
        if !component_name(run_id) || !corr_safe(run_id, home.as_deref()) {
            return Err("VP_MEAS_RUN is not a usable run id".into());
        }
        let mut common = json!({
            "schema": "vp.meas.row.v0", "component": COMPONENT, "run_id": run_id,
            "clock": "monotonic", "pid": std::process::id(), "build": build,
        });
        for (env, key) in [
            ("VP_MEAS_PAIR", "pair_id"),
            ("VP_MEAS_ARM", "arm"),
            ("VP_MEAS_ORDER", "order"),
            ("VP_MEAS_BLOCK", "block"),
        ] {
            if let Ok(value) = std::env::var(env) {
                if corr_safe(&value, home.as_deref()) {
                    common[key] = value.into();
                }
            }
        }
        let config = serde_json::to_vec(config).map_err(|_| "config serialization failed")?;
        let mut argv = Vec::new();
        for arg in std::env::args_os() {
            // Unix arguments cannot contain NUL, so this framing is unambiguous.
            argv.extend_from_slice(arg.as_bytes());
            argv.push(0);
        }
        let name = format!("{run_id}.jsonl");
        let component = root.join(COMPONENT);
        private_component(&component)?;
        let path = component.join(&name);
        let file = OpenOptions::new()
            .append(true)
            .create_new(true)
            .mode(0o600)
            .open(&path)
            .map_err(|error| format!("create stream: {}", error.kind()))?;
        let mut stream = Stream {
            file,
            common,
            seq: 0,
        };
        if let Err(error) = stream.write(
            clock.now(),
            json!({
                "kind": "run_open",
                "config_sha256": sha256_hex(&config),
                "argv_sha256": sha256_hex(&argv),
            }),
        ) {
            // Leave no half-written stream behind for the next attempt.
            let _ = fs::remove_file(&path);
            return Err(format!("write run_open: {}", error.kind()));
        }
        let (sender, receiver) = mpsc::sync_channel(QUEUE_CAPACITY);
        let (done, sealed) = mpsc::channel();
        let dropped = Arc::new(AtomicU64::new(0));
        let worker_dropped = dropped.clone();
        let (seal, closing) = mpsc::sync_channel(1);
        let worker = thread::Builder::new()
            .name("core-measurement".into())
            .spawn(move || {
                let result = stream.drain(receiver, closing, clock, &worker_dropped);
                if let Err(error) = &result {
                    warn(format_args!(
                        "core measurement stream failed: {}",
                        error.kind()
                    ));
                }
                let _ = done.send(result.is_ok());
            });
        if let Err(error) = worker {
            let _ = fs::remove_file(&path);
            return Err(format!("writer thread: {}", error.kind()));
        }
        Ok(Arc::new(Self {
            producer: Mutex::new(Some(Producer {
                rows: sender,
                seal,
                sealed,
            })),
            dropped,
            clock,
            home,
        }))
    }

    pub(crate) fn span(
        &self,
        name: &'static str,
        started: Instant,
        bytes: Option<u64>,
        items: Option<u64>,
        proposal_id: Option<&str>,
    ) {
        let mut fields =
            json!({"kind": "span", "name": name, "dur_ns": started.elapsed().as_nanos() as u64});
        if let Some(bytes) = bytes {
            fields["bytes"] = bytes.into();
        }
        if let Some(items) = items {
            fields["items"] = items.into();
        }
        self.emit(fields, proposal_id);
    }

    pub(crate) fn censored(&self, name: &'static str, censor: Censor, proposal_id: Option<&str>) {
        self.emit(
            json!({"kind": "censored", "name": name, "reason": censor.reason()}),
            proposal_id,
        );
    }

    pub(crate) fn gauge(&self, name: &'static str, value: u64, unit: &'static str) {
        self.emit(
            json!({"kind": "gauge", "name": name, "value": value, "unit": unit}),
            None,
        );
    }

    fn emit(&self, mut fields: Value, proposal_id: Option<&str>) {
        let mut rejected = false;
        if let Some(id) = proposal_id {
            if id.len() <= MAX_CORR_BYTES && corr_safe(id, self.home.as_deref()) {
                fields["corr"] = json!({ "proposal_id": id });
            } else {
                // A rejected join key is a coverage gap the engine must see.
                rejected = true;
            }
        }
        // The timestamp and send share the same critical section, so even
        // concurrent producers enqueue in monotonic timestamp order.
        match self.producer.try_lock() {
            Ok(guard) => {
                let Some(producer) = guard.as_ref() else {
                    return;
                };
                let time = self.clock.now();
                if rejected {
                    self.push(
                        &producer.rows,
                        Row {
                            time,
                            fields: json!({"kind": "censored", "name": "corr.rejected", "reason": "drop"}),
                        },
                    );
                }
                self.push(&producer.rows, Row { time, fields });
            }
            Err(TryLockError::WouldBlock | TryLockError::Poisoned(_)) => {
                self.dropped.fetch_add(1, Relaxed);
            }
        }
    }

    fn push(&self, sender: &mpsc::SyncSender<Row>, row: Row) {
        // A full queue and a dead writer lose the row the same way.
        if let Err(mpsc::TrySendError::Full(_) | mpsc::TrySendError::Disconnected(_)) =
            sender.try_send(row)
        {
            self.dropped.fetch_add(1, Relaxed);
        }
    }

    pub(crate) fn close(&self, status: RunStatus) {
        if self.close_by(status, Instant::now() + SEAL_DEADLINE) == Some(false) {
            warn(format_args!("core measurement: seal not confirmed"));
        }
    }

    fn close_by(&self, status: RunStatus, deadline: Instant) -> Option<bool> {
        let producer = self
            .producer
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner())
            .take()?;
        // The seal has its own slot. Disconnecting the data queue lets the
        // worker finish accepted rows before it consumes the seal.
        let delivered = producer.seal.try_send(Seal { status, deadline }).is_ok();
        drop(producer.rows);
        Some(
            delivered
                && producer
                    .sealed
                    .recv_timeout(deadline.saturating_duration_since(Instant::now()))
                    == Ok(true),
        )
    }
}

// Only this user may enter the component directory: a same-group neighbour
// must not be able to pre-plant or replace evidence the engine later ingests.
fn private_component(path: &Path) -> std::result::Result<(), String> {
    match fs::symlink_metadata(path) {
        Ok(meta) if meta.file_type().is_symlink() || !meta.is_dir() => {
            return Err("component path is not a directory".into());
        }
        Ok(_) => {}
        Err(error) if error.kind() == io::ErrorKind::NotFound => {
            // Recursive creation would follow an existing symlink to a different root.
            for ancestor in path.ancestors().skip(1) {
                match fs::symlink_metadata(ancestor) {
                    Ok(meta) if !meta.file_type().is_symlink() => {}
                    Err(error) if error.kind() == io::ErrorKind::NotFound => {}
                    _ => return Err("component directory is not private".into()),
                }
            }
            fs::DirBuilder::new()
                .recursive(true)
                .mode(0o700)
                .create(path)
                .map_err(|error| format!("create component directory: {}", error.kind()))?;
        }
        Err(error) => return Err(format!("inspect component directory: {}", error.kind())),
    }
    let uid = effective_uid().ok_or("effective uid unavailable")?;
    let mut current = PathBuf::new();
    for part in path.components() {
        current.push(part);
        let meta =
            fs::symlink_metadata(&current).map_err(|_| "component directory is not private")?;
        if meta.file_type().is_symlink() {
            return Err("component directory is not private".into());
        }
    }
    let meta = fs::symlink_metadata(path).map_err(|_| "component directory is not private")?;
    if meta.uid() != uid || meta.mode() & 0o7777 != 0o700 {
        return Err("component directory is not private".into());
    }
    Ok(())
}

// Linux effective uid from /proc, without unsafe FFI or process-wide state.
fn effective_uid() -> Option<u32> {
    fs::read_to_string("/proc/self/status")
        .ok()?
        .lines()
        .find_map(|line| line.strip_prefix("Uid:"))
        .and_then(|line| line.split_whitespace().nth(1))
        .and_then(|value| value.parse().ok())
}

// The journal's component rule, repeated here so the run id names the artifact
// safely without moving any byte of the journal's own evidence.
fn component_name(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= MAX_CORR_BYTES
        && value != "."
        && value != ".."
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || b"._-".contains(&byte))
}

// Keep every emitted value inside the sink_check predicates, so a legal
// request can never make a whole run unsealable.
fn corr_safe(value: &str, home: Option<&str>) -> bool {
    !value.is_empty()
        && value.len() <= MAX_CORR_BYTES
        // A separator is the only way a private path reaches a row.
        && !value.contains('/')
        && !value.contains('\\')
        && !value.bytes().any(|byte| byte < 0x20 || byte == 0x7f)
        && !home.is_some_and(|home| !home.is_empty() && value.contains(home))
        && !key_like(value)
}

fn key_like(value: &str) -> bool {
    if key_prefix(value) {
        return true;
    }
    // URL-safe segments, then explicitly marked standard Base64.
    scan_tokens(value, url_safe, b"-_", true) || scan_tokens(value, standard_safe, b"/", false)
}

fn scan_tokens(value: &str, safe: fn(u8) -> bool, separators: &[u8], mixed_case: bool) -> bool {
    let bytes = value.as_bytes();
    let mut index = 0;
    while index < bytes.len() {
        if !safe(bytes[index]) {
            index += 1;
            continue;
        }
        let start = index;
        while index < bytes.len() && safe(bytes[index]) {
            index += 1;
        }
        let mut end = index;
        while end < bytes.len() && bytes[end] == b'=' && end - index < 2 {
            end += 1;
        }
        let token = &bytes[start..end];
        let flagged = if mixed_case {
            if token.len() < MIN_KEY_TOKEN {
                false
            } else if token.ends_with(b"=") {
                aligned_suffix(token, separators, token.len() - 1)
            } else {
                token.iter().any(u8::is_ascii_uppercase)
                    && token.iter().any(u8::is_ascii_lowercase)
                    && token.iter().any(u8::is_ascii_digit)
            }
        } else {
            match token
                .iter()
                .rposition(|byte| *byte == b'+' || *byte == b'=')
            {
                Some(marker) => aligned_suffix(token, separators, marker),
                None => false,
            }
        };
        if flagged {
            return true;
        }
        index = end;
    }
    false
}

fn url_safe(byte: u8) -> bool {
    byte.is_ascii_alphanumeric() || byte == b'-' || byte == b'_'
}

fn standard_safe(byte: u8) -> bool {
    byte.is_ascii_alphanumeric() || byte == b'+' || byte == b'/'
}

// Only the aligned starts that leave room for the minimum token, retaining
// the Base64 marker, are considered.
fn aligned_suffix(token: &[u8], separators: &[u8], last_marker: usize) -> bool {
    let Some(room) = token.len().checked_sub(MIN_KEY_TOKEN) else {
        return false;
    };
    let last_start = room.min(last_marker);
    let mut start = token.len() % 4;
    while start <= last_start {
        if start == 0 || separators.contains(&token[start - 1]) {
            return true;
        }
        start += 4;
    }
    false
}

fn key_prefix(value: &str) -> bool {
    let bytes = value.as_bytes();
    ["sk-", "AKIA", "ghp_"].iter().any(|prefix| {
        bytes.windows(prefix.len()).enumerate().any(|(at, window)| {
            window == prefix.as_bytes() && (at == 0 || !bytes[at - 1].is_ascii_alphanumeric())
        })
    })
}

struct Stream {
    file: File,
    common: Value,
    seq: u64,
}

impl Stream {
    fn write(&mut self, time: u64, fields: Value) -> io::Result<()> {
        let mut row = self.common.clone();
        let map = row
            .as_object_mut()
            .expect("common row fields are an object");
        map.extend(
            fields
                .as_object()
                .expect("event fields are an object")
                .clone(),
        );
        row["seq"] = self.seq.into();
        row["t_mono_ns"] = time.into();
        let mut line = serde_json::to_vec(&row)?;
        line.push(b'\n');
        if self.file.write(&line)? != line.len() {
            return Err(io::Error::from(io::ErrorKind::WriteZero));
        }
        self.seq += 1;
        Ok(())
    }

    fn drain(
        &mut self,
        receiver: mpsc::Receiver<Row>,
        closing: mpsc::Receiver<Seal>,
        clock: Clock,
        dropped: &AtomicU64,
    ) -> io::Result<()> {
        for Row { time, fields } in receiver {
            if let Err(error) = self.write(time, fields) {
                // A short write may have left a partial line. Leave that
                // stream unsealed rather than appending another JSON object.
                if error.kind() != io::ErrorKind::WriteZero {
                    let _ = self.seal_failed(clock, dropped);
                }
                return Err(error);
            }
        }
        match closing.try_recv() {
            Ok(seal) if Instant::now() < seal.deadline => {
                self.seal(clock.now(), seal.status, dropped)
            }
            _ => {
                // The closer gave up or the deadline passed. A late seal is a
                // timeout, not a lost row: every queued row already reached
                // the file.
                let time = clock.now();
                self.write(
                    time,
                    json!({"kind": "censored", "name": "sink.seal", "reason": "timeout"}),
                )?;
                self.seal(time, RunStatus::Error, dropped)?;
                Err(io::Error::from(io::ErrorKind::TimedOut))
            }
        }
    }

    // The seal is one place: drops are censored, counted, and fsynced.
    fn seal(&mut self, time: u64, status: RunStatus, dropped: &AtomicU64) -> io::Result<()> {
        let lost = dropped.load(Relaxed);
        if lost != 0 {
            self.write(
                time,
                json!({"kind": "censored", "name": "sink.queue", "reason": "backpressure"}),
            )?;
        }
        self.write(
            time,
            json!({"kind": "counter", "name": "sink.dropped", "value": lost}),
        )?;
        let rows = self.seq + 1;
        self.write(
            time,
            json!({"kind": "run_close", "status": status.text(), "rows": rows}),
        )?;
        self.file.sync_all()
    }

    fn seal_failed(&mut self, clock: Clock, dropped: &AtomicU64) -> io::Result<()> {
        let time = clock.now();
        self.write(
            time,
            json!({"kind": "censored", "name": "sink.write", "reason": "drop"}),
        )?;
        self.seal(time, RunStatus::Error, dropped)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{BufRead, BufReader};
    use std::path::PathBuf;

    struct TempRoot(PathBuf);

    impl TempRoot {
        fn new() -> Self {
            static NEXT: AtomicU64 = AtomicU64::new(0);
            let path = std::env::temp_dir().join(format!(
                "vp-core-measurement-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Relaxed)
            ));
            fs::create_dir(&path).unwrap();
            Self(path)
        }
    }

    impl Drop for TempRoot {
        fn drop(&mut self) {
            fs::remove_dir_all(&self.0).unwrap();
        }
    }

    fn test_sink(
        capacity: usize,
    ) -> (
        Sink,
        mpsc::Receiver<Row>,
        mpsc::Receiver<Seal>,
        mpsc::Sender<bool>,
    ) {
        let (rows, receiver) = mpsc::sync_channel(capacity);
        let (seal, closing) = mpsc::sync_channel(1);
        let (done, sealed) = mpsc::channel();
        (
            Sink {
                producer: Mutex::new(Some(Producer { rows, seal, sealed })),
                dropped: Arc::new(AtomicU64::new(0)),
                clock: Clock::new().unwrap(),
                home: Some("/root".into()),
            },
            receiver,
            closing,
            done,
        )
    }

    fn rows(reader: impl std::io::Read) -> Vec<Value> {
        BufReader::new(reader)
            .lines()
            .map(|line| serde_json::from_str(&line.unwrap()).unwrap())
            .collect()
    }

    #[test]
    fn a_full_queue_censors_loss_and_closes_a_gapless_stream() {
        let root = TempRoot::new();
        let path = root.0.join("stream.jsonl");
        let file = OpenOptions::new()
            .append(true)
            .create_new(true)
            .read(true)
            .mode(0o600)
            .open(&path)
            .unwrap();
        let reader = File::open(&path);
        let mut stream = Stream {
            file,
            common: json!({"component": COMPONENT}),
            seq: 0,
        };
        let (sink, receiver, closing, done) = test_sink(3);
        let clock = sink.clock;
        stream
            .write(clock.now(), json!({"kind": "run_open"}))
            .unwrap();
        sink.span(
            "proposal.admitted",
            Instant::now(),
            None,
            None,
            Some("proposal-a"),
        );
        sink.censored(
            "proposal.wait_verify",
            Censor::Timeout,
            Some("/root/private"),
        );
        sink.gauge("should_be_dropped", 2, "items");
        let dropped = sink.dropped.clone();
        let worker = thread::spawn(move || {
            stream.drain(receiver, closing, clock, &dropped).unwrap();
            done.send(true).unwrap();
        });
        assert_eq!(
            sink.close_by(RunStatus::Ok, Instant::now() + SEAL_DEADLINE),
            Some(true)
        );
        worker.join().unwrap();
        sink.close(RunStatus::Error);

        let rows = rows(reader.unwrap());
        assert_eq!(rows.len(), 7);
        assert_eq!(rows[1]["corr"], json!({"proposal_id": "proposal-a"}));
        assert!(rows[2].get("corr").is_none());
        assert_eq!(rows[2]["name"], "corr.rejected");
        assert_eq!(rows[2]["reason"], "drop");
        assert_eq!(rows[3]["reason"], "timeout");
        assert_eq!(rows[4]["name"], "sink.queue");
        assert_eq!(rows[4]["reason"], "backpressure");
        assert_eq!(rows[5]["name"], "sink.dropped");
        assert_eq!(rows[5]["value"], 1);
        assert_eq!(rows[6]["status"], "ok");
        assert_eq!(rows[6]["rows"], rows.len());
        for (seq, row) in rows.iter().enumerate() {
            assert_eq!(row["seq"], seq);
        }
        assert!(rows.windows(2).all(|pair| {
            pair[0]["t_mono_ns"].as_u64().unwrap() <= pair[1]["t_mono_ns"].as_u64().unwrap()
        }));
    }

    #[test]
    fn corr_uses_the_checker_token_rule() {
        // Values sink_check.has_key_like_value rejects must never be copied.
        for rejected in [
            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa=",
            "A1zzzzzzzzzzzzzzzzzzzzzzzzzzzz===",
            "AbcAbcAbcAbcAbcAbcAbcAbcAbcAbcAbc1",
            "sk-live-0000",
            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa+",
            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaa+=",
            "path/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa+",
            "x/AKIA-placeholder",
            "x-ghp_placeholder",
            "/root/.config/vp-profile",
            "/root/.aws/credentials",
            "a/b",
            "x\\y",
            "x\ty",
            "0123456789012345678901234567890123456789012345678901234567890123456789012345678901234567890123456789012345678901234567890123456789",
        ] {
            assert!(!corr_safe(rejected, None), "{rejected}");
        }
        for accepted in [
            "proposal-a",
            "core-socket",
            "550e8400-e29b-41d4-a716-446655440000",
            "desk-run-1",
            "task-pair-a",
            "mask-abc",
            "xsk-abc",
            "xAKIA-placeholder",
            "xghp_placeholder",
            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaa=",
            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa+=",
            "AGENT-ABC-123-456-789-012-345-678",
        ] {
            assert!(corr_safe(accepted, None), "{accepted}");
        }
        assert!(!corr_safe("", None));
        assert!(!corr_safe("/home/admin/run", None));
    }

    #[test]
    fn the_component_directory_must_be_private_to_this_user() {
        use std::os::unix::fs::PermissionsExt;

        let root = TempRoot::new();
        let component = root.0.join(COMPONENT);
        fs::create_dir(&component).unwrap();
        fs::set_permissions(&component, fs::Permissions::from_mode(0o755)).unwrap();
        assert_eq!(
            Sink::open_at(&root.0, "desk-run-1", &json!({}))
                .err()
                .as_deref(),
            Some("component directory is not private")
        );
        fs::set_permissions(&component, fs::Permissions::from_mode(0o700)).unwrap();
        let sink = Sink::open_at(&root.0, "desk-run-1", &json!({})).unwrap();
        sink.close(RunStatus::Ok);
        assert!(component.join("desk-run-1.jsonl").is_file());
    }

    #[test]
    fn a_linked_component_directory_never_receives_the_stream() {
        let root = TempRoot::new();
        let elsewhere = TempRoot::new();
        std::os::unix::fs::symlink(&elsewhere.0, root.0.join(COMPONENT)).unwrap();
        assert_eq!(
            Sink::open_at(&root.0, "desk-run-1", &json!({}))
                .err()
                .as_deref(),
            Some("component path is not a directory")
        );
        assert!(fs::read_dir(&elsewhere.0).unwrap().next().is_none());

        let linked_root = root.0.join("linked-root");
        std::os::unix::fs::symlink(&elsewhere.0, &linked_root).unwrap();
        assert_eq!(
            Sink::open_at(&linked_root, "desk-run-1", &json!({}))
                .err()
                .as_deref(),
            Some("component directory is not private")
        );
        assert!(fs::read_dir(&elsewhere.0).unwrap().next().is_none());
    }

    #[test]
    fn an_enabled_stream_seals_run_open_first_and_run_close_last() {
        let root = TempRoot::new();
        let run_id = "desk-run-1";
        let config = json!({"session_id": "s"});
        let sink = Sink::open_at(&root.0, run_id, &config).unwrap();
        let path = root.0.join(COMPONENT).join("desk-run-1.jsonl");
        let opened = fs::read(&path).unwrap();
        assert!(Sink::open_at(&root.0, run_id, &json!({})).is_err());
        assert_eq!(fs::read(&path).unwrap(), opened);
        sink.span(
            "envelope.route",
            Instant::now(),
            None,
            Some(2),
            Some("desk-proposal-a"),
        );
        sink.span(
            "envelope.route",
            Instant::now(),
            None,
            None,
            Some("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa="),
        );
        let emitter = sink.clone();
        emitter.gauge("last_before_close", 1, "items");
        sink.close(RunStatus::Ok);
        let raw = fs::read(&path).unwrap();
        emitter.gauge("after_close", 1, "items");
        assert_eq!(fs::read(&path).unwrap(), raw);
        let rows = rows(raw.as_slice());
        assert_eq!(rows[0]["kind"], "run_open");
        assert_eq!(
            rows[0]["config_sha256"],
            sha256_hex(&serde_json::to_vec(&config).unwrap())
        );
        let argv_hash = rows[0]["argv_sha256"].as_str().unwrap();
        assert_eq!(argv_hash.len(), 64);
        assert!(argv_hash.bytes().all(|byte| byte.is_ascii_hexdigit()));
        assert_eq!(rows[1]["corr"], json!({"proposal_id": "desk-proposal-a"}));
        assert_eq!(rows[2]["name"], "corr.rejected");
        assert_eq!(rows[2]["reason"], "drop");
        assert!(rows[3].get("corr").is_none());
        assert_eq!(rows[4]["name"], "last_before_close");
        let last = rows.last().unwrap();
        assert_eq!(last["kind"], "run_close");
        assert_eq!(last["status"], "ok");
        assert_eq!(last["rows"], rows.len());
        let mut canonical = Vec::new();
        let mut previous = 0;
        for (seq, row) in rows.into_iter().enumerate() {
            assert_eq!(row["schema"], "vp.meas.row.v0");
            assert_eq!(row["component"], COMPONENT);
            assert_eq!(row["run_id"], run_id);
            assert_eq!(row["clock"], "monotonic");
            assert_eq!(row["pid"], std::process::id());
            assert_eq!(row["build"], env!("VP_CORE_BUILD_COMMIT"));
            assert_eq!(row["seq"], seq);
            let now = row["t_mono_ns"].as_u64().unwrap();
            assert!(now >= previous);
            previous = now;
            serde_json::to_writer(&mut canonical, &row).unwrap();
            canonical.push(b'\n');
        }
        assert_eq!(raw, canonical);
    }

    #[test]
    fn an_invalid_id_or_unusable_root_produces_no_stream() {
        let root = TempRoot::new();
        let config = json!({});
        for id in [
            ".",
            "..",
            "",
            "a/b",
            "x\ty",
            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa=",
            "0123456789012345678901234567890123456789012345678901234567890123456789012345678901234567890123456789012345678901234567890123456789",
        ] {
            assert_eq!(
                Sink::open_at(&root.0, id, &config).err().as_deref(),
                Some("VP_MEAS_RUN is not a usable run id")
            );
        }
        assert!(fs::read_dir(&root.0).unwrap().next().is_none());
        let file = root.0.join("not-a-directory");
        fs::write(&file, b"preserve").unwrap();
        assert!(Sink::open_at(&file, "desk-run-1", &config).is_err());
        assert_eq!(fs::read(&file).unwrap(), b"preserve");
    }

    #[test]
    fn a_dead_or_poisoned_writer_counts_lost_rows() {
        let (sink, receiver, _, _) = test_sink(1);
        drop(receiver);
        sink.gauge("disconnected", 1, "items");
        assert_eq!(sink.dropped.load(Relaxed), 1);
        assert!(std::panic::catch_unwind(|| {
            let _guard = sink.producer.lock().unwrap();
            panic!("poison the producer for the negative control");
        })
        .is_err());
        sink.gauge("poisoned", 1, "items");
        assert_eq!(sink.dropped.load(Relaxed), 2);
    }

    #[test]
    fn a_parked_writer_cannot_hold_close_and_late_drain_seals_as_error() {
        for full in [false, true] {
            let (sink, receiver, closing, done) = test_sink(1);
            let root = TempRoot::new();
            let path = root.0.join("stream.jsonl");
            let mut stream = Stream {
                file: OpenOptions::new()
                    .append(true)
                    .create_new(true)
                    .open(&path)
                    .unwrap(),
                common: json!({"component": COMPONENT}),
                seq: 0,
            };
            stream
                .write(sink.clock.now(), json!({"kind": "run_open"}))
                .unwrap();
            if full {
                sink.gauge("accepted", 1, "items");
            }
            // Park the consumer by keeping its channels unread through the
            // deadline. The close path has to return before we let it drain.
            let deadline = Instant::now() + Duration::from_millis(20);
            assert_eq!(sink.close_by(RunStatus::Ok, deadline), Some(false));
            assert_eq!(sink.close_by(RunStatus::Ok, deadline), None);
            assert_eq!(
                stream
                    .drain(receiver, closing, sink.clock, &sink.dropped)
                    .unwrap_err()
                    .kind(),
                io::ErrorKind::TimedOut
            );
            drop(done);
            let rows = rows(File::open(&path).unwrap());
            assert_eq!(rows[1 + usize::from(full)]["name"], "sink.seal");
            assert_eq!(rows[1 + usize::from(full)]["reason"], "timeout");
            assert_eq!(rows.last().unwrap()["kind"], "run_close");
            assert_eq!(rows.last().unwrap()["status"], "error");
        }
    }

    #[test]
    fn a_writer_drain_error_reports_failure_when_stderr_cannot_write() {
        use std::process::{Command, Stdio};

        const CHILD: &str = "VP_CORE_TEST_UNWRITABLE_STDERR";
        const TEST: &str =
            "measurement::tests::a_writer_drain_error_reports_failure_when_stderr_cannot_write";
        if std::env::var_os(CHILD).is_none() {
            // Give only the child an unwritable stderr and disable libtest's
            // capture so the writer's diagnostic hits the actual descriptor.
            let stderr = OpenOptions::new().write(true).open("/dev/full").unwrap();
            let output = Command::new(std::env::current_exe().unwrap())
                .args(["--exact", TEST, "--nocapture"])
                .env(CHILD, "1")
                .stderr(Stdio::from(stderr))
                .output()
                .unwrap();
            let stdout = String::from_utf8_lossy(&output.stdout);
            assert!(
                output.status.success() && stdout.contains(&format!("test {TEST} ... ok")),
                "{stdout}"
            );
            return;
        }

        let root = TempRoot::new();
        let sink = Sink::open_at(&root.0, "desk-drain-error", &json!({})).unwrap();
        let Producer {
            rows: sender,
            seal,
            sealed,
        } = sink.producer.lock().unwrap().take().unwrap();
        // Disconnect the row queue without a seal request to exercise the
        // production worker's late-drain error and its completion channel.
        drop(sender);
        let result = sealed.recv_timeout(SEAL_DEADLINE);
        drop(seal);
        assert_eq!(result, Ok(false));
        let path = root.0.join(COMPONENT).join("desk-drain-error.jsonl");
        let rows = rows(File::open(path).unwrap());
        assert!(rows
            .iter()
            .any(|row| row["name"] == "sink.seal" && row["reason"] == "timeout"));
        assert_eq!(rows.last().unwrap()["status"], "error");
    }

    #[test]
    fn an_unset_opt_in_opens_nothing() {
        // The acceptance harness runs this binary with the sink enabled.
        if std::env::var_os("VP_MEAS_DIR").is_some() {
            return;
        }
        assert!(Sink::open(&json!({})).is_none());
    }
}
