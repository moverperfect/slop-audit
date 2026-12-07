"""The vocabulary every runtime harness in this package shares: the result shape, the two
banding rules, the seeds the panel runs, the runner that starts somebody else's code in a
process group of its own, and the verdict functions that turn one tool's numbers into a result.

Nothing here knows about pytest. All of it lived in `pytest_trace` until 2026-11-16, which is
how `rust_trace`, `go_trace`, `csharp_trace`, `java_host` and a dozen other modules came to
import the package's shared vocabulary out of the Python driver. Those imports worked and said
something false about the architecture, because a C# measurement does not depend on Python's,
and `indicators` reaches every one of them, so an edit to the Python driver's own imports could
stop every language's audit rather than one. `java_trace` crossed the god-file line in the same
week and was split the same way, so this is now the package's pattern: one module per subject,
and the subject of this one is the harness itself.

WHAT IS STILL OWED, stated rather than left for the next reader to find. Three names here are
spelled private and imported by other modules anyway: `_na` by nine of them, `_run_untrusted`
by eleven and `_first_line` by five. `jvm_coverage` imports two and renames them on the way in,
which is the smell showing through. They are public names wearing a private spelling, and
renaming them is a separate change from this move: doing both at once would bury a
five-hundred-line move inside a rename nobody could review.
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TypedDict

from l1_analyzer import disclosure, incomplete
from l1_analyzer.boundary import boundary
from l1_analyzer.environment import child_environment


class Reading(TypedDict):
    """One indicator's published reading: what it measured, how that grades, and the
    sentence saying what was read.

    Total, rather than `total=False`. Under a partial declaration a producer can ship a
    band with no details and nothing says so, which is how an indicator comes to publish
    a grade with no sentence naming what was looked for or where. The
    details line is the difference between a grade and a measurement, so it is required
    rather than optional."""
    value: float | int | str
    band: str
    details: str


class L1Result(Reading, total=False):
    """A reading, plus the fields only one path produces.

    SPLIT RATHER THAN ANNOTATED, because `NotRequired` does not survive this module's
    `from __future__ import annotations`. Reproduced on Python 3.13.0: with the future
    import, TypedDict counts a `NotRequired` field as required, since the annotation is a
    string and `__required_keys__` is computed without resolving it. mypy reads the source
    correctly, so the gate passed while the runtime disagreed and the test guarding this
    type's shape went red. `total=False` on a subclass is computed from the class rather
    than from an annotation, so it holds either way.
    """

    # The decision points a static pass enumerated, when a coverage share was attempted and
    # refused. Only that one path has it, and it is declared rather than smuggled in: the
    # type checker refused the key when `indicators` first set it, which is the check doing
    # its job on the day a count had been publishing itself as a percentage. A share and a
    # count are two numbers and they get two names.
    decision_points: float | int

    # HOW MANY TESTS THE RUNNER ITSELF REPORTED, where a tracer read that number to decide
    # the suite had run at all. A field and not a sentence, because the verdict reads it:
    # `run_panel.what_this_row_still_owes` tells a suite that executed without yielding a
    # reading from a suite that never executed, and the only other place the count existed
    # was inside `details`. Reading it back out of prose is the shape the register's own rule
    # forbids, and it is how a project's test named `test_timed_out` came to read as our
    # stopwatch. DevToys-app/DevToys reported 150 tests, passed every one, and its row said
    # DID NOT RUN; projectlombok/lombok reports 1,366 and would have said the same.
    #
    # Absent, rather than zero, where a runner words its summary in a way no tracer reads. A
    # zero would say the suite ran nothing, which is a claim about somebody's repository that
    # nothing established.
    tests_reported: int


@boundary
def _end_the_tree(pid: int) -> None:
    """End a late run and everything it started, by whichever handle this host offers.

    POSIX puts the children in a session of their own, so the process group is the handle.
    Windows ignores `start_new_session` and has no `killpg` at all, so `taskkill /T` walks the
    tree from the process id instead, which is the reach `killpg` had. Asked of the host rather
    than assumed: the unconditional call raised AttributeError from inside the timeout path, so
    a suite that ran long killed the analyzer rather than being recorded as having run long.
    """
    if hasattr(os, "killpg"):
        try:
            os.killpg(pid, signal.SIGKILL)
        # honest-code-allow: L1.21.8 - the process was already gone, which is the state the kill was for. There is no failure here to report to anyone
        except ProcessLookupError:
            return
        return
    taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
    subprocess.run([str(taskkill), "/T", "/F", "/PID", str(pid)],
                   capture_output=True, text=True, timeout=120, check=False)


# The exit status that means this harness ended the run at its own bound, and the status a
# child is handed back as when it exits that same number by itself. 124 is GNU `timeout`'s
# code and the convention the whole instrument reads; the second is outside the 0 to 255 a
# process can exit with, so nothing can forge it.
WE_STOPPED_IT = 124
CHILD_CHOSE_OUR_CODE = 1124


@boundary
def _launchable(command: list[str], env: dict[str, str]) -> list[str]:
    """The command with its program spelled so the platform can start it.

    WINDOWS ONLY, and unchanged everywhere else. npm installs `npx` as `npx.cmd`, and
    CreateProcess does not try PATHEXT the way a shell does, so a bare `npx` raised
    FileNotFoundError and took the whole audit with it, not just the reading. The name is
    resolved against the PATH the suite will be given, which is the PATH a shell would have
    searched. A name that resolves to nothing is passed through as written, so a missing
    program still fails exactly the way it always has.
    """
    if sys.platform != "win32" or not command:
        return command
    found = shutil.which(command[0], path=env.get("PATH"))
    return [found, *command[1:]] if found else command


@boundary
def _run_untrusted(command: list[str], cwd: Path, env: dict[str, str], timeout_seconds: float) -> subprocess.CompletedProcess[str]:
    """Run untrusted test code in a new process group; kill the whole group on
    timeout. Mirrors umbra.process.run_untrusted. Returncode 124 signals timeout.

    124 MEANS THIS HARNESS STOPPED THE RUN, AND NOTHING ELSE MAY CLAIM IT. The whole
    instrument reads that one integer to decide whether a reading is missing because of a
    limit of ours, and `jvm_coverage.stopped_by_us` says why that matters: a limit of ours is
    never an answer about the project. 124 is also what GNU `timeout` exits with, so a
    project whose own test script wraps anything in `timeout` hands back 124 on its own
    account, and until 2026-12-02 that was indistinguishable from our clock. angular/angular
    read "test suite timed out before coverage could be measured. It was allowed 3600s" with
    a verdict of WE STOPPED IT, over a whole measurement that took 1284 seconds, so no clock
    of ours had run out. The row moved a finding out of the project's column and into ours.

    A child that exits 124 by itself is therefore handed back as CHILD_CHOSE_OUR_CODE, with
    its real exit status written into the evidence, because the caller still has to know the
    run failed and must not be told we stopped it. No reader had to change: a code that is
    not 124 already means the run ended on its own.
    """
    # WHAT A STRANGER'S SUITE SEES OF THIS MACHINE. This read `{**os.environ, **env}` until
    # 2026-09-25, so every API key in the auditor's shell was one `os.environ` away from the
    # code being audited. See l1_analyzer.environment for what passes and why.
    full_env = child_environment(os.environ, env)
    process = subprocess.Popen(
        _launchable(command, full_env),
        cwd=str(cwd),
        env=full_env,
        # UTF-8, not the locale. `text=True` decoded with the console's code page, which is
        # cp1252 on a Windows machine, and vitest prints its marks in UTF-8: a byte cp1252
        # leaves undefined raised inside the reader thread and the run's whole output was lost.
        encoding="utf-8",
        errors="replace",
        # An empty stdin, named rather than inherited. A test that starts an interactive child
        # gets EOF and finishes, where an inherited stdin leaves that child waiting for an
        # answer nobody is there to type: github/spec-kit ran a test that starts PowerShell,
        # and on 2026-11-12 the pwsh it started had been alive for 82 minutes with the suite
        # waiting on it, which would have cost the whole timeout on each of six runs. What the
        # suite reads is now a thing this harness chose rather than whatever terminal, pipe or
        # closed descriptor the driver happened to be started with.
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout_seconds)
        if process.returncode == WE_STOPPED_IT:
            # The child chose the one code this harness reserves. Said in the evidence, so the
            # unfamiliar number in the row is explained by the row itself.
            return subprocess.CompletedProcess(
                command, CHILD_CHOSE_OUR_CODE, stdout or "",
                (stderr or "") + f"\nthe command exited {WE_STOPPED_IT} of its own accord, "
                f"which is the code this harness reserves for a run it stopped itself; "
                f"reported as {CHILD_CHOSE_OUR_CODE} so the two cannot be confused")
        return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
    except subprocess.TimeoutExpired:
        _end_the_tree(process.pid)
        process.kill()
        stdout, stderr = process.communicate()
        return subprocess.CompletedProcess(command, WE_STOPPED_IT, stdout or "",
                                           (stderr or "") + "\ntimed out")


def _interpreter(python_executable: str | None) -> str:
    """Resolve a bare interpreter override: the named path, or the analyzer's own. Used by
    the module-availability probe, which has no repo to auto-detect a venv from."""
    return python_executable or sys.executable


# venv layouts, in the order a target repo is most likely to use. The suite must run under
# the interpreter where the target package and its test deps are installed, not the one that
# happened to launch the analyzer, or coverage records nothing and every run fails.
_VENV_PYTHONS = (
    ".venv/bin/python", ".venv/bin/python3", "venv/bin/python", "venv/bin/python3",
    ".venv/Scripts/python.exe", "venv/Scripts/python.exe",
)


@boundary
def detect_target_interpreter(repo: Path) -> str | None:
    """The target repo's own venv interpreter, or None when it has none. This is what makes
    the audit directory-insensitive: the runtime result depends on the target's environment,
    not on where or how the analyzer was launched."""
    for rel in _VENV_PYTHONS:
        candidate = repo / rel
        if candidate.exists():
            return str(candidate)
    return None


def resolve_interpreter(repo: Path, python_executable: str | None) -> tuple[str, str]:
    """(interpreter, provenance) for running the target suite. Precedence: an explicit
    override, then the target repo's own venv, then the analyzer's interpreter. The
    provenance string is surfaced in the result so which interpreter ran is never hidden."""
    if python_executable:
        return python_executable, f"--python {python_executable}"
    detected = detect_target_interpreter(repo)
    if detected:
        return detected, f"target venv {detected}"
    return sys.executable, f"the analyzer's own interpreter {sys.executable}"


# Version managers that expose a per-directory `<manager> which <tool>`, honoring the repo's
# version file (.ruby-version / .tool-versions / .java-version). Unlike nvm (shell-resident),
# these are real binaries, so we ask them directly instead of trusting PATH order - which a
# homebrew ruby/java ahead of the shim would otherwise silently win.
_SHIM_MANAGERS = ("mise", "rbenv", "asdf", "jenv")


def resolve_via_shim(repo: Path, tool: str, timeout_seconds: float) -> tuple[str | None, str]:
    """(resolved path, provenance) for `tool` as a version manager pins it for this repo dir,
    or (None, "") when no manager resolves it (caller falls back to the ambient runtime). This
    defeats PATH-shadowing: it uses the manager's own resolution, not whatever is first on PATH.
    A manager that does not manage `tool` (jenv for ruby, rbenv for java) simply fails and is
    skipped."""
    for manager in _SHIM_MANAGERS:
        if shutil.which(manager) is None:
            continue
        probe = _run_untrusted([manager, "which", tool], cwd=repo, env={},
                               timeout_seconds=min(timeout_seconds, 30))
        path = _first_line(probe.stdout).strip()
        if probe.returncode == 0 and path.startswith("/") and Path(path).exists():
            return path, f"{manager} which {tool}"
    return None, ""


@boundary
def _module_available(module: str, python_executable: str | None) -> tuple[bool, str]:
    """Whether `import module` succeeds in the interpreter that will run the suite, and why
    it did not.

    The interpreter is the analyzer's own by default, or the one `python_executable` names.

    The reason travels with the answer because a bare False conflated two repairs. A caller
    told only "unavailable" said "needs pytest and coverage.py in the target environment",
    which sends a reader to install a package when the interpreter they named would not
    start at all."""
    interpreter = _interpreter(python_executable)
    try:
        result = subprocess.run(
            [interpreter, "-c", f"import {module}"],
            capture_output=True, text=True, timeout=30, check=False,
        )
    except (subprocess.SubprocessError, OSError) as error:
        return False, f"the interpreter {interpreter} could not be run: {error}"
    if result.returncode == 0:
        return True, ""
    return False, f"{module} is not importable in {interpreter}"


def coverage_band(pct: float) -> str:
    """The published L1.19 band: strictly above 90 is Healthy, at or above 60 is Not
    Healthy, below that is Slop. One rule for every language, because comparing languages
    is what the meter claims to do, and eight copies of a threshold is eight places for
    one language to start grading the same evidence differently from the rest."""
    return "Healthy" if pct > 90 else ("Not Healthy" if pct >= 60 else "Slop")


# How many randomized-order runs L1.20 makes. Five is the registered number, which is what the
# panel of record uses, and PANEL_SEEDS can only ask for fewer.
#
# PANEL_SEEDS exists because a repair pass and a measurement pass ask different questions. While
# the harness is still being taught to run somebody else's suite, the question is only whether
# that suite executes, and five runs answer it five times over: 55 Python repositories at two in
# flight came to days of wall clock, most of it spent re-running suites that had already proved
# they run. The authoritative panel re-runs every row serially on a quiet host, because a
# determinism figure taken under contention records our own load as the project's flakiness, and
# that run leaves this unset.
#
# Read when it is asked for rather than at import, so a run can be started with it and nothing
# has to be rebuilt. A value that is not a count of runs is refused rather than ignored, because
# a typo that silently restored the default would publish five runs' worth of cost against one
# run's worth of evidence, or the reverse, with nothing on the row to say which.
PUBLISHED_SEEDS = 5
_SEEDS = "PANEL_SEEDS"


def panel_seeds() -> int:
    """How many randomized-order runs this pass makes: the registered five, or what PANEL_SEEDS
    says.

    Every caller takes `min(runs, panel_seeds())`, so a repair pass can ask for fewer runs than
    the registration and cannot ask for more. A short run is not a reading, and
    `determinism_band` below is what stops it being read as one."""
    asked = os.environ.get(_SEEDS)
    if asked is None:
        return PUBLISHED_SEEDS
    if not asked.isdigit() or int(asked) < 1:
        raise incomplete.refuse(
            "L1.20 test determinism",
            f"{_SEEDS} was set to {asked!r}, which is not a number of runs")
    return int(asked)


def determinism_band(passing: int, runs: int) -> str:
    """The published L1.20 band: every run clean is Healthy, exactly one short is Not
    Healthy, worse is Slop. The caller refuses a zero denominator before it reaches here,
    since zero clean out of zero satisfies "every run passed" and would band Healthy.

    No band at all for fewer runs than the registration published. One clean run out of one
    satisfies "every run passed" and would band Healthy off a fifth of the evidence, and a
    reader comparing a column of bands has no way to see how many runs stood behind each one.
    The count is still reported, because a repair pass needs to know the suite executed; the
    band is what would claim it is comparable with its neighbours."""
    if runs < PUBLISHED_SEEDS:
        return "n/a"
    return "Healthy" if passing == runs else ("Not Healthy" if passing == runs - 1 else "Slop")


class RunWords(TypedDict):
    """The vocabulary one language uses for a determinism run.

    Data, not behaviour. Java randomizes by seed, so run three is seed three; `dotnet test`
    has no seed CLI and varies by scheduler, so run three is just run three. A C# reader
    must not be told about seeds. The words differ and the RULES do not, which is why the
    words travel as a value and the rules live in one function."""
    unit: str            # what one attempt is called: "run", "seed"
    timed_out: str       # what a timed-out attempt is called: "a randomized run timed out"
    no_runs: str         # the sentence for zero attempts
    describe: str        # the tail of the details line, after "N of M "
    build_failed: str    # the sentence for a run whose tests all passed and whose build did not


def determinism_tally(outcomes: Iterable[tuple[int, str]], words: RunWords,
                      ran_tests: Callable[[str], bool],
                      summarise: Callable[[str], str],
                      why_it_did_not_run: Callable[[int, str], str],
                      failures: Callable[[str], bool], *,
                      timeout_seconds: float) -> L1Result:
    """L1.20 from a sequence of finished runs. No I/O, so it can be asserted as a value.

    C# and Java spelled this out separately and the two were byte-identical statement for
    statement, differing only in their parameter name and their strings. L1.13 found it,
    on the first measurement of this package that indicator has ever produced.

    The count comes from the outcomes rather than from a requested number of runs, so the
    value reports what actually happened. No outcomes at all is n/a: zero clean out of zero
    satisfies "every run passed" and would band Healthy, which is the zero-denominator lie
    this package exists to refuse.

    `outcomes` is consumed lazily, so a caller may hand over a generator that runs the
    suite one attempt at a time. Returning on the first terminal outcome is then what stops
    the remaining attempts from each burning a full timeout.

    Five languages, one tally, since 2026-09-01. C# and Java came first, in August, and the
    note here said Go, JavaScript and Ruby were not this shape and that forcing them in
    would need a callback per message. The note was half right and the half it got wrong
    cost a day: when every timeout refusal in this package learned to name the seconds it
    allowed, this one rule had to be edited in five places by hand.

    `failures` is what separates a flaky suite from a broken build, and it has to come from
    the caller because only the caller can read its own runner's evidence. An exit code
    alone cannot tell them apart: a multi-module build whose tested module passes and whose
    next module fails to compile exits non-zero with every test green.

    What the three needed was two things. A word for what a timed-out attempt is called,
    because "a randomized run timed out" and "a seed timed out" are different sentences
    about one event. And the reason a suite did not run, read from the outcome rather than
    fixed in advance, because Ruby quotes the exit code and the runner's first line while
    Java knows the sentence before it looks. The second is the same kind of parameter
    `summarise` already was.

    `why_it_did_not_run` NAMES the wall; it does not have to prove it, because this function
    appends the proof itself. That clause used to read "a language that knows the answer in
    advance passes a reader that ignores what it is given", and three languages took it up:
    Go and JavaScript still pass `lambda _returncode, _output:` and C# did until 2026-11-11,
    so eleven of its 22 rows said only "no test project built or executed" against five
    unrelated walls. Evidence a caller may decline is evidence a caller declines, and the same
    defect was repaired on the coverage path the day before and left live here. So the tally
    adds the tool's own last lines after the caller's sentence, and a reader that ignores its
    argument can no longer produce a row that proves nothing."""
    passing = 0
    made = 0
    failing: list[str] = []
    for returncode, output in outcomes:
        made += 1
        if returncode == 124:
            return _na(f"{words['timed_out']} ({words['unit']} {made}); determinism "
                       "not measured" + disclosure.timeout_note(timeout_seconds))
        if not ran_tests(output):
            said = disclosure.tail(output, "")
            return _na(f"the suite did not run ({words['unit']} {made}: "
                       f"{why_it_did_not_run(returncode, output)}); determinism not measured"
                       + (f": {said}" if said else ""))
        if returncode == 0:
            passing += 1
        elif failures(output):
            failing.append(f"{words['unit']} {made}: {summarise(output)}")
        else:
            # The tests ran and none of them failed, and the build still exited non-zero.
            # That is a broken build, not a flaky suite, and PREREGISTRATION.md section 2.4
            # rules on it: a repository whose suite cannot be run, naming a broken build, is
            # recorded as such and excluded from L1.20 rather than scored.
            #
            # Measured on alibaba/arthas, 2026-11-07: 31 tests ran in every one of five
            # seeds with no failures and no errors, one later module failed to compile, and
            # this read 0/5. Maximal flakiness, about a suite that passed every time.
            return _na(f"{words['build_failed']} ({words['unit']} {made}: "
                       f"{summarise(output)}); determinism not measured")

    if made == 0:
        return _na(words["no_runs"])
    details = f"{passing} of {made} {words['describe']}"
    if failing:
        details += f"; runs with failures: {'; '.join(failing[:3])}"
    if made < PUBLISHED_SEEDS:
        # Said as well as withheld. A band of n/a beside a value of 3/3 is a reader's
        # question, and this is its answer.
        details += (f"; no band: {made} of the published {PUBLISHED_SEEDS} randomized runs "
                    "were made, which is fewer than the bands are defined over")
    return {"value": f"{passing}/{made}", "band": determinism_band(passing, made), "details": details}


def _na(reason: str) -> L1Result:
    return {"value": "n/a", "band": "n/a", "details": reason}


def coverage_verdict(*, covered: int | None, total: int | None, returncode: int,
                     timeout_seconds: float, no_report: str, nothing_to_cover: str,
                     how: str, toolchain: str, said: str,
                     lines: tuple[int, int] | None, a_test_ran: bool | None) -> L1Result:
    """L1.19 from a finished run: the share of decisions the tests reached, or why not.

    One function for every language, rather than one per runner. All seven ask the same
    four questions in the same order. Did the suite time out. Did the coverage tool write a report at all.
    Did it find anything with a branch in it. What share was covered, and what band is that.

    What differed was the words and one piece of arithmetic. Java's tool reports covered and
    MISSED, so the total is their sum, while C#'s reports covered and VALID, where valid is
    already the total. So the caller does its own extraction and hands over a pair that
    already means the same thing everywhere.

    Absence and zero are separate cases and have to stay separate: `covered=None` means the
    tool wrote no report, which is a build that does not include it, and `total=0` means it
    ran and found nothing with a branch in it. They send a reader to different repairs.

    A failing suite still reports its coverage, and says the suite failed. The number is true
    either way, and coverage from a red suite is not the same evidence as coverage from a
    green one.

    Every sentence is the caller's, because only the caller knows which tool it ran and what
    a reader should do about it. Nothing here is defaulted: a runner that forgets to name its
    tool is refused rather than handed a generic sentence nobody can act on. `timeout_seconds`
    is that same kind of fact and is required for the same reason: the refusal below names
    the number it allowed, and a runner that did not say what it allowed cannot.

    `said` is the last lines the tool printed, and it is appended to the two refusals that
    would otherwise name an outcome and keep no evidence for it. 68 of the 75 C# repositories
    in the Paper A panel refused here with "no Cobertura report was written ... so the suite
    did not build or ran no tests", a sentence that offers two causes and distinguishes
    neither, and nothing on the row said which.

    It carries no default, for the same reason nothing else here does. An empty default would
    absorb a runner that forgot to pass its output and print the old evidence-free sentence,
    which is the exact failure this argument exists to end. A runner whose tool printed nothing
    passes the empty string and has then said so.

    `lines` is the (covered, total) LINE pair from the same report, or an explicit None from a
    runner whose tool does not report one. No default, so a runner that could supply it and
    forgot is a type error rather than a row that quietly lacks the number criterion 6
    needs.

    `a_test_ran` is whether the runner's own output showed a test executing, and it is the
    only thing standing between a report and a published figure. A coverage report exists
    whenever the tool was loaded, not whenever a suite ran, so a share computed from one says
    nothing about testing unless something was tested. Two rows proved it on 2026-11-11:
    ChromeDevTools/chrome-devtools-mcp published 43.8 per cent and Slop over 16 branches of a
    build script that failed, and styled-components published 100 per cent and Healthy over 4
    branches of a 50,000-line project, because the coverage tool had wrapped a task runner and
    measured its shim scripts. Both read as findings about those projects.

    None means the runner cannot tell, which is a different answer from False and is not
    treated as a refusal: a language whose tool prints no run summary keeps its previous
    behaviour and says so. `determinism_tally` has taken the same predicate since it was
    written, which is the precedent."""
    if returncode == 124:
        return _na("test suite timed out before coverage could be measured"
                   + disclosure.timeout_note(timeout_seconds))
    shown = f": {said}" if said else ""
    # Before the report is read at all. A figure from a run where nothing was tested is not a
    # low figure, it is no figure, and the band would publish it as Slop.
    if a_test_ran is False:
        return _na("no test ran, so any coverage report describes what was loaded rather "
                   f"than what was tested ({how}; ran under {toolchain}){shown}")
    if covered is None or total is None:
        return _na(f"{no_report}{shown}")
    if total == 0:
        return _na(f"{nothing_to_cover}{shown}")
    share = covered / total * 100
    suite = "suite passed" if returncode == 0 else f"suite exit {returncode}"
    # The LINE pair in the same sentence as the branch pair, because falsification criterion 6
    # compares decision-space coverage against line coverage and section 3.6 claims the line
    # figure overstates verification by at least 2x. Both come from one report, so carrying
    # one and not the other would cost a second pass over 300 repositories. The counts sit in
    # the details prose because that is where this function already puts the branch counts,
    # and the spelling is fixed so a reader parses one documented pattern.
    said_lines = f"; lines {lines[0]}/{lines[1]}" if lines else ""
    return {"value": round(share, 1), "band": coverage_band(share),
            "details": f"{covered}/{total} decision branches exercised by tests "
                       f"({how}; {suite}; ran under {toolchain}){said_lines}"}


# A terminal control sequence: ESC, `[`, parameters, and the letter that ends it. Colour is
# the one runners print, and it is the only kind this needs to remove.
_ESCAPE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def without_escapes(text: str) -> str:
    """The text a runner printed, without its terminal colour codes.

    A runner's output is quoted into published details, and a quoted line went out on
    2026-11-12 as `\\x1b[32m✓\\x1b[39m ...`: vitest colours on Windows whether or not a
    terminal is attached. The harnesses ask for no colour, and this is what keeps the
    sentence clean when a runner does not listen."""
    return _ESCAPE.sub("", text)


def _first_line(text: str) -> str:
    for line in without_escapes(text or "").splitlines():
        if line.strip():
            return line.strip()[:200]
    return "no output"
