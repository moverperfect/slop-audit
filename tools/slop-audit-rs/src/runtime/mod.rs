//! Running an audited project's own test suite, and reading what came back.
//!
//! THIS BINARY EXECUTES CLIENT CODE. That was a deliberate decision, taken on 2026-09-21,
//! and it reverses the position this crate held from the day it was written. The old
//! refusal said "requires executing the target's own test suite, which this binary does
//! not do", and an auditor could hand the binary to a client's security team on that
//! sentence. They cannot any more, and the documentation says so rather than leaving
//! anybody to find out.
//!
//! What the decision obliges, and what this module owes:
//!
//! A suite runs in a NEW PROCESS GROUP with a hard timeout, and the whole group is killed
//! when the clock runs out. A test that spawns children and hangs must not leave them
//! behind on a machine that is not ours.
//!
//! Every refusal survives. A suite that did not run, timed out, ran no tests or wrote no
//! report is NOT a coverage figure, and a harness that reports zero where it could not
//! measure would be worse here than anywhere else: this number arrives at a client under
//! an auditor's name.
//!
//! Everything a run writes is untrusted input. Output is read for a number and never
//! executed, and no reading of it decides what runs next.

pub mod coverage;
pub mod coverage_runners;
pub mod coverage_rust;
pub mod determinism;
pub mod environment;
pub mod runners;
pub mod runners_java;
pub mod runners_js;

use std::io::{ErrorKind, Read};
use std::path::Path;
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

/// What one finished run of a suite left behind.
///
/// The exit status 124 is a TIMEOUT and not the suite's own code, which is the convention
/// the reference uses and every verdict below reads. A suite that genuinely exits 124 is
/// indistinguishable from one that was killed, and that conflation is the reference's too:
/// recorded here rather than silently inherited.
#[derive(Debug, Clone)]
pub struct Finished {
    pub status: i32,
    pub stdout: String,
    pub stderr: String,
    /// Whether the start of either stream was let go, past `KEPT`. A verdict read from the
    /// text has to refuse then: what decides it may be in the part nobody has.
    pub cut: bool,
    /// Whether this run was isolated well enough that killing it reached its children.
    /// Read by the timeout refusal, which owes a reader the difference.
    pub isolation: Isolation,
}

impl Finished {
    /// Everything the run said, both streams together. Several readers want one text, and
    /// a tool that writes its summary to stderr is common enough that reading only stdout
    /// loses the answer.
    pub fn output(&self) -> String {
        format!("{}{}", self.stdout, self.stderr)
    }
}

/// The exit status that means the clock ran out rather than the suite deciding anything.
pub const TIMED_OUT: i32 = 124;

/// How long the output of a killed run is waited for. A process the kill missed can hold the
/// pipe open for as long as it lives, and what it says then is not worth waiting for.
const AFTER_THE_KILL: Duration = Duration::from_secs(2);

/// How much of one stream is kept. A suite can print without end until its clock runs out, and
/// what it prints must not fill the memory of the machine auditing it. The end is what is
/// kept, because that is where a tool says what went wrong.
const KEPT: usize = 32 * 1024 * 1024;

/// Why a run whose output was cut has no reading.
pub const CUT: &str = "printed more than the 32 MB this harness keeps, so whether its tests ran \
                       cannot be read";

/// What one stream has said so far, and whether its start was let go.
#[derive(Default)]
struct Heard {
    bytes: Vec<u8>,
    cut: bool,
}

/// One stream of a running suite, and the thread that reads it as it is written.
struct Stream {
    heard: Arc<Mutex<Heard>>,
    reader: JoinHandle<()>,
}

/// Start reading a stream.
///
/// A pipe holds a few dozen kilobytes. Read only at the end, a suite that said more than that
/// stopped at its next write, and the harness reported it as timed out.
///
/// The thread ends with the stream, or at the first read after nobody is left to tell.
fn listen(stream: Option<impl Read + Send + 'static>) -> Stream {
    let heard = Arc::new(Mutex::new(Heard::default()));
    let told = Arc::downgrade(&heard);
    let reader = std::thread::spawn(move || {
        let Some(mut stream) = stream else { return };
        let mut chunk = [0u8; 8192];
        loop {
            let read = match stream.read(&mut chunk) {
                Ok(0) => return,
                Ok(read) => read,
                Err(error) if error.kind() == ErrorKind::Interrupted => continue,
                Err(_) => return,
            };
            let Some(heard) = told.upgrade() else { return };
            let Ok(mut heard) = heard.lock() else { return };
            heard.bytes.extend_from_slice(&chunk[..read]);
            // Only at twice the limit, so the bytes are moved once for every KEPT of them.
            if heard.bytes.len() >= 2 * KEPT {
                let extra = heard.bytes.len() - KEPT;
                heard.bytes.drain(..extra);
                heard.cut = true;
            }
        }
    });
    Stream { heard, reader }
}

/// What was said by the time the stream closed, or by `until` where it has not, and whether
/// its start was let go.
fn said_by(until: Instant, stream: &Stream) -> (String, bool) {
    while !stream.reader.is_finished() && Instant::now() < until {
        std::thread::sleep(Duration::from_millis(5));
    }
    let Ok(Heard { bytes, cut }) = stream.heard.lock().map(|mut heard| std::mem::take(&mut *heard))
    else { return (String::new(), true) };
    let said = String::from_utf8(bytes)
        .unwrap_or_else(|error| String::from_utf8_lossy(error.as_bytes()).into_owned());
    if !cut {
        return (said, false);
    }
    // From the next whole line. The end of one can read as a line of its own.
    let whole = said.split_once('\n').map_or("", |(_, rest)| rest);
    (format!("[the start of this output was not kept]\n{whole}"), true)
}

/// Run untrusted test code in a new process group, and kill the whole group on timeout.
///
/// A new session, so the kill reaches every child the suite spawned. A suite that starts a
/// database and hangs must not leave it running on a machine this binary was handed to for
/// an afternoon.
///
/// The timeout is the caller's number and is never defaulted here: every refusal that comes
/// of it names the seconds it allowed, and a caller that did not say what it allowed cannot
/// be quoted.
pub fn run_untrusted(command: &[String], cwd: &Path, env: &[(String, String)],
                     timeout_seconds: f64) -> Finished {
    let Some((program, args)) = command.split_first() else {
        return Finished { status: TIMED_OUT, stdout: String::new(),
                          stderr: "no command to run".into(), cut: false,
                          isolation: Isolation::Grouped };
    };
    // Resolve PATHEXT on Windows, then let Command::new wrap `.cmd` itself. A second
    // `cmd /C` produced multiple quote pairs, and cmd strips the executable's quotes.
    let resolved = resolve_program(program);
    let mut cmd = Command::new(&resolved);
    cmd.args(args).current_dir(cwd).stdout(Stdio::piped()).stderr(Stdio::piped());
    // WHAT A STRANGER'S SUITE SEES OF THIS MACHINE. The parent's environment was inherited
    // whole until 2026-09-25, so every API key on the machine running the audit was readable
    // by the code being audited. `env_clear` first, then the allowlist, then the caller's own
    // settings; see runtime::environment for what passes and why.
    cmd.env_clear();
    for (key, value) in environment::child_environment(env) {
        cmd.env(key, value);
    }
    let isolation = new_process_group(&mut cmd);

    let mut child = match cmd.spawn() {
        Ok(child) => child,
        // A command that will not start is not a suite that failed. The caller's verdict
        // reads this as a run that produced nothing, which is what happened.
        Err(error) => {
            return Finished { status: -1, stdout: String::new(),
                              stderr: error.to_string(), cut: false, isolation }
        }
    };

    let stdout = listen(child.stdout.take());
    let stderr = listen(child.stderr.take());
    let deadline = Instant::now() + Duration::from_secs_f64(timeout_seconds.max(0.0));
    loop {
        match child.try_wait() {
            Ok(Some(status)) => {
                let until = deadline.max(Instant::now() + AFTER_THE_KILL);
                let (stdout, stdout_cut) = said_by(until, &stdout);
                let (stderr, stderr_cut) = said_by(until, &stderr);
                return Finished {
                    status: status.code().unwrap_or(-1),
                    stdout, stderr,
                    cut: stdout_cut || stderr_cut,
                    isolation,
                };
            }
            Ok(None) => {}
            Err(error) => {
                return Finished { status: -1, stdout: String::new(),
                                  stderr: error.to_string(), cut: false, isolation }
            }
        }
        if Instant::now() >= deadline {
            let reached = kill_process_group(child.id(), isolation);
            // The child itself, whatever became of the rest, so the wait below is short.
            let _ = child.kill();
            let _ = child.wait();
            let until = Instant::now() + AFTER_THE_KILL;
            let (stdout, stdout_cut) = said_by(until, &stdout);
            let (stderr, stderr_cut) = said_by(until, &stderr);
            return Finished {
                status: TIMED_OUT,
                stdout,
                stderr: stderr + "\ntimed out",
                cut: stdout_cut || stderr_cut,
                isolation: reached,
            };
        }
        std::thread::sleep(Duration::from_millis(50));
    }
}

/// Whether a run was isolated in a process group of its own, and so whether killing it
/// reaches the children it spawned.
///
/// A VALUE both halves of the pair return, rather than a side effect one half performs and
/// the other silently skips. On Windows there is no process group in this sense, so the
/// process tree is ended instead, and a tree is not a group: a process whose parent has
/// already exited is not in it. A caller that cannot tell an isolated run from an unisolated
/// one cannot disclose that, and this instrument's whole argument is that an unstated limit
/// is worse than a stated one.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Isolation {
    /// The run has its own process group, so the kill reaches everything it started.
    Grouped,
    /// This platform has no process group to put it in. A child can outlive the kill.
    NotAvailable,
}

impl Isolation {
    /// What a reader is owed about a run that timed out, or nothing to add when the kill
    /// reached everything.
    pub fn note(self) -> &'static str {
        match self {
            Isolation::Grouped => "",
            Isolation::NotAvailable =>
                concat!(" This platform has no process group, so a process",
                        " the suite started may still be running."),
        }
    }
}

/// The program the platform can actually start: a PATH hit, or the name as written.
///
/// A relative name is resolved with PATHEXT on Windows so `mvn` finds `mvn.cmd`. An
/// absolute path, or one that already has a directory in it (`./mvnw`), is left alone:
/// searching PATH for those would look for a file named with the slashes still in it.
fn resolve_program(program: &str) -> String {
    // Unix execvp already searches PATH. Windows CreateProcess finds `cargo.exe` from
    // `cargo` and not `mvn.cmd` from `mvn`, so only Windows needs the PATH+PATHEXT look-up.
    if cfg!(not(windows)) {
        return program.to_string();
    }
    let as_path = Path::new(program);
    if as_path.is_absolute() || as_path.parent().is_some_and(|p| p != Path::new("")) {
        return program.to_string();
    }
    runners::which(program)
        .map(|p| p.to_string_lossy().into_owned())
        .unwrap_or_else(|| program.to_string())
}

/// Put the child in a process group of its own, so killing it reaches everything it
/// started.
///
/// The standard library does this, so the crate takes no dependency for it. That matters
/// here more than usual: this binary is one self-contained file an auditor carries to a
/// client site, and its only dependencies are the grammars it must parse with.
#[cfg(unix)]
fn new_process_group(cmd: &mut Command) -> Isolation {
    use std::os::unix::process::CommandExt;
    cmd.process_group(0);
    Isolation::Grouped
}

/// Windows has no process group in this sense, so the child is started as it is.
///
/// It ANSWERS rather than doing nothing quietly. The caller reads the answer and the
/// refusal carries it, so a suite that hangs on Windows tells a reader its children may
/// have survived instead of leaving them to find out.
#[cfg(not(unix))]
fn new_process_group(_cmd: &mut Command) -> Isolation {
    Isolation::NotAvailable
}

/// Kill the whole group the suite ran in, and say whether the kill could reach it.
///
/// Through `kill(1)` with a NEGATIVE pid, which is how POSIX spells a process group.
/// Killing the pid alone leaves every child the suite started, which is the case the group
/// exists for.
///
/// A spawned process rather than a library call, because this runs only on the timeout
/// path, which is already the slow one, and it keeps the crate free of a dependency it
/// would otherwise carry for one line.
#[cfg(unix)]
fn kill_process_group(pid: u32, isolation: Isolation) -> Isolation {
    let _ = Command::new("kill")
        .args(["-9", &format!("-{pid}")])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
    isolation
}

/// `taskkill /T` walks the tree down from the process id, which is what the reference does
/// here. Named by its full path, so a suite's own directory cannot supply a different one.
///
/// The answer stays `NotAvailable` when it works. The walk follows live parents, so a
/// process whose parent has exited is missed, and a reader is still owed that.
///
/// This did nothing until 2026-12-25: a suite that hung on Windows was never stopped, and
/// the "timeout" waited for it to finish by itself.
#[cfg(not(unix))]
fn kill_process_group(pid: u32, isolation: Isolation) -> Isolation {
    let root = std::env::var_os("SystemRoot").unwrap_or_else(|| r"C:\Windows".into());
    let _ = Command::new(Path::new(&root).join("System32").join("taskkill.exe"))
        .args(["/T", "/F", "/PID", &pid.to_string()])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
    isolation
}

/// Name the time a run was given and the flag that gives it more.
///
/// Every refusal in this instrument names its repair, and fifteen timeout refusals in the
/// reference once said only that something timed out: not how long it was given, not that
/// the caller chooses that number, not which flag raises it. It is the refusal an adopter
/// is most likely to meet, and it once cost the reference its own two runtime indicators.
///
/// It CLOSES the sentence it is joined to: every refusal it appends to ends without
/// punctuation, so the note supplies the full stop and starts a new sentence rather than
/// running two together.
pub fn timeout_note(seconds: f64) -> String {
    let shown = if seconds.fract() == 0.0 {
        format!("{}", seconds as i64)
    } else {
        format!("{seconds}")
    };
    format!(". It was allowed {shown}s; raise it with --timeout.")
}

/// The published coverage band: strictly above 90 is Healthy, at or above 60 is Not
/// Healthy, below that is Slop.
///
/// ONE rule for every language, because comparing languages is what the meter claims to do,
/// and eight copies of a threshold is eight places for one language to start grading the
/// same evidence differently from the rest.
pub fn coverage_band(pct: f64) -> &'static str {
    if pct > 90.0 {
        "Healthy"
    } else if pct >= 60.0 {
        "Not Healthy"
    } else {
        "Slop"
    }
}

/// The published determinism band: every run clean is Healthy, exactly one short is Not
/// Healthy, worse is Slop.
///
/// The caller refuses a zero denominator BEFORE it reaches here, since zero clean out of
/// zero satisfies "every run passed" and would band Healthy.
pub fn determinism_band(passing: usize, runs: usize) -> &'static str {
    if passing == runs {
        "Healthy"
    } else if runs > 0 && passing == runs - 1 {
        "Not Healthy"
    } else {
        "Slop"
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_suite_that_finishes_hands_back_what_it_said() {
        let run = run_untrusted(
            &["sh".into(), "-c".into(), "echo out; echo err >&2; exit 3".into()],
            Path::new("."), &[], 30.0);
        assert_eq!(run.status, 3);
        assert!(run.stdout.contains("out"));
        assert!(run.stderr.contains("err"));
        assert!(run.output().contains("out") && run.output().contains("err"));
    }

    #[test]
    fn a_suite_that_hangs_is_killed_and_reports_the_timeout_status() {
        let started = std::time::Instant::now();
        let run = run_untrusted(
            &["sh".into(), "-c".into(), "sleep 30".into()], Path::new("."), &[], 0.5);
        assert_eq!(run.status, TIMED_OUT);
        assert!(run.stderr.contains("timed out"));
        // The status alone passed on Windows while the suite ran its full 30 seconds.
        assert!(started.elapsed().as_secs() < 20, "the suite was waited out, not stopped");
    }

    #[test]
    fn a_suite_that_says_more_than_a_pipe_holds_still_finishes() {
        // Three megabytes, because a writer on Linux may raise its pipe to one.
        let run = run_untrusted(
            &["sh".into(), "-c".into(), "head -c 3000000 /dev/zero; echo err >&2".into()],
            Path::new("."), &[], 20.0);
        assert_eq!(run.status, 0, "{}", run.stderr);
        assert_eq!(run.stdout.len(), 3_000_000);
        assert!(run.stderr.contains("err"));
    }

    /// A stream that is interrupted, waits to be looked at, and then says its last words.
    struct Pausing {
        reached: std::sync::mpsc::Sender<()>,
        resume: std::sync::mpsc::Receiver<()>,
        reads: usize,
    }

    impl Read for Pausing {
        fn read(&mut self, into: &mut [u8]) -> std::io::Result<usize> {
            self.reads += 1;
            match self.reads {
                1 => {
                    self.reached.send(()).unwrap();
                    self.resume.recv().unwrap();
                    Err(ErrorKind::Interrupted.into())
                }
                2 => (&b"10 passed\nthe summary\n"[..]).read(into),
                _ => Ok(0),
            }
        }
    }

    #[test]
    fn a_suite_that_never_stops_printing_does_not_fill_the_memory() {
        let (reached, paused) = std::sync::mpsc::channel();
        let (go_on, resume) = std::sync::mpsc::channel();
        let printed = std::io::repeat(b'x').take(5 * KEPT as u64)
            .chain(Pausing { reached, resume, reads: 0 });
        let stream = listen(Some(printed));
        paused.recv().unwrap();
        // While it is still printing, which is when the memory would fill.
        let held = stream.heard.lock().unwrap().bytes.capacity();
        assert!(held <= 4 * KEPT, "{held} bytes were held");
        go_on.send(()).unwrap();
        // The line that was cut in half goes with the rest: `10 passed` could read as nought.
        assert_eq!(said_by(Instant::now() + Duration::from_secs(60), &stream),
                   ("[the start of this output was not kept]\nthe summary\n".to_string(), true));
    }

    #[test]
    fn a_process_the_kill_missed_does_not_hold_the_run_open() {
        // `setsid` takes the child out of the group, and it keeps the suite's stdout.
        let started = std::time::Instant::now();
        let run = run_untrusted(
            &["sh".into(), "-c".into(),
              "echo said; head -c 20000 /dev/zero >&2; setsid sleep 25 & sleep 30".into()],
            Path::new("."), &[], 1.0);
        assert_eq!(run.status, TIMED_OUT);
        // Both streams, whole: waiting on the first must not cost the second.
        assert!(run.stdout.contains("said"), "what it said before the kill is kept");
        assert!(run.stderr.len() > 20_000, "{} bytes of stderr", run.stderr.len());
        assert!(started.elapsed().as_secs() < 20, "a survivor was waited out");
    }

    #[test]
    fn the_whole_process_group_dies_with_the_suite() {
        // A suite that starts a child and hangs must not leave it behind on a machine this
        // binary was handed to for an afternoon. The child writes to a file after the
        // timeout would have passed; if the group died, the file never appears.
        let dir = std::env::temp_dir().join(format!("slop-group-{}", std::process::id()));
        let _ = std::fs::create_dir_all(&dir);
        let marker = dir.join("survivor");
        let _ = std::fs::remove_file(&marker);
        // Quoted, because `sh` eats the backslashes of a Windows path and the marker was then
        // written somewhere this test never looked.
        let script = format!("(sleep 2; touch '{}') & sleep 30", marker.display());
        let run = run_untrusted(&["sh".into(), "-c".into(), script], &dir, &[], 0.5);
        assert_eq!(run.status, TIMED_OUT);
        std::thread::sleep(std::time::Duration::from_millis(3000));
        assert!(!marker.exists(), "a child outlived the group it was killed with");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn a_command_that_will_not_start_is_not_a_suite_that_failed() {
        let run = run_untrusted(
            &["there-is-no-such-program-here".into()], Path::new("."), &[], 30.0);
        assert_ne!(run.status, 0);
        assert!(!run.stderr.is_empty(), "the reason must survive");
    }

    #[test]
    fn the_environment_the_caller_names_reaches_the_suite() {
        let run = run_untrusted(
            &["sh".into(), "-c".into(), "echo $SLOP_AUDIT_PROBE".into()],
            Path::new("."), &[("SLOP_AUDIT_PROBE".into(), "reached".into())], 30.0);
        assert!(run.stdout.contains("reached"));
    }

    #[test]
    fn the_timeout_note_names_the_seconds_and_the_flag_that_raises_them() {
        // The refusal an adopter is most likely to meet. Saying only that something timed
        // out once cost the reference its own two runtime indicators.
        assert_eq!(timeout_note(300.0), ". It was allowed 300s; raise it with --timeout.");
        assert_eq!(timeout_note(0.5), ". It was allowed 0.5s; raise it with --timeout.");
    }

    #[test]
    fn one_band_rule_serves_every_language() {
        assert_eq!(coverage_band(90.1), "Healthy");
        assert_eq!(coverage_band(90.0), "Not Healthy", "strictly above 90 is Healthy");
        assert_eq!(coverage_band(60.0), "Not Healthy");
        assert_eq!(coverage_band(59.9), "Slop");
    }

    #[test]
    fn every_run_clean_is_healthy_and_one_short_is_not() {
        assert_eq!(determinism_band(5, 5), "Healthy");
        assert_eq!(determinism_band(4, 5), "Not Healthy");
        assert_eq!(determinism_band(3, 5), "Slop");
    }

    #[test]
    fn a_zero_denominator_never_reaches_a_band_as_healthy() {
        // Zero clean out of zero satisfies "every run passed". The caller refuses it before
        // it gets here, and this records what would happen if one ever did not.
        assert_eq!(determinism_band(0, 0), "Healthy",
                   "which is exactly why the caller must refuse it first");
    }
}
