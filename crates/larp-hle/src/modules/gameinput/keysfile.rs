//! Synthetic input from a keys file a harness appends to
//! (`LARP_KEYS_FILE`, alias `VICTORY_KEYS_FILE`; the `LARP_*` name wins
//! when both are set), for runs nobody plays. One line a tap:
//!
//! ```text
//! <KEY> <duration_s> <delay_s>
//! ```
//!
//! e.g. `Enter 0.200 0.000`, `J 0.150 0.000` then `L 0.150 0.150` (a
//! right-stick flick left, then right). A line takes effect at the poll
//! that first reads it, plus its delay, for its duration: `Enter` is a
//! keyboard Enter press, `J` and `L` deflect the virtual pad's right
//! stick left and right (the taps register as player activity). Any other
//! key is warned about once and skipped; a bad line likewise.
//!
//! The file is tailed from its end at startup — only bytes appended
//! since are read, lines from an earlier run are not replayed — and a
//! line split across appends is waited for. [`Consumer::tick`] runs once
//! per poll inside `State::poll`, under the state lock, like the rest of
//! the poll; nothing here is held across a title call. Unset, the
//! consumer does not exist and input is as before.

use std::collections::HashSet;
use std::fmt;
use std::io::{Read, Seek, SeekFrom};
use std::path::PathBuf;
use std::time::Duration;

/// The most bytes read from the file in one tick; what is left of a
/// burst waits for the next poll (8 ms later).
const CHUNK: u64 = 64 * 1024;

/// One tap a keys-file line asks for.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Synthetic {
    /// A keyboard Enter press.
    Enter,
    /// The virtual pad's right stick, left.
    RightStickLeft,
    /// The virtual pad's right stick, right.
    RightStickRight,
}

/// A keys-file line parsed: what, for how long, after what delay.
#[derive(Clone, Copy, Debug, PartialEq)]
pub(super) struct Parsed {
    input: Synthetic,
    duration: Duration,
    delay: Duration,
}

/// Why a keys-file line is not a tap.
#[derive(Clone, Debug, PartialEq, Eq)]
pub(super) enum ParseError {
    /// A key name with no tap (warned about once per name).
    UnknownKey(String),
    /// Not `<KEY> <duration_s> <delay_s>` with two finite, non-negative times.
    Malformed(String),
}

impl fmt::Display for ParseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ParseError::UnknownKey(key) => write!(f, "unknown key `{key}`"),
            ParseError::Malformed(line) => write!(f, "`{line}` is no keys-file line"),
        }
    }
}

/// One keys-file line (`<KEY> <duration_s> <delay_s>`, any case for the
/// key) as a tap, or why it is none.
pub(super) fn parse_line(line: &str) -> Result<Parsed, ParseError> {
    let line = line.trim().trim_start_matches('\u{FEFF}').trim();
    let mut words = line.split_whitespace();
    let Some(key) = words.next() else {
        return Err(ParseError::Malformed(line.to_owned()));
    };
    let input = if key.eq_ignore_ascii_case("enter") {
        Synthetic::Enter
    } else if key.eq_ignore_ascii_case("j") {
        Synthetic::RightStickLeft
    } else if key.eq_ignore_ascii_case("l") {
        Synthetic::RightStickRight
    } else {
        return Err(ParseError::UnknownKey(key.to_owned()));
    };
    // Times whose microseconds would overflow u64 saturate `window_for`
    // to a never-ending tap; refuse them here instead.
    let seconds = |word: &str| {
        word.parse::<f64>()
            .ok()
            .filter(|v| v.is_finite() && *v >= 0.0 && *v <= MAX_TAP_SECONDS)
            .and_then(|v| Duration::try_from_secs_f64(v).ok())
    };
    let (Some(duration), Some(delay)) =
        (words.next().and_then(seconds), words.next().and_then(seconds))
    else {
        return Err(ParseError::Malformed(line.to_owned()));
    };
    if words.next().is_some() {
        return Err(ParseError::Malformed(line.to_owned()));
    }
    Ok(Parsed { input, duration, delay })
}

/// The largest tap time (seconds) whose microseconds fit in u64.
const MAX_TAP_SECONDS: f64 = 18_446_744_073_709.0;

/// Pending windows kept at once; beyond this the newest is dropped.
const MAX_WINDOWS: usize = 1024;

/// A line longer than this (bytes, no newline) is not a tap.
const MAX_LINE: usize = 4096;

/// A tap's window on the poll clock ([`super::now`], microseconds):
/// active from `start` until `end`, not at `end`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Window {
    input: Synthetic,
    start: u64,
    end: u64,
}

/// `parsed` appended at `appended_at` (poll-clock microseconds): its
/// window is `[appended_at + delay, + duration)`.
pub(super) fn window_for(parsed: Parsed, appended_at: u64) -> Window {
    let micros = |d: Duration| u64::try_from(d.as_micros()).unwrap_or(u64::MAX);
    let start = appended_at.saturating_add(micros(parsed.delay));
    Window {
        input: parsed.input,
        start,
        end: start.saturating_add(micros(parsed.duration)),
    }
}

impl Window {
    fn active(&self, now: u64) -> bool {
        self.start <= now && now < self.end
    }
}

/// The keys file being tailed, and the taps read from it so far.
pub(super) struct Consumer {
    path: PathBuf,
    /// Bytes already read: only appends past here are looked at.
    offset: u64,
    /// A line's start, for the part of it not terminated yet.
    partial: Vec<u8>,
    /// Taps read and not yet over, in the order they were appended.
    windows: Vec<Window>,
    /// The `now` of the previous tick, to freeze windows across blocked polls.
    last_tick: Option<u64>,
    /// Microseconds spent blocked so far: windows live on
    /// `now - paused_us`, so the consumer clock pauses while held.
    paused_us: u64,
    /// A cached handle at the consumed offset, opened lazily; reads are
    /// plain cursor reads, not open/seek per poll.
    file: Option<std::fs::File>,
    /// Creation time of the file `file` reads, for replacement checks.
    created: Option<std::time::SystemTime>,
    /// Unknown key names already warned about (once each).
    warned: HashSet<String>,
}

/// The consumer `LARP_KEYS_FILE` (else its alias `VICTORY_KEYS_FILE`)
/// names; `None`, and no tailing, when neither names a file.
pub(super) fn from_env() -> Option<Consumer> {
    let path = larp_core::config::env_path("LARP_KEYS_FILE")
        .or_else(|| larp_core::config::env_path("VICTORY_KEYS_FILE"))?;
    // Snapshot first, log after: the log line is the point a harness
    // synchronizes appends on, so nothing appended after it may be
    // skipped as history.
    let consumer = Consumer::new(path);
    tracing::info!(
        path = %consumer.path.display(),
        "input keys file: tailing appended lines for synthetic input"
    );
    Some(consumer)
}

impl Consumer {
    /// A consumer at the end of whatever `path` holds now (nothing, when
    /// it cannot be read yet): lines written before it are history.
    fn new(path: PathBuf) -> Consumer {
        let offset = std::fs::metadata(&path).map_or(0, |m| m.len());
        let mut consumer = Consumer {
            path,
            offset,
            partial: Vec::new(),
            windows: Vec::new(),
            last_tick: None,
            paused_us: 0,
            file: None,
            created: None,
            warned: HashSet::new(),
        };
        consumer.open_file();
        consumer
    }

    /// Reads what was appended since the last tick (at most [`CHUNK`]
    /// bytes) and schedules each complete line at `now` plus its delay.
    /// A missing or unreadable file is a no-op; a file shrunk under the
    /// offset (recreated) starts over from its beginning.
    ///
    /// While input is blocked (`blocked`, e.g. pipeline prewarm holding
    /// input on the title screen), the consumer clock pauses: windows
    /// are evaluated at `now - paused_us`, so a tap held through a long
    /// cold-cache prewarm still fires for its full duration at the
    /// first unblocked poll rather than vanishing. File taps are
    /// scheduled commands from a harness, so they queue; physical keys
    /// keep their expire-while-blocked semantics in `State::poll`.
    pub(super) fn tick(&mut self, now: u64, blocked: bool) {
        if blocked {
            if let Some(last) = self.last_tick {
                self.paused_us =
                    self.paused_us.saturating_add(now.saturating_sub(last));
            }
        }
        self.last_tick = Some(now);
        let effective = self.effective(now);
        self.windows.retain(|w| w.end > effective);
        // One metadata syscall per poll (8 ms) is the price of catching
        // recreation/truncation promptly; the cadence optimization this
        // replaced let a rewritten prefix be skipped for up to a second.
        self.recheck_identity();
        if self.file.is_none() {
            self.open_file();
        }
        let mut chunk = Vec::new();
        let read_failed = match &mut self.file {
            Some(file) => file.take(CHUNK).read_to_end(&mut chunk).is_err(),
            None => true,
        };
        if read_failed {
            // The handle's cursor advanced even on error; reopening
            // resyncs it to the consumed offset instead of losing bytes.
            self.file = None;
            self.open_file();
            return;
        }
        if chunk.is_empty() {
            return;
        }
        self.offset += chunk.len() as u64;
        self.partial.extend_from_slice(&chunk);
        self.drain_lines(effective);
    }

    /// `now` on the consumer's clock, which pauses while input is blocked.
    fn effective(&self, now: u64) -> u64 {
        now.saturating_sub(self.paused_us)
    }

    /// Opens (or reopens) the file at the consumed offset, remembering
    /// its creation time for replacement detection.
    fn open_file(&mut self) {
        let Ok(mut file) = std::fs::File::open(&self.path) else { return };
        if file.seek(SeekFrom::Start(self.offset)).is_err() {
            return;
        }
        self.created = file.metadata().and_then(|m| m.created()).ok();
        self.file = Some(file);
    }

    /// A recreated or truncated file starts over (offset, partial line,
    /// and pending taps from the old incarnation are all discarded); a
    /// merely missing file keeps the handle.
    fn recheck_identity(&mut self) {
        let Ok(meta) = std::fs::metadata(&self.path) else { return };
        let replaced = match (self.created, meta.created()) {
            (Some(was), Ok(now)) => was != now,
            _ => false,
        };
        if replaced || meta.len() < self.offset {
            self.file = None;
            self.offset = 0;
            self.partial.clear();
            self.windows.clear();
            self.open_file();
        }
    }

    /// Schedules every complete line in `partial` at `effective` plus
    /// its delay, then keeps the unterminated rest. A line past
    /// [`MAX_LINE`] is not a tap: it is discarded once, through its
    /// newline when one is already buffered.
    fn drain_lines(&mut self, effective: u64) {
        // Measure the first line, not the whole buffer: a burst of short
        // complete lines totaling past the cap must not lose its head.
        let first_len = self
            .partial
            .iter()
            .position(|b| *b == b'\n')
            .unwrap_or(self.partial.len());
        if first_len > MAX_LINE {
            if first_len < self.partial.len() {
                self.partial.drain(..=first_len);
            } else {
                self.partial.clear();
            }
            self.warn_once("oversized line discarded");
        }
        let mut start = 0;
        while let Some(nl) = self.partial[start..].iter().position(|b| *b == b'\n') {
            let end = start + nl;
            // Owned: `line` needs `&mut self` while the Cow would borrow `partial`.
            let line = String::from_utf8_lossy(&self.partial[start..end]).into_owned();
            start = end + 1;
            self.line(&line, effective);
        }
        self.partial.drain(..start);
    }

    /// Claims the right to warn about `key` once: true the first time a
    /// key is seen, until the set fills (64 entries), after which only
    /// the one generic overflow warning ever claims. Bounds the set (and
    /// the log) under a malformed-line flood.
    fn claim_warn(&mut self, key: &str) -> bool {
        if self.warned.len() >= 64 {
            return self.warned.insert("warnings suppressed".to_owned());
        }
        self.warned.insert(key.to_owned())
    }

    fn warn_once(&mut self, key: &str) {
        if self.claim_warn(key) {
            tracing::warn!(path = %self.path.display(), "input keys file: {key}");
        }
    }

    /// One complete line: schedules its tap, or warns (an unknown key
    /// once per name) and skips it. Blank lines are nothing.
    fn line(&mut self, raw: &str, now: u64) {
        if raw.trim().trim_start_matches('\u{FEFF}').trim().is_empty() {
            return;
        }
        match parse_line(raw) {
            Ok(parsed) => {
                if parsed.duration.is_zero() {
                    if self.claim_warn("zero-duration tap") {
                        tracing::warn!(
                            path = %self.path.display(),
                            "input keys file: zero-duration tap never fires, line skipped"
                        );
                    }
                    return;
                }
                if self.windows.len() >= MAX_WINDOWS {
                    self.warn_once("too many pending taps, newest dropped");
                    return;
                }
                self.windows.push(window_for(parsed, now));
            }
            Err(ParseError::UnknownKey(key)) => {
                if self.claim_warn(&key) {
                    tracing::warn!(
                        key = %key,
                        path = %self.path.display(),
                        "input keys file: unknown key, line skipped"
                    );
                }
            }
            Err(e @ ParseError::Malformed(_)) => {
                let head: String = raw.chars().take(64).collect();
                if self.claim_warn(&format!("malformed:{head}")) {
                    tracing::warn!(path = %self.path.display(), "input keys file: {e}, line skipped");
                }
            }
        }
    }

    /// An Enter tap is in its window at `now` (consumer clock).
    pub(super) fn enter_active(&self, now: u64) -> bool {
        let now = self.effective(now);
        self.windows
            .iter()
            .any(|w| w.input == Synthetic::Enter && w.active(now))
    }

    /// The virtual pad's right-stick x at `now` (consumer clock) from
    /// the taps: the most recently appended one in its window decides
    /// (a J then a delayed L flicks left, then right); 0 with none.
    pub(super) fn right_stick(&self, now: u64) -> f32 {
        let now = self.effective(now);
        for window in self.windows.iter().rev() {
            if !window.active(now) {
                continue;
            }
            match window.input {
                Synthetic::RightStickLeft => return -1.0,
                Synthetic::RightStickRight => return 1.0,
                Synthetic::Enter => {}
            }
        }
        0.0
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write as _;

    #[test]
    fn a_keys_file_line_parses_to_its_tap_window_times() {
        assert_eq!(
            parse_line("Enter 0.200 0.000"),
            Ok(Parsed {
                input: Synthetic::Enter,
                duration: Duration::from_millis(200),
                delay: Duration::ZERO,
            })
        );
        assert_eq!(
            parse_line("J 0.150 0.000"),
            Ok(Parsed {
                input: Synthetic::RightStickLeft,
                duration: Duration::from_millis(150),
                delay: Duration::ZERO,
            })
        );
        assert_eq!(
            parse_line("L 0.150 0.150"),
            Ok(Parsed {
                input: Synthetic::RightStickRight,
                duration: Duration::from_millis(150),
                delay: Duration::from_millis(150),
            })
        );
        // Any case, surrounding spaces and a byte order mark go.
        assert_eq!(
            parse_line("  enter 0.2 0 ").map(|p| p.input),
            Ok(Synthetic::Enter)
        );
        assert_eq!(
            parse_line("\u{FEFF}l 0.150 0.150").map(|p| p.input),
            Ok(Synthetic::RightStickRight)
        );
    }

    #[test]
    fn a_keys_file_line_that_is_no_tap_is_refused_by_name() {
        assert_eq!(
            parse_line("Q 0.150 0.000"),
            Err(ParseError::UnknownKey("Q".to_owned()))
        );
        assert!(matches!(parse_line("Space 0.150 0.000"), Err(ParseError::UnknownKey(_))));
        for bad in [
            "",
            "Enter",
            "Enter 0.200",
            "Enter 0.200 0.000 0.000",
            "Enter soon 0.000",
            "Enter -0.200 0.000",
            "Enter 0.200 -0.100",
            "Enter NaN 0.000",
            "Enter inf 0.000",
        ] {
            assert!(parse_line(bad).is_err(), "{bad:?} is refused");
        }
    }

    /// The window is `[appended + delay, + duration)`: on at its start,
    /// off at its end, and a zero duration is never on.
    #[test]
    fn a_tap_window_runs_from_its_delay_for_its_duration() {
        let parsed = parse_line("L 0.150 0.150").unwrap();
        let window = window_for(parsed, 1_000_000);
        assert_eq!((window.start, window.end), (1_150_000, 1_300_000));
        assert!(!window.active(1_149_999));
        assert!(window.active(1_150_000));
        assert!(window.active(1_299_999));
        assert!(!window.active(1_300_000));

        let instant = window_for(parse_line("Enter 0.000 0.000").unwrap(), 5);
        assert!(!instant.active(5));
    }

    /// A folder of this test's own under the system's temporary folder.
    fn scratch(name: &str) -> PathBuf {
        let unique = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir = std::env::temp_dir()
            .join(format!("larp-keysfile-{name}-{}-{unique}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn append(path: &PathBuf, text: &str) {
        let mut file = std::fs::OpenOptions::new()
            .append(true)
            .create(true)
            .open(path)
            .unwrap();
        file.write_all(text.as_bytes()).unwrap();
    }

    /// Only what is appended after the consumer starts is scheduled, at
    /// the poll that reads it; a line split across appends waits for its
    /// rest, and a bad line in between stops nothing.
    #[test]
    fn only_appended_lines_are_scheduled_from_the_poll_that_reads_them() {
        let root = scratch("tail");
        let path = root.join("keys.txt");
        std::fs::write(&path, "J 0.150 0.000\n").unwrap();
        let mut consumer = Consumer::new(path.clone());
        consumer.tick(1_000_000, false);
        assert_eq!(consumer.right_stick(1_000_000), 0.0, "history is not replayed");

        append(&path, "Enter 0.200 0.000\nL 0.150 0.150");
        consumer.tick(2_000_000, false);
        assert!(consumer.enter_active(2_000_000));
        assert!(consumer.enter_active(2_199_999));
        assert!(!consumer.enter_active(2_200_000));
        assert_eq!(consumer.right_stick(2_100_000), 0.0, "the L line has no end yet");

        append(&path, "\nJ 0.150 0.000\n");
        consumer.tick(3_000_000, false);
        assert_eq!(consumer.right_stick(3_000_000), -1.0);
        assert_eq!(consumer.right_stick(3_149_999), -1.0);
        assert_eq!(consumer.right_stick(3_150_000), 1.0, "the delayed L takes over");
        assert_eq!(consumer.right_stick(3_300_000), 0.0);

        append(&path, "Q 0.100 0.000\nEnter nope 0.000\nEnter 0.100 0.000\n");
        consumer.tick(4_000_000, false);
        assert!(consumer.enter_active(4_000_000), "past the bad lines");
        assert!(consumer.warned.contains("Q"));
        append(&path, "Q 0.100 0.000\n");
        consumer.tick(4_100_000, false);
        assert_eq!(consumer.warned.len(), 2, "Q warned once, and the malformed line once");

        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn a_missing_keys_file_is_a_no_op() {
        let root = scratch("missing");
        let mut consumer = Consumer::new(root.join("absent.txt"));
        consumer.tick(1, false);
        assert!(!consumer.enter_active(1));
        assert_eq!(consumer.right_stick(1), 0.0);
        let _ = std::fs::remove_dir_all(&root);
    }

    /// A recreated (truncated) file starts over: pending taps from the
    /// old incarnation are discarded, and only the new file's appends
    /// are scheduled.
    #[test]
    fn a_recreated_keys_file_starts_over() {
        let root = scratch("recreated");
        let path = root.join("keys.txt");
        std::fs::write(&path, "").unwrap();
        let mut consumer = Consumer::new(path.clone());
        append(&path, "Enter 0.200 0.000\n");
        consumer.tick(1_000_000, false);
        assert!(consumer.enter_active(1_000_000));
        std::fs::write(&path, "").unwrap();
        consumer.tick(1_100_000, false);
        assert!(!consumer.enter_active(1_100_000), "old tap discarded on recreate");
        append(&path, "Enter 0.200 0.000\n");
        consumer.tick(1_200_000, false);
        assert!(consumer.enter_active(1_200_000));
        let _ = std::fs::remove_dir_all(&root);
    }

    /// While input is held (blocked), appended taps queue instead of
    /// expiring: the consumer clock pauses, taps appended during the
    /// hold keep their relative spacing, and each fires for its full
    /// duration at the first unblocked polls. Modelled at the real
    /// 8 ms poll cadence through a 5 s hold, like a cold-cache prewarm.
    #[test]
    fn taps_queue_while_input_is_blocked_instead_of_expiring() {
        let root = scratch("blocked");
        let path = root.join("keys.txt");
        std::fs::write(&path, "").unwrap();
        let mut consumer = Consumer::new(path.clone());
        let mut t = 1_000_000;
        consumer.tick(t, true);
        append(&path, "Enter 0.200 0.000\nJ 0.150 0.000\nL 0.150 0.150\n");
        for _ in 0..625 {
            t += 8_000;
            consumer.tick(t, true);
        }
        // Unblocked: Enter and the J-then-L flick fire in order, in
        // consumer time (the 5 s hold does not count against them).
        let unblocked_at = t;
        consumer.tick(t, false);
        assert!(consumer.enter_active(t));
        assert_eq!(consumer.right_stick(t), -1.0);
        assert!(consumer.enter_active(unblocked_at + 199_999));
        assert!(!consumer.enter_active(unblocked_at + 200_000));
        assert_eq!(consumer.right_stick(unblocked_at + 149_999), -1.0);
        assert_eq!(consumer.right_stick(unblocked_at + 150_000), 1.0);
        assert_eq!(consumer.right_stick(unblocked_at + 300_000), 0.0);
        let _ = std::fs::remove_dir_all(&root);
    }
}
