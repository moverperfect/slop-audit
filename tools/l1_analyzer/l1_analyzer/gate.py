"""The dogfood gate: what a pre-commit hook calls, rather than what a person calls.

Split out of `cli` when that module crossed the god-file threshold, at the seam that was
already there. Everything else in the CLI renders a panel for somebody reading it. This
answers one question for a machine: would this tool flag the code about to be committed.

THE RATCHETS ARE THE PART WORTH READING. Three of the four checks here are bright lines: a
production god-file, promiscuous state, and nothing else. The rest are baselines set at the
current count, so a NEW violation fails the commit while the existing debt does not block
every commit until it is paid. Raising a baseline is a deliberate, reviewable change in the
hook config, which is the only place it can be done.

Slack fails too. A baseline looser than reality lets the next violation in for free, so the
gate reports the gap and fails rather than quietly honouring a number nobody updated.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from l1_analyzer import indicators, report, state_census, thread_surface
from l1_analyzer.boundary import boundary
from l1_analyzer.indicators import detect_primary_language
from l1_analyzer.scope import PRODUCTION

if TYPE_CHECKING:
    # Only ever an annotation here, and `from __future__ import annotations` keeps it a
    # string at run time. A plain import would close a cycle: the panel names the shapes
    # the provers return, and a prover reads this module.
    from l1_analyzer.panel import Panel

# Deliberately not "n/a". A distinct fact needs a distinct string, and reusing the token
# with a comment saying which one it means is how the collision was written the first time.
ABSENT_VERDICT = "absent-verdict"

_UNMEASURED_THREAD_SURFACE = {
    thread_surface.UNREAD: "the meter read no source",
    thread_surface.NO_SCANNER: "no scanner for this language",
    ABSENT_VERDICT: "the meter returned no verdict for this language",
}

def _verdict_of(result: object) -> str:
    """A panel entry's verdict, or ABSENT_VERDICT when it carries none.

    Not "n/a", which is what thread_surface says for a language it has no scanner for.
    The two are different facts, and one string for both leaves the gate unable to tell
    them apart, printing the scanner sentence for a repository that simply has no overrides.

    The panel is typed `dict[str, L1Result]` and L1Result declares only value, band and
    details, so the richer results stored in it - the surface scan among them - are read
    across a gap that predates this function. Reading through `object` keeps the gap where
    it is instead of widening it to Any or papering over it with a type: ignore, either of
    which this repository's own L1.15 ratchet counts against it.
    """
    return str(result["verdict"]) if isinstance(result, dict) and "verdict" in result else ABSENT_VERDICT


def _count_type_escapes(repo: Path, lang: str) -> int:
    """Count the analyzer's own type-escape hatches (the Any token, # type: ignore
    comments, suppression annotations), the same way L1.15 does, so the gate can ratchet
    on the raw number rather than a per-kLOC density.

    The whole vocabulary travels in `cfg`, so the gate cannot count by an older rule than
    the indicator it is meant to enforce."""
    cfg = indicators.LANG_CFG.get(lang)
    if cfg is None or not cfg["type_escape_patterns"]:
        return 0
    parser = indicators._get_parser(lang)
    files, _skipped, _test_lines = indicators._read_source_bytes(repo, cfg["extensions"], scope=PRODUCTION)
    return sum(indicators._count_type_escapes_in_tree(parser.parse(src).root_node, cfg)
               for _path, src in indicators.type_checked_files(files))


def _slack(actual: int, baseline: int, label: str, counted: Path) -> list[str]:
    """A baseline looser than reality is slack, and slack is a defect.

    A ratchet set at 4 against 0 actual findings passes silently and leaves room for four
    free regressions. Nobody notices, because the gate only ever looks upward. So the
    ratchet has to be tight in both directions: fixing the findings obliges you to lower
    the number, in the same reviewable edit that raising it would take.

    The tree it counted is named because the run and the config can be about different
    trees. This message counted one subdirectory, said "the repo has 20", and pointed at a
    config that gates the repository root, where the count was 27. Following it loosened the
    gate by seven. Naming the tree and declining to name a file it never read leaves the
    reader with the number and the decision, which is the half this can be right about.

    Borrowed from declaro-persistum, whose KNOWN_ORPHANS list carries a companion test,
    `test_the_allowlist_does_not_outlive_what_it_excuses`, that fails when an entry no
    longer excuses anything. An exemption that outlives its reason is the shape this
    codebase keeps finding, and that is a mechanical answer to it.
    """
    if actual >= baseline:
        return []
    named = counted.resolve().as_posix()
    return [(f"{label}: the ratchet is set at {baseline} and {named} has {actual}. "
             f"Lower the baseline to {actual} wherever the gate that runs on {named} "
             f"reads it. A baseline above the real count is {baseline - actual} "
             "regression(s) nobody will be told about.")]


@boundary
def _a_different_analyzer_than_the_one_under_audit(repo: Path) -> str | None:
    """Why this gate run cannot speak for this repository, or None when it can.

    A GATE THAT AUDITS ITSELF HAS TO BE ITSELF. `uv run slop-audit-l1 . --gate` at the root
    of this repository resolves to whatever `slop-audit-l1` is first on PATH, and on Adam's
    laptop that is a uv tool installed on 2026-09-12 in `~/.local/bin`. The root project does
    not depend on the analyzer at all, so nothing imports this tree and nothing says so: the
    September build read 61 Honest Code findings where this tree reads 16, and told an agent
    on 2026-11-13 to strip boundary declarations from functions that plainly read the
    filesystem. The agent spent an hour on findings that belonged to another build.

    The comparison is between two directories and nothing else. When the repository under
    audit carries this package's own source, the running module has to BE that source. A
    version string would not do: two builds of the same commit carry the same string, and a
    dirty tree carries the same string as every other dirty state of it.
    """
    carried = (repo / "tools" / "l1_analyzer" / "l1_analyzer").resolve()
    if not carried.is_dir():
        return None
    running = Path(__file__).resolve().parent
    if running == carried:
        return None
    return (f"this gate is auditing {carried.parent.parent.parent} but it is running from "
            f"{running}, which is a different build of the same package. Re-run it as "
            f"`uv run --project tools/l1_analyzer slop-audit-l1 . --gate` so the instrument "
            f"is the tree it is grading.")


def _run_gate(repo: Path, lang: str, max_type_escapes: int | None,
              max_thread_exposed: int | None, max_honest_code: int | None) -> int:
    """Dogfood gate for a pre-commit hook: run the source indicators against the repo
    and fail the commit if the tool would flag its own code. Bright-line invariants:
      - L1.17: no production god-file (a file over 1000 CODE lines).
      - L1.18b: no promiscuous state (the code stays exhaustively testable).
      - L1.21 ratchet (opt-in via --max-honest-code): the Honest Code clause findings
        must not exceed the baseline. Opt-in because L1.21 states an opinion and grades
        nobody who has not chosen it; a ratchet rather than a bright line because a
        package part-way through adopting it would otherwise be unable to commit at all.
      - L1.15 ratchet (opt-in via --max-type-escapes): the Any / # type: ignore count
        must not exceed the baseline. This is not the density band (a moving
        threshold); it is a bright line at the current number, so a new escape fails
        the commit unless the baseline is deliberately raised in the hook config."""
    wrong_build = _a_different_analyzer_than_the_one_under_audit(repo)
    if wrong_build is not None:
        print(f"GATE REFUSED: {wrong_build}")
        return 2
    results = indicators.compute_source_indicators(
        repo, lang=lang, exec_tests=False, timeout_seconds=5.0, classify_state_bounds=True,
        # Stated rather than defaulted, and None is the honest value: with exec_tests False
        # no suite runs, so there is no interpreter for this call to choose. The signature
        # supplying the None itself is what lets this call site be missed when
        # every other one was updated.
        python_executable=None, build_args=(), selected=None
    )
    audited_lang = _audited_language(results, lang, repo)
    problems: list[str] = []

    # `results.get` is the real absence: an indicator the source pass did not run is not in
    # the panel. Past that, L1Result is total and the analyzer's verdict counts carry all
    # three verdicts, so the fields are subscripted rather than defaulted.
    l17 = results.get("L1.17")
    if isinstance(l17, dict) and isinstance(l17["value"], (int, float)) and l17["value"] > 0:
        problems.append(f"god-file (L1.17): {l17['details']}")

    l18b = results.get("L1.18b")
    counts = l18b["counts"] if isinstance(l18b, dict) else {"promiscuous": 0}
    if counts["promiscuous"] > 0:
        problems.append(
            f"finite-testability (L1.18b): {counts['promiscuous']} promiscuous piece(s) of state "
            "- the code is no longer exhaustively testable"
        )

    if max_honest_code is not None:
        from l1_analyzer import honest_code

        # The list, counted here. `analyze` publishes the findings themselves, and reading
        # its length as if it were already a count is a mistake this file made once.
        found = len(honest_code.analyze(repo, audited_lang)["findings"])
        if found > max_honest_code:
            problems.append(
                f"Honest Code (L1.21): {found} clause finding(s), over the ratchet of "
                f"{max_honest_code}. Fix it, or declare the site with a "
                "`# honest-code-allow: L1.21.N - <reason>` comment carrying a reason a "
                "reader can audit. If the baseline must rise, raise it in "
                ".pre-commit-config.yaml as a deliberate, reviewable change."
            )
        problems.extend(_slack(found, max_honest_code, "Honest Code findings (L1.21)", repo))

    escapes: int | None = None
    if max_type_escapes is not None:
        escapes = _count_type_escapes(repo, audited_lang)
        if escapes > max_type_escapes:
            problems.append(
                f"type escapes (L1.15): {escapes} Any / # type: ignore hatches, over the ratchet "
                f"of {max_type_escapes}. Type it (Node / a TypedDict); do not add Any or "
                "# type: ignore. If a new escape is truly unavoidable, raise the baseline in "
                ".pre-commit-config.yaml as a deliberate, reviewable change."
            )
        problems.extend(_slack(escapes, max_type_escapes, "type escapes (L1.15)", repo))

    # Thread-safety surface ratchet (opt-in via --max-thread-exposed): the count of
    # hand-overrides of the compiler's thread-safety guarantee (unsafe impl Send/Sync,
    # static mut) must not exceed the baseline. Like the type-escape ratchet, this is a
    # bright line at the current number, not a density band: a NEW override fails the
    # commit unless the baseline is raised deliberately. It is a fact about surface, not
    # a race claim - the meter never says "safe". Python, Rust, Go, Java, Ruby, TypeScript
    # and JavaScript have a scanner; C, C# and any language the detector does not recognise
    # have none, and there the meter reads nothing at all.
    #
    # The ratchet is skipped, not passed, when the meter read nothing. Zero overrides over
    # no source is not zero overrides, and worse, the downward arm below would then demand
    # the baseline be lowered to 0 on the strength of a reading that never happened - the
    # ratchet would ratchet itself open. `thread_ratchet` records which of the two the pass
    # line is reporting, so it says "not measured" rather than "0/N".
    #
    # `thread_surface.measured` is asked, rather than the verdict compared against UNREAD.
    # That comparison names ONE of the three ways of not reading and lets the other two
    # through: a C repository prints "0/0 thread-safety overrides", and at a baseline of 4
    # it fails the commit, demanding the baseline be lowered to zero.
    exposed: int | None = None
    thread_ratchet = ""
    if max_thread_exposed is not None:
        ts = results.get("thread_surface") or thread_surface.scan(repo, audited_lang)
        if thread_surface.measured(ts):
            exposed = ts["counts"].get(thread_surface.EXPOSED, 0)
            thread_ratchet = f", {exposed}/{max_thread_exposed} thread-safety overrides"
        else:
            why = _UNMEASURED_THREAD_SURFACE[_verdict_of(ts)]
            thread_ratchet = f", thread-safety surface not measured ({why})"
        if exposed is not None and exposed > max_thread_exposed:
            problems.append(
                f"thread-safety surface: {exposed} hand-overrides of the thread-safety guarantee "
                f"(unsafe impl Send/Sync, static mut), over the ratchet of {max_thread_exposed}. "
                "This is not a race verdict - it is new audit surface. Verify the override holds "
                "under free-threading; if it is sound, raise the baseline in .pre-commit-config.yaml "
                "as a deliberate, reviewable change."
            )
        if exposed is not None:
            problems.extend(_slack(exposed, max_thread_exposed, "thread-safety surface", repo))

    if problems:
        print("Slop audit gate FAILED - the audit flags this repo's own code:")
        for p in problems:
            print(f"  - {p}")
        print("Fix the above (split the file, resolve the state, type the escape) before committing.")
        return 1
    ratchet = "" if escapes is None else f", {escapes}/{max_type_escapes} type escapes"
    ratchet += thread_ratchet
    # The pass line reports what the gate CHECKED, not a property it inferred from an empty
    # count. "Finitely testable" was the same manufactured claim the card was making: zero
    # promiscuous findings is the bright line, and on a repository the classifier never read
    # it is zero of nothing. The gate still passes - no proven unbounded state is a real
    # result and the bright line is a proof, not a survey - but it says which of the two it
    # got. The census supplies the denominator that tells them apart.
    # Read from the state reading rather than from an empty mapping standing in for it. The
    # `or {}` made the absent case a bare dict, which answers `.get` for any key at all, so
    # the one branch where nothing was measured was the branch nothing could check.
    # The census module's own record for the absent case too, rather than a bare dict. An
    # empty mapping answers `.get` for any key at all, so the one branch where nothing was
    # measured was the branch nothing could check.
    state_reading = results.get("L1.18b")
    census = state_reading["census"] if state_reading else state_census.uncounted(0)
    if report.census_unread(census):
        declared = census["declared"] or 0
        one = declared == 1
        state = (f"no proven unbounded state, but the state classifier reached no verdict "
                 f"({'the' if one else 'all'} {declared} "
                 f"{'declaration' if one else 'declarations'} here "
                 f"{'is' if one else 'are'} {report.unread_kinds_phrase(census)}, which it has "
                 f"no rule for), so finite testability is unmeasured")
    else:
        state = "finitely testable"

    print(f"Slop audit gate passed: {_god_file_phrase(l17)}, {state}{ratchet}.")
    return 0


def _god_file_phrase(l17: object) -> str:
    """The god-file half of the pass line: the count, or why there is no count.

    It said "0 production god-files" whether or not anything was read. L1.17 is already
    honest and raises rather than returning zero when no production file carried a known
    extension; the gate tested its value for being a number, found it was not, appended no
    problem, and printed the zero itself.

    A measure that cannot speak where the discipline is absent, whose silence reads as a
    pass, gives the least organised codebase the best result. Named on 2026-09-05 by the
    session working on the Honest Framework, and true of this line as it stood.

    Not measured is not a failed commit. The thread-safety half of this same line settled
    that on 2026-08-16 and this half was written to refuse instead, so one gate had two
    answers for one situation and nothing made them agree. An arm that did not read says so
    in the line and gates nothing; the commit fails on a reading that was taken and
    exceeded, which is the bright-line check above."""
    if not isinstance(l17, dict):
        return "god-file concentration not measured (L1.17 did not run)"
    value = l17["value"]
    if not isinstance(value, (int, float)):
        return f"god-file concentration not measured ({l17['details']})"
    return f"{value:g} production god-files"


def _audited_language(results: Panel, requested: str, repo: Path) -> str:
    """The language the audit actually read, settled once.

    Six places spelled `str(results.get("lang", requested))`. Two things were wrong with
    the copy. It is six spellings of one question, so a change to how the language is
    settled reaches only the ones somebody remembers. And its fall-through is the
    REQUESTED language, which is `auto` by default: a run that skipped the source pass
    handed the literal string "auto" to the race harness and the prove loop, which then
    reported that "auto" is a language they do not support yet.

    detect_primary_language is what settles it, and the source pass already calls it. When
    no source pass ran, this calls it too. An explicit `--lang rust` with no source pass is
    an instruction rather than a guess, so it stands."""
    settled = results.get("lang")
    if settled is not None:
        return str(settled)
    return detect_primary_language(repo) if requested == "auto" else requested
