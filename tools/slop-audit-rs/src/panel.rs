//! Building the panel for a repository.
//!
//! Lifted out of `main` so the shape of the output is testable. While it lived in `main`
//! nothing could assert what the binary actually emits, which is how six indicators went
//! missing from the output without a single test noticing.

use crate::runtime::{coverage_runners as runtime_cov, determinism::Reading, runners};
use crate::{coverage, indicators, Indicator};
use std::path::Path;

/// How long one execution of a target's whole suite is allowed, and how many attempts a
/// determinism reading makes.
///
/// Both are the reference's numbers. The seconds are named in every refusal that comes of
/// them, because the refusal an adopter is most likely to meet is the one that says a
/// suite outlasted a clock it never chose.
const SUITE_TIMEOUT_SECONDS: f64 = 300.0;
const DETERMINISM_RUNS: usize = 5;

/// Compute one indicator, say on stderr that it started and what it cost, and file it.
///
/// THE ONLY WAY A ROW ENTERS THE PANEL, which is the point. Before this, each indicator was
/// its own `panel.push` line, so announcing one was a thing an author remembered to do rather
/// than a thing the shape required, and no author ever did.
///
/// What that cost in large batch audits: long-running jobs timed out after writing only
/// "installed" and printing nothing until killed, leaving nobody able to tell which
/// indicator had eaten the time, because every number this binary computes is written at the
/// end in one panel and a run that never reaches the end leaves nothing behind.
///
/// So the progress line is not a convenience. An audit that cannot say what it is doing
/// cannot tell a user how long to wait, and it cannot tell its own authors where its time
/// goes.
///
/// It writes to stderr, never stdout, because stdout carries the panel a caller parses.
fn record(panel: &mut Vec<Indicator>, code: &str, compute: impl FnOnce() -> Indicator) {
    let started = std::time::Instant::now();
    eprintln!("[slop-audit] {code} started");
    let row = compute();
    eprintln!("[slop-audit] {code} took {:.1}s", started.elapsed().as_secs_f64());
    panel.push(row);
}

/// The same, for the one reading that answers with several rows at once.
///
/// `git_ratios` walks the history once and returns L1.1 through L1.8 from that single walk,
/// so it is one measure with eight rows rather than eight measures. Splitting it to fit
/// `record` would walk the history eight times to make the progress output prettier.
fn record_many(panel: &mut Vec<Indicator>, code: &str, compute: impl FnOnce() -> Vec<Indicator>) {
    let started = std::time::Instant::now();
    eprintln!("[slop-audit] {code} started");
    let rows = compute();
    eprintln!("[slop-audit] {code} took {:.1}s, {} rows", started.elapsed().as_secs_f64(), rows.len());
    panel.extend(rows);
}

/// L1.20 for whichever language this repository is.
///
/// EXECUTES THE AUDITED PROJECT'S CODE, by the decision of 2026-09-21. Three rows read
/// their attempts three different ways and two of them have entry points of their own, so
/// the dispatch is here rather than inside the driver: Java reads the reports its runner
/// writes, JavaScript asks first whether the project's runner can shuffle at all, and the
/// rest go through the table.
fn test_determinism(repo: &Path, language: &str) -> Reading {
    match language {
        "java" => crate::runtime::runners_java::java_determinism(repo, DETERMINISM_RUNS, SUITE_TIMEOUT_SECONDS,
                                            &toolchain_name(repo, language)),
        "javascript" | "typescript" =>
            crate::runtime::runners_js::js_determinism(repo, DETERMINISM_RUNS, SUITE_TIMEOUT_SECONDS,
                                    &toolchain_name(repo, language)),
        other => runners::test_determinism(repo, other, DETERMINISM_RUNS,
                                           SUITE_TIMEOUT_SECONDS,
                                           &toolchain_name(repo, language)),
    }
}

/// L1.19, composed the way the reference composes it.
///
/// THE RULE, and it is the reference's rather than an invention here. The static enumeration
/// is computed first, always. With execution off it carries "(test execution disabled)". With
/// execution on, a runtime reading that produced a band REPLACES it, and a runtime reading
/// that refused is appended to the static row as the reason coverage was not measured.
///
/// The port published the bare refusal and lost the static count with it, so a C repository
/// on a machine without lcov reported n/a where the reference reported three decision points
/// and the name of the missing tool. It also invented a sentence for a language with no
/// runner, which is a case the reference does not have and this binary no longer has either.
fn decision_space_row(repo: &Path, language: &str, exec_tests: bool) -> Indicator {
    let mut row = indicators::decision_space::analyze(repo, language);
    if !exec_tests {
        row.details.push_str("; coverage not measured (test execution disabled)");
        return row;
    }
    let reading = runtime_coverage(repo, language);
    if reading.band != "n/a" {
        return Indicator {
            code: "L1.19".into(),
            label: "decision-space".into(),
            value: reading.value,
            band: reading.band,
            details: reading.details,
        };
    }
    row.details.push_str(&format!("; coverage not measured: {}", reading.details));
    row
}

/// L1.19's RUNTIME half for whichever language this repository is: the share of decisions
/// the project's own tests actually reached.
///
/// Distinct from the static half already on the panel, which enumerates decision points
/// without running anything. This one EXECUTES the audited project's code.
///
/// A language with no runtime runner is refused by name rather than falling back to the
/// static count, because the two answer different questions and a reader told one number
/// cannot tell which they were given.
fn runtime_coverage(repo: &Path, language: &str) -> Reading {
    let toolchain = toolchain_name(repo, language);
    match language {
        "go" => runtime_cov::go_coverage(repo, SUITE_TIMEOUT_SECONDS, &toolchain),
        "csharp" => runtime_cov::csharp_coverage(repo, SUITE_TIMEOUT_SECONDS, &toolchain),
        "java" => runtime_cov::java_coverage(repo, SUITE_TIMEOUT_SECONDS, &toolchain),
        "ruby" => runtime_cov::ruby_coverage(repo, SUITE_TIMEOUT_SECONDS, &toolchain),
        "javascript" | "typescript" =>
            runtime_cov::js_coverage(repo, SUITE_TIMEOUT_SECONDS, &toolchain),
        "python" => runtime_cov::python_coverage(repo, SUITE_TIMEOUT_SECONDS),
        // Rust was the ninth language and the last gap, which is a strange one in a tool
        // written in Rust: the static enumeration stood in, and it counts decision points
        // FOUND where this reports the share REACHED. No package arguments are passed,
        // which is what the reference does when nobody gives it any, and the details line
        // says so rather than leaving the denominator unnamed.
        "rust" => crate::runtime::coverage_rust::rust_coverage(repo, SUITE_TIMEOUT_SECONDS, &[]),
        "c" => runtime_cov::c_coverage(repo, SUITE_TIMEOUT_SECONDS, &toolchain),
        // The reference's own sentence for a language its table has no row for. All nine
        // have a row on both sides now, so this is reachable only by a language neither
        // tool supports.
        other => crate::runtime::determinism::not_measured(
            format!("runtime decision-coverage harness not implemented for {other}")),
    }
}

/// The toolchain that took a reading, so a number always says what measured it.
///
/// Probed by asking the tool itself, because the version on PATH is not always the version
/// a repository resolves: a wrapper in the project, or a version manager's shim, can put a
/// different one in front. A probe that will not run answers with a name rather than
/// nothing, so a reading is never left unattributed.
fn toolchain_name(repo: &Path, language: &str) -> String {
    let probe: &[&str] = match language {
        "go" => &["go", "version"],
        // rustc, not cargo, because the reference names the COMPILER that measured the
        // run and a reader comparing two figures compares compilers. The port probed
        // cargo and printed a cargo version where the reference printed a rustc one.
        "rust" => &["rustc", "--version"],
        "csharp" => &["dotnet", "--version"],
        "java" => &["java", "-version"],
        "ruby" => &["ruby", "--version"],
        "python" => &["python3", "--version"],
        "javascript" | "typescript" => &["node", "--version"],
        "c" => &["cc", "--version"],
        _ => return format!("an unknown {language} toolchain"),
    };
    if runners::which(probe[0]).is_none() {
        return format!("no {} on PATH", probe[0]);
    }
    let command: Vec<String> = probe.iter().map(|part| part.to_string()).collect();
    let run = crate::runtime::run_untrusted(&command, repo, &[], 30.0);
    // Some print their version to stderr, which is why both streams are read.
    let output = run.output();
    // `dotnet --version` prints the bare number, so the name says what the number is OF.
    // The reference does the same, and the port printed "under 10.0.302" where the reference
    // printed "under dotnet 10.0.302".
    let prefix = if language == "csharp" { "dotnet " } else { "" };
    output.lines().map(str::trim).find(|line| !line.is_empty())
        .map(|line| format!("{prefix}{}", line.chars().take(120).collect::<String>()))
        .unwrap_or_else(|| format!("an unnamed {language} toolchain"))
}

/// Every indicator this binary computes, before reconciliation against the canonical set.
fn measured(repo: &Path, language: &str, exec_tests: bool) -> Vec<Indicator> {
    let mut panel = Vec::new();
    record_many(&mut panel, "L1.1-L1.8", || indicators::git_ratios::analyze(repo));
    record(&mut panel, "L1.9", || indicators::config_presence::present_at(
        repo, &indicators::config_presence::PRECOMMIT));
    record(&mut panel, "L1.10", || indicators::config_presence::l1_10(repo));
    record(&mut panel, "L1.11", || indicators::config_presence::l1_11(repo));
    // L1.12. Dead code: a statement after a terminator, which is decidable from syntax
    // alone, and a definition nothing in the repository names, which is decidable only where
    // nothing can reach the name by a route a syntactic scan cannot follow.
    record(&mut panel, "L1.12", || indicators::dead_code::analyze(repo, language));
    // L1.13. Near-duplicate code, measured here rather than shelled out to a tool nobody
    // has: the reference used to call one, and it was installed on no machine that ever ran
    // the panel, so this column reported n/a on every repository ever measured.
    record(&mut panel, "L1.13", || indicators::duplication::analyze(repo, language));
    // L1.14. Committed credentials, over the files git tracks. Every rule is a regular
    // expression over the file's text, so a file counted as scanned WAS scanned end to end,
    // and a scan that opened no file refuses rather than reporting a clean bill of health.
    record(&mut panel, "L1.14", || indicators::secret_scan::analyze(repo, language));
    record(&mut panel, "L1.15", || indicators::type_escapes::analyze(repo, language));
    record(&mut panel, "L1.16", || indicators::whitespace::analyze(repo));
    record(&mut panel, "L1.17", || indicators::god_files::analyze(repo)); // all languages
    // L1.18. The mutable-state ratio, which reads the classifier below it for the bound:
    // state whose reaching set L1.18b could bound does not count toward the ratio.
    record(&mut panel, "L1.18", || indicators::mutable_state::analyze(repo, language));
    // L1.18b. The finite-testability verdict distribution. It reads no tool and runs
    // nothing: every number comes from the parse trees the census already walks.
    record(&mut panel, "L1.18b", || {
        let state = crate::state::bounds::classify(repo, language);
        Indicator {
            code: "L1.18b".into(),
            label: "finite-testability".into(),
            value: crate::state::bounds::value_of(&state),
            band: state.band.clone(),
            details: state.details.clone(),
        }
    });
    // L1.18p. Promiscuous state mutation. Four languages, refused by name for the rest.
    // No band: no threshold was set in advance.
    record(&mut panel, "L1.18p", || indicators::promiscuous::analyze(repo, language));
    // thread_surface, additive: every site where a compiler-enforced thread-safety
    // guarantee is overridden by hand or is simply absent. A fact about the syntax, never a
    // claim that a race exists.
    record(&mut panel, "thread_surface", || indicators::thread_surface::analyze(repo, language));
    // interleaving_robustness, additive: of the concurrency surface flagged above, which
    // files no model checker touches. It reads the surface meter's own refusal rather than
    // inheriting a clean verdict from a reading that never happened.
    record(&mut panel, "interleaving_robustness", || indicators::interleaving::analyze(repo, language));
    // path_cover, additive: the fewest end-to-end runs that walk every branch.
    record(&mut panel, "path_cover", || indicators::path_cover::analyze(repo, language));
    record(&mut panel, "absolute_paths", || indicators::absolute_paths::analyze(repo)); // additive

    // NOTHING ABOVE THIS LINE RUNS THE AUDITED PROJECT'S CODE, and nothing below it reads
    // the source. The order is the fix for a defect the executing corpus found on
    // 2026-09-23: a suite writes into the tree it runs in, and a reading taken afterwards is
    // a reading of a tree the run changed. A Ruby project that starts SimpleCov writes its
    // report into the repository, and the report carries the rendered SOURCE of the file
    // under audit, so a function nothing referenced stopped looking dead and L1.12 went from
    // Slop to Healthy because the tests had run. Java's target/, C's .gcda files and
    // JavaScript's coverage output are the same shape; Ruby is only the one that writes
    // readable source.
    //
    // Six readings sat below the coverage run before this: L1.18, L1.18b, thread surface,
    // interleaving robustness, path cover and the absolute-path check.

    // L1.19. The runtime half where the run executes tests; the static enumeration
    // otherwise. The details line says which was taken, because a share of decisions REACHED
    // and a count of decisions FOUND are different numbers and a reader given one cannot
    // tell which.
    record(&mut panel, "L1.19", || decision_space_row(repo, language, exec_tests));
    // L1.20, which RUNS the audited project's suite.
    //
    // A row is pushed either way, and the two reasons are DIFFERENT. A caller that
    // declined to run tests is not the same fact as a harness that cannot, and letting the
    // declined case fall through to the canonical reason would have said "not ported yet"
    // about an indicator that is ported and was simply not asked for.
    record(&mut panel, "L1.20", || {
        let reading = if exec_tests {
            test_determinism(repo, language)
        } else {
            // The reference's own words for the same refusal, so the two panels agree. A
            // clearer sentence is a change to make in the reference first.
            Reading { value: "not run".into(), band: "n/a".into(),
                      details: "test execution disabled".into() }
        };
        Indicator {
            code: "L1.20".into(),
            label: "test-determinism".into(),
            value: reading.value,
            band: reading.band,
            details: reading.details,
        }
    });
    panel
}

/// The panel as printed: one row per canonical indicator, measured or with its reason.
pub fn analyze(repo: &Path, language: &str, exec_tests: bool) -> Vec<Indicator> {
    coverage::reconcile(measured(repo, language, exec_tests))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A measure that reports nothing while it runs leaves a twelve-hour audit a seven-line log.
    ///
    /// THE DEFECT, observed in large batch audits: long-running jobs timed out after writing
    /// only "installed" and printing nothing until killed, so nobody could say which indicator
    /// took the time.
    ///
    /// This asserts the shape rather than one run of it. `record` and `record_many` are the
    /// only ways a row enters the panel, so an indicator that does not announce itself cannot
    /// be written. The fix was fifteen call sites; the sixteenth is the one nobody will
    /// remember, and a bare `panel.push` inside `measured` is that defect returning.
    #[test]
    fn no_indicator_can_be_filed_without_going_through_the_recorder() {
        let source = include_str!("panel.rs");
        let builder = source
            .split("fn measured(repo: &Path, language: &str, exec_tests: bool)").nth(1)
            .expect("the builder is no longer named `measured`")
            .split("\nfn ").next().unwrap();
        for (number, line) in builder.lines().enumerate() {
            let code = line.split("//").next().unwrap_or("");
            assert!(!code.contains("panel.push") && !code.contains("panel.extend"),
                    "line {} of the builder files a row without announcing it: {}",
                    number + 1, line.trim());
        }
        assert!(builder.contains("record(&mut panel,"), "the builder no longer records anything");
    }

    /// The defect, at the level a consumer meets it. On a real repository the printed panel
    /// must carry every canonical code. Before the fix it carried 15 of 22 and said nothing
    /// about the other seven.
    #[test]
    fn the_printed_panel_covers_the_canonical_set() {
        let repo = Path::new(env!("CARGO_MANIFEST_DIR"));
        let codes: Vec<String> = analyze(repo, "rust", false).iter().map(|i| i.code.clone()).collect();
        for (code, _) in coverage::CANONICAL {
            assert!(codes.iter().any(|c| c == code), "{code} missing from the printed panel");
        }
    }

    /// The other direction, which is the one that rots quietly: an indicator this binary
    /// computes but the canonical set does not declare would be dropped from the output.
    /// Porting L1.18 without adding it to CANONICAL would compute the right answer and
    /// print nothing, so this test fails the moment the two lists drift apart.
    #[test]
    fn every_measured_indicator_is_declared_canonical() {
        let repo = Path::new(env!("CARGO_MANIFEST_DIR"));
        for ind in measured(repo, "rust", false) {
            assert!(
                coverage::declared(&ind.code).is_some(),
                "{} is computed but not declared in CANONICAL, so it would be dropped",
                ind.code
            );
        }
    }

    /// A suite writes into the tree it runs in, so nothing static may be read after it.
    ///
    /// MEASURED 2026-09-23 on a four-file Ruby project. It starts SimpleCov, as every Ruby
    /// project must for coverage to be measurable at all, and SimpleCov writes its report
    /// into the repository; the report carries the rendered SOURCE of the file under audit,
    /// so the dead-code corpus read the name of an unreferenced function out of the report
    /// about that function. L1.12 went from 38.46 and Slop to 0.0 and Healthy because the
    /// tests had run.
    ///
    /// Six readings sat below the coverage run in this binary: L1.18, L1.18b, the thread
    /// surface, interleaving robustness, the path cover and the absolute-path scan.
    ///
    /// The fix is an ORDER, and nothing measures an order from outside, so it is measured
    /// from the panel itself: the two rows that execute the project's code are the last two
    /// pushed, which is the same statement. The reference carries the same test.
    #[test]
    fn the_two_rows_that_execute_are_last() {
        let repo = Path::new(env!("CARGO_MANIFEST_DIR"));
        let codes: Vec<String> = measured(repo, "rust", false).iter()
            .map(|i| i.code.clone()).collect();
        let executing = ["L1.19", "L1.20"];
        assert_eq!(&codes[codes.len() - 2..], &executing,
                   "every static reading must be taken before anything runs, and these are \
                    the last rows pushed: {:?}", &codes[codes.len().saturating_sub(4)..]);
        // The same rule the other way round, because the check above would still pass if a
        // new static row were pushed at the very end and the two executing rows moved up.
        let first = codes.iter().position(|c| executing.contains(&c.as_str()))
            .expect("the panel carries the executing rows");
        let after: Vec<&String> = codes[first..].iter()
            .filter(|c| !executing.contains(&c.as_str())).collect();
        assert!(after.is_empty(),
                "these rows are read from a tree a run may have changed: {after:?}");
    }

    /// The canonical table is a claim about this binary, and a claim that drifts is worse
    /// than no claim. Every member of it must actually turn up in a real run.
    ///
    /// The table used to carry a per-indicator coverage flag and this test checked only the
    /// members flagged Measured. With L1.14 ported the flag has one value left, so it is
    /// gone and every member is checked.
    #[test]
    fn every_canonical_indicator_is_actually_produced() {
        let repo = Path::new(env!("CARGO_MANIFEST_DIR"));
        let produced: Vec<String> = measured(repo, "rust", false).iter().map(|i| i.code.clone()).collect();
        for (code, _) in coverage::CANONICAL {
            assert!(
                produced.iter().any(|c| c == code),
                "{code} is declared canonical but no run produced it"
            );
        }
    }
}
