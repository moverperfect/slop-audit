"""Runtime harness for the two L1 indicators that require executing the test
suite rather than reading it statically:

- **L1.19 decision-space coverage** - the fraction of enumerable decision
  branches exercised by at least one test, obtained by running the suite under
  coverage.py branch tracing (`coverage run --branch`). coverage.py's branch
  totals (`covered_branches` / `num_branches`) are the enumeration and the
  execution trace in one pass.
- **L1.20 test determinism** - the number of randomized-order suite runs (out of
  five) in which every test passes, per pytest-randomly seeds.

The pytest-under-coverage recipe and the process-group timeout kill mirror the
sibling Slop Audit instrument Umbra (`umbra/src/umbra/structural.py::run_coverage`
and `umbra/src/umbra/process.py::run_untrusted`). Umbra applies the recipe per
(module, test file); here the same recipe runs against a whole repository.

Following the same discipline, every path returns an explicit *not measured*
reason rather than a guessed number. Python-only for now (pytest + coverage.py);
other languages report n/a.

Both indicators run the SAME suite, so they invoke it through one list of arguments
(`pytest_arguments`). They did not, and that is the defect this module was repaired for on
2026-11-11: the flags lived in two functions, L1.19 learned three of them and L1.20 learned
none, so mingrammer/diagrams reported 84.3 per cent branch coverage and refused determinism
one minute later with `Interrupted: 1 error during collection`. Anything the harness learns
about running somebody else's suite belongs in that one list, or the two indicators drift
apart again.

There is no single invocation that works on every project, so where one refuses ours the
harness runs it the way the project expects and says so in the provenance. See
`refused_arguments`: 3b1b/manim parses `sys.argv` in its own conftest and rejects pytest's
flags outright.

Note: L1.19 and L1.20 execute the target repository's test suite, i.e. they run
untrusted code. Execution happens in a new process group with a hard timeout
(passed in explicitly by the caller) so a hung or runaway suite is killed.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from collections import Counter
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
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)],
                   capture_output=True, text=True, timeout=120, check=False)


@boundary
def _run_untrusted(command: list[str], cwd: Path, env: dict[str, str], timeout_seconds: float) -> subprocess.CompletedProcess[str]:
    """Run untrusted test code in a new process group; kill the whole group on
    timeout. Mirrors umbra.process.run_untrusted. Returncode 124 signals timeout.
    """
    # WHAT A STRANGER'S SUITE SEES OF THIS MACHINE. This read `{**os.environ, **env}` until
    # 2026-09-25, so every API key in the auditor's shell was one `os.environ` away from the
    # code being audited. See l1_analyzer.environment for what passes and why.
    full_env = child_environment(os.environ, env)
    process = subprocess.Popen(
        command,
        cwd=str(cwd),
        env=full_env,
        text=True,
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
        return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
    except subprocess.TimeoutExpired:
        _end_the_tree(process.pid)
        stdout, stderr = process.communicate()
        return subprocess.CompletedProcess(command, 124, stdout or "", (stderr or "") + "\ntimed out")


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


_COLLECTED = re.compile(r"(\d+) error(?:s)? (?:in|during collection)")
_COLLECT_ERRORS = re.compile(r"Interrupted: (\d+) error")

# One line of pytest's short summary, and what it is about. `ERROR tests/test_a.py` is a
# module that would not import; `ERROR tests/test_a.py::Case::test_b` is one test whose
# fixtures failed. The count of modules has to read the first and not the second.
_ERROR_LINE = re.compile(r"^ERROR\s+(\S+)", re.MULTILINE)


def collection_losses(output: str) -> int:
    """How many test modules pytest could not import, read from its own summary.

    Counted from the lines that NAME a module, not from the total in the counts line. The
    counts line adds up every error pytest had, and a test whose fixtures fail is an error
    too: khoj-ai/khoj needs a database this machine has not got, so 176 tests errored in
    setup, every module imported cleanly, and the row said "176 test module(s) did not
    import". A disclosure that invents a cause is worse than no disclosure, because a reader
    acts on it - and the repair it pointed at, installing 176 packages, does not exist.

    The counts line is still the fallback, for a session pytest abandoned before it printed a
    summary at all. That is the shape `Interrupted: 8 errors during collection` names, and
    there the whole count IS collection.

    pytest aborts the WHOLE session when any one module fails to import, so a project with
    200 working modules and 2 broken ones produced no coverage at all. Twelve Python rows of
    the Paper A panel refused that way, microsoft/autogen on 8 modules and agno-agi/agno on
    264. `--continue-on-collection-errors` lets the rest run, and this number is what the row
    must then disclose: a share measured over the modules that imported is not a share over
    the suite, and the difference has to be visible rather than inferred.

    Zero when pytest collected everything, which is the ordinary case.
    """
    # Whether pytest listed its errors at all is the question, not whether any of them was a
    # module. khoj-ai/khoj listed 176, every one of them a test whose fixtures wanted a
    # database, and a first version of this read "no modules" as "nothing listed" and fell
    # through to the counts line, which said 176 again.
    listed = _ERROR_LINE.findall(output)
    if listed:
        return len({target for target in listed if "::" not in target})
    found = _COLLECT_ERRORS.search(output) or _COLLECTED.search(output)
    return int(found.group(1)) if found else 0


_MISSING = re.compile(r"No module named '([A-Za-z0-9_]+)")

# The WHOLE name pytest could not import, dots and all, where `_MISSING` above keeps only the
# top-level part on purpose so that `google.genai` and `google.auth` do not read as two gaps.
# `repaired_arguments` needs the dots: "No module named 'tests.unit'" is a test package that
# prepend cannot import and importlib can, while "No module named 'test_skill_loading'" is a
# bare sibling import that importlib is what BREAKS. The two call for opposite repairs and the
# stripped name cannot tell them apart, which is how the first draft of that repair could
# never have fired.
_MISSING_WHOLE_NAME = re.compile(r"No module named '([A-Za-z0-9_.]+)")

# How many missing module names a row carries. A suite that lost 78 modules names a handful
# of packages, because one absent dependency takes a dozen test files down with it, and the
# first few are the repair. Five, the same number of lines `disclosure.tail` keeps.
_NAMES = 5


def missing_imports(output: str) -> list[str]:
    """The packages pytest said it could not find, most-mentioned first, with their counts.

    A row that says "78 test module(s) did not import" and stops is a count without a cause,
    and the two causes a reader has to separate look identical from the outside: a project
    whose suite needs a GPU this machine has not got, and a project whose dependencies we
    failed to install. coqui-ai/TTS said `No module named 'torch'` 23 times on 2026-11-11 and
    nothing on its row said so, while the row read 0.0 per cent and banded Slop.

    The top-level name only, so `google.genai` and `google.auth` do not read as two unrelated
    gaps when one `pip install` answers both.

    Empty when pytest named no missing module, which is the case where the import failed for
    some other reason and `disclosure.tail` is already carrying the last lines it printed.
    """
    counted = Counter(_MISSING.findall(output))
    return [f"{name} ({count})" for name, count in counted.most_common(_NAMES)]


_UNRECOGNISED = re.compile(r"unrecognized arguments?:\s*([^\n]*)"
                           r"|(?:no such|unrecognized) option:?\s*(\S+)", re.IGNORECASE)


def refused_arguments(output: str, arguments: Iterable[str]) -> list[str]:
    """Which of the arguments we passed the run said it did not know.

    A project is allowed to read the command line itself, and one in the panel does. 3b1b/manim
    ships a conftest that hands `sys.argv` to its own argparse, so pytest's own flags come back
    as `__main__.py: error: unrecognized arguments: --continue-on-collection-errors
    --import-mode=importlib`, argparse raises SystemExit, and pytest reports an internal error.
    The suite is fine; the invocation is ours.

    The same message comes from a project that pins an old pytest. `--import-mode=importlib`
    arrived in pytest 6 and `--continue-on-collection-errors` in pytest 3, so a repository
    whose lock file predates them refuses them in exactly these words.

    Only the arguments WE passed are returned, matched against the list the caller holds, so a
    message naming a flag the project's own settings added is not read as ours to drop.

    Empty when the run named none, which is every ordinary failure. A caller that retries on an
    empty list would run the suite twice for nothing.
    """
    named = " ".join(part for found in _UNRECOGNISED.finditer(output)
                     for part in found.groups() if part)
    if not named:
        return []
    return [argument for argument in arguments
            if argument.startswith("-") and argument in named.split()]


# The options in `pytest_arguments` whose value is a separate word. Dropping `-p` and leaving
# `no:cacheprovider` behind hands pytest a positional argument, which it reads as a test path
# and refuses with a usage error: a second failure caused by the repair for the first.
_CARRIES_A_VALUE = ("-p",)


def without(arguments: list[str], dropped: Iterable[str]) -> list[str]:
    """`arguments` less the ones the run refused, and less the values they carry.

    Named so both indicators drop the same things the same way, and written as a walk rather
    than a filter because an option and its value are one argument in two words."""
    refused = set(dropped)
    kept: list[str] = []
    skip = False
    for argument in arguments:
        if skip:
            skip = False
            continue
        if argument in refused:
            skip = argument in _CARRIES_A_VALUE
            continue
        kept.append(argument)
    return kept


def ran_without(dropped: Iterable[str]) -> str:
    """What the provenance must say when the harness dropped flags the run refused.

    It goes in the provenance rather than beside the number, because provenance is already the
    field that says how the suite was run, and a reading taken under different flags from its
    neighbours is exactly what a reader comparing two rows has to be told."""
    named = ", ".join(dropped)
    return f"; run again without {named}, which this project refused" if named else ""


# What a run says when OUR invocation stopped the suite rather than the project, and the pytest
# argument that answers each complaint. A table, because the harness had learned exactly one of
# these and had learned it as a branch: `refused_arguments` reads "unrecognized arguments" and
# drops what the project would not take. Everything else our own invocation can do to somebody
# else's suite had nowhere to go, so the next symptom meant another branch written into two
# functions that had already drifted apart once.
#
# `redirected stdin is pseudofile` is pytest's own sentence for a suite that reads stdin while
# it imports. Under its default capture pytest hands the suite a stand-in with no file
# descriptor, so `sys.stdin.fileno()` raises and the module never loads. Measured on
# sqlmapproject/sqlmap, 2026-11-12: 107 of its 113 test modules refused to import and 94 tests
# ran, over 6.1 per cent of its branches. The same checkout with `-s` ran 2716 tests. The 94 was
# ours, and the row read it as the repository's.
#
# `-s` is added on the symptom rather than passed to every repository, because it turns off
# capture, and the whole of a chatty suite's output then has to be held in memory by the driver
# that reads it.
_REPAIRS = (
    ("redirected stdin is pseudofile", "-s",
     "the suite reads stdin while importing, which pytest's own capture refuses"),
    # PYTEST HAS TWO WORDINGS FOR THIS AND WE MATCHED ONE. A suite that calls `sys.stdin.read()`
    # while pytest imports it gets "reading from stdin while output is captured! Consider using
    # `-s`." where one that asks the file for its descriptor gets "redirected stdin is
    # pseudofile, has no fileno()". Both are the same refusal by pytest's capture and both are
    # answered by `-s`, and matching only the second meant the first ran the suite to no
    # purpose and reported a project whose tests never ran. Found on 2026-11-13 by a fixture
    # built to reach the repair bound, which read stdin and was never offered the repair.
    ("reading from stdin while output is captured", "-s",
     "the suite reads stdin while importing, which pytest's own capture refuses"),
)

# Where a project keeps its own test suite, when collecting the whole tree killed the session.
_TEST_FOLDERS = ("tests", "test")

# How many times this harness will repair its own invocation before it stops.
#
# Once was the bound, and it was not stated: a project needing two repairs got one, and the row
# then carried its own refusal as though the project had made it. 3b1b/manim refuses our flags
# AND reads stdin while importing, which is two, and `_REPAIRS` can only grow. Three, because
# each repair costs one more run of somebody else's suite and the table holds two entries beside
# the flags the project refused.
#
# A bound of ours is never the project's answer, so when the run still wants repairing and we
# stop, the row says we stopped. See `repairs_exhausted`.
_MOST_REPAIRS = 3


def repairs_exhausted(bound: int) -> str:
    """What the provenance says when the run still wanted repairing and we stopped trying."""
    return (f"; this harness repaired its own invocation {bound} times and stopped there, "
            "which is our bound and not this project's answer")


def repaired_arguments(output: str, arguments: Iterable[str],
                       repo: Path) -> tuple[list[str], str]:
    """(arguments to add, what the provenance must say) for a run our own invocation stopped.

    Empty when the run named no symptom in the table, which is every ordinary run. A caller
    that retried on an empty list would run the suite twice for nothing, which is the rule
    `refused_arguments` already keeps.

    Nothing already held is added again, so a caller may hand over the arguments it is using
    and retry five seeds without its command line growing on each one.

    The last repair is a path rather than a flag. A file named `test_something.py` that is a
    script rather than a test calls `sys.exit` while pytest imports it, and SystemExit reaching
    pytest's main loop ends the whole session with an internal error: no test runs, in either
    indicator. OpenBMB/VoxCPM ships three of them in `scripts/` and seven real test modules in
    `tests/`, and both of its rows said only "pytest hit an internal error". So the retry
    collects the folder the project keeps its suite in, which is the suite its own CI runs, and
    the provenance says that is what was collected.
    """
    held = set(arguments)
    added: list[str] = []
    said: list[str] = []
    for symptom, argument, why in _REPAIRS:
        if symptom in output and argument not in held:
            added.append(argument)
            said.append(f"{argument} ({why})")
    # Our import mode, asked of the run rather than chosen in advance. A dotted name pytest
    # could not import is a test package: `tests.unit` with no `__init__.py` is a namespace
    # package, prepend refuses it, and importlib imports it. A bare name is the opposite case
    # and must not fire this, because importlib is what breaks a sibling import. See
    # `pytest_arguments` for the measurement on shareAI-lab/learn-claude-code that moved this
    # out of the fixed list.
    if "--import-mode=importlib" not in held and any(
            "." in name for name in _MISSING_WHOLE_NAME.findall(output)):
        added.append("--import-mode=importlib")
        said.append("--import-mode=importlib (a dotted test package pytest could not import "
                    "under its own default mode, which prepend refuses and importlib reads)")
    if "INTERNALERROR" in output:
        for folder in _TEST_FOLDERS:
            if (repo / folder).is_dir() and folder not in held:
                added.append(folder)
                said.append(f"{folder}/ alone (collecting the whole tree raised SystemExit "
                            "from a file named like a test, which ends pytest's session)")
                break
    return added, (f"; run again with {', '.join(said)}" if said else "")


def uncollected_note(uncollected: int, output: str, consequence: str) -> str:
    """What a row owes its reader when part of the suite never loaded, or nothing.

    One sentence for both indicators. L1.19 reports a share and L1.20 reports five runs, so
    the consequence differs by a clause and the rest is the same fact about the same run;
    written twice, one of them would learn the module names and the other would not, which is
    how the two came to invoke pytest differently in the first place.

    Silent when the whole suite loaded, which is the ordinary case and the rule every note in
    `disclosure` keeps: a note on every result is one a reader learns to skip.
    """
    if not uncollected:
        return ""
    return f"; {uncollected} test module(s) did not import, {consequence}" + missing_note(output)


# One line of pytest's short summary about a single test rather than a module:
# `ERROR tests/test_a.py::Case::test_b` is one test whose fixtures would not set up.
# `collection_losses` deliberately does not count these, because a test that cannot set up is
# not a module that cannot import and the two send a reader to different repairs. Nothing then
# said how many there were.
_ERRORED_TEST = re.compile(r"^ERROR\s+(\S+::\S+)", re.MULTILINE)


def setup_losses(output: str) -> int:
    """How many individual tests pytest could not even start, read from its own summary.

    A test that errors in setup never ran, so no branch of the code it was written for is
    covered, and the share the row publishes is a share over the tests that did start.
    khoj-ai/khoj is the measured case: 176 of its tests want a database this host has not got,
    every module imported cleanly, and the row read 0.5 per cent of 2,992 branches with
    nothing beside it to say that 176 tests never started. A number like that reads as a
    finding about the repository's tests.

    Zero when every test that was collected ran, which is the ordinary case.
    """
    return len(set(_ERRORED_TEST.findall(output)))


def errored_note(errored: int) -> str:
    """What a row owes its reader when tests were collected and could not start, or nothing.

    In the provenance, for the reason `missing_note` gives: that field already says how the
    suite was run, and how many of its tests never got as far as running is part of how it ran.
    """
    if not errored:
        return ""
    return (f"; {errored} test(s) errored before running, so this is over the tests that "
            "started")


def missing_note(output: str) -> str:
    """The packages to install, for the provenance, or nothing.

    In the PROVENANCE and not beside the number, for the reason `ran_without` gives: that
    field already says how the suite was run, and which of its dependencies were absent is
    part of how it ran. Keeping it there also leaves `_coverage_verdict` taking the count it
    has always taken, so the three callers that pass a count still do."""
    named = missing_imports(output)
    return f"; packages pytest could not find: {', '.join(named)}" if named else ""


def _stop_their_coverage(pytest_cov_installed: bool) -> list[str]:
    """`--no-cov`, but only where pytest-cov is installed to understand it.

    It belongs on BOTH runs and sat on one. A repository with `--cov-fail-under` in its
    pytest settings exits 1 when every test passes and the share is short, so L1.20 counted a
    clean run as a failed one and read flakiness off a threshold the project set for itself.

    Reported by an adopter on 2026-08-28. A repository with `--cov` in its pytest settings
    starts a second coverage session inside the one we start; theirs wins, ours records
    nothing, and we published 0.0. Their real branch coverage was 84.4 per cent. Turning on
    coverage is the practice we ask for, so we were punishing it.

    Asked rather than assumed, because passing the flag to a pytest without the plugin is an
    unknown argument and the whole run dies on a usage error. That is what the first version
    of this fix did, and it turned a wrong number into no number at all.

    Told, not asked. Reaching for the probe here meant a test could only cover both answers
    by replacing a name inside this package, which is the shape this repository refuses:
    such a test asserts against its own stand-in and passes when the real thing is broken.
    The caller does the probe and hands in what it found."""
    return ["--no-cov"] if pytest_cov_installed else []


def pytest_arguments(pytest_cov_installed: bool) -> list[str]:
    """How this harness invokes pytest. One list, for both indicators.

    There were two lists, written out in two functions, and they disagreed. L1.19 learned
    `--continue-on-collection-errors`, `--import-mode=importlib` and `--no-cov`; L1.20 was
    never given any of them. So the two indicators ran the same suite two different ways, and
    the repair that made 34 coverage rows measurable left every one of those repositories
    reporting "the run was interrupted" for determinism.

    Measured on mingrammer/diagrams, 2026-11-11: coverage read 84.3 per cent while
    determinism refused at seed 2 with `Interrupted: 1 error during collection`. One suite,
    one machine, one minute apart.

    The flags, and what each one is for:

    `-q`, so the output a refusal quotes is the suite's own reason rather than a progress bar.

    `-p no:cacheprovider`, so the run writes no `.pytest_cache` into somebody else's clone.

    `--continue-on-collection-errors`, because pytest abandons the whole session over one
    unimportable module. The count of modules lost is disclosed on both rows.

    `--no-cov`, where the project ships pytest-cov. See `_stop_their_coverage`.

    `--import-mode` IS NOT HERE, and that is the correction of 2026-11-13. It was fixed at
    `importlib`, because prepend refused eleven rows with "No module named 'tests.unit'",
    which is a fact about our invocation. Fixing it the other way has the mirror-image cost
    and it reached the data: under importlib pytest does not put a test file's own directory
    on sys.path, so a test importing a sibling test module by bare name cannot import at all.
    shareAI-lab/learn-claude-code, one clone and two runs a minute apart at 7226f555: our
    flags gave "2 failed, 491 passed, 1 error", the project's own default gave "2 failed, 497
    passed" and no error. It ships no pytest settings of any kind, so prepend is how it runs
    itself. We lost six of its tests and manufactured the one collection error its row then
    reported as the project's, with "packages pytest could not find: test_skill_loading".

    Neither mode is safe as a fixed choice, so the choice is not fixed: the suite runs the
    way the project runs it, which is pytest's default unless the project's own settings say
    otherwise, and `repaired_arguments` adds `--import-mode=importlib` on the evidence of a
    dotted name that prepend could not import. A row's provenance therefore names the mode
    whenever it is not the project's own: absent means we changed nothing.
    """
    return ["-q", "-p", "no:cacheprovider",
            "--continue-on-collection-errors",
            *_stop_their_coverage(pytest_cov_installed)]


# A folder under the project's own test directory, when the whole tree cannot be collected in
# one process.
#
# K-Dense-AI/scientific-agent-skills refuses a whole-tree run in its own conftest, because its
# 155 skills each ship a `scripts/_common.py` and one process can only import one of them. It
# names the invocation it wants, one folder at a time, and that is the suite: both indicators
# recorded "pytest usage or collection error" and no number at all. We do not edit their guard.
#
# The trigger is what the run did, not which repository it was. A whole-tree run that executed
# no test at all, against a test directory holding folders, is the shape; a repository whose
# tree collects normally never reaches this and pays nothing.
#
# One folder is enough. A floor of two was a bound of ours, and the rule is whether the project
# keeps its tests in folders, not whether it keeps them in more than one: a project that refuses
# a whole-tree collection and has a single folder under `tests/` would have been left with its
# own refusal on the row, which reads as the project's property and is our number.


def _ran_tests(output: str) -> bool:
    """Whether pytest's own counts line says a test got as far as running.

    `_SUMMARY_LINE` is the same reader L1.20 quotes from, and a session abandoned before
    collection prints no counts line at all, which is the shape this is here to recognise."""
    return bool(_SUMMARY_LINE.search(output))


# How a uv workspace names the directories that hold its real suites. Matched on the text
# rather than parsed, because the analyzer reads a stranger's pyproject.toml and a TOML parser
# would refuse the whole file over a syntax error somewhere else in it.
_WORKSPACE_MEMBERS = re.compile(
    r"\[tool\.uv\.workspace\][^\[]*?members\s*=\s*\[(.*?)\]", re.DOTALL)


def workspace_members(repo: Path) -> list[str]:
    """The member directories a uv workspace declares that hold a suite of their own.

    READ FROM THE DECLARATION AND NOT FROM THE RUN, which is the whole point. A workspace
    root collects a few stray tests, prints a counts line, and so looks to `_ran_tests`
    exactly like a project whose tree collects normally, so the folder-at-a-time fallback
    never fires for it. crewAIInc/crewAI reported 3 of 60 decision branches over 202 lines
    that way, at 9b38b545 on 2026-11-13, and 202 lines is not crewAI: its code sits in five
    members and its own `.github/workflows/tests.yml` runs `cd lib/crewai && uv run pytest`,
    `cd lib/crewai-tools && uv run pytest` and `uv run pytest lib/cli/tests
    lib/crewai-core/tests lib/crewai-files/tests`. It never runs pytest at the root at all.

    A glob such as `lib/*` is expanded here, so what comes back is directories that exist
    rather than patterns, and a member with no suite of its own is left out: collecting it
    costs one invocation that finds nothing and then reports itself as a folder whose tests
    did not pass, which is the same rule the `tests/__pycache__` exclusion below keeps.
    """
    declared = repo / "pyproject.toml"
    if not declared.is_file():
        return []
    try:
        found = _WORKSPACE_MEMBERS.search(declared.read_text(errors="replace"))
    except OSError:
        return []
    if not found:
        return []
    named = re.findall(r"[\"']([^\"']+)[\"']", found.group(1))
    return sorted({str(path.relative_to(repo)) for pattern in named
                   for path in repo.glob(pattern)
                   if path.is_dir() and any((path / folder).is_dir()
                                            for folder in _TEST_FOLDERS)})


def collection_targets(repo: Path, output: str) -> list[str]:
    """The folders to collect one at a time, or an empty list to collect the tree as usual.

    Paths relative to the repository, sorted, so the same repository is collected in the same
    order on every run and the coverage of the whole is the union of the parts.

    A WORKSPACE IS ASKED FIRST, before the output is read at all. Every other reason to
    collect folder by folder is something the run did, and the comment below is right that
    the trigger is what the run did rather than which repository it was. A workspace is the
    one case where the fact is not in the output: the root run succeeds and says nothing
    wrong, and the suites it did not reach are named in the project's own declaration. See
    `workspace_members`."""
    members = workspace_members(repo)
    if members:
        return members
    if _ran_tests(output):
        return []
    for name in _TEST_FOLDERS:
        holder = repo / name
        if not holder.is_dir():
            continue
        # Not a hidden folder and not a dunder one. `tests/__pycache__` is bytecode, and
        # collecting it costs one pytest invocation that finds nothing and then reports itself
        # in the provenance as a folder whose tests did not pass. Measured on
        # K-Dense-AI/scientific-agent-skills, 2026-11-12: 158 folders found, 157 skills and
        # that. One underscore is kept, because the project's own `tests/_contract` and
        # `tests/_meta` are two of the skills it asks us to collect.
        found = sorted(f"{name}/{child.name}" for child in holder.iterdir()
                       if child.is_dir() and not child.name.startswith((".", "__")))
        if found:
            return found
    return []


# pytest's exit code for a session that collected no test. It is the one non-zero code that
# is not a failure to run: a directory holding no test file answers this and says nothing
# about whether the suite works.
_NO_TESTS_COLLECTED = 5

# pytest's codes for a part that could not run on its own terms: an internal error, and a
# usage or collection error. At the granularity of ONE PART of a suite collected folder by
# folder, each is the same fact this harness already publishes at module granularity, where
# huggingface/diffusers reports a share with "503 test module(s) did not import, so this share
# is over the modules that did". A part that could not run is not evidence about the parts
# that did.
#
# K-Dense-AI/scientific-agent-skills is collected over 157 folders. One of them exits 3, and
# that one crash discarded the coverage of the 74 folders that held tests and ran, under three
# consecutive instruments. Only exit 3 has been seen doing it; 4 is here because the module
# level already discloses exactly this and the next repository to hit one would otherwise lose
# everything in the same way.
#
# 2 IS DELIBERATELY NOT HERE, and the distinction is the point. Exit 2 is an interrupted run,
# and on this host an interruption is as likely to be ours as theirs: four lanes share 24
# cores, the kernel's OOM killer has already taken one measurement, and `killed_by_this_host`
# exists because of it. Setting an interrupted part aside would publish a share over the
# remaining folders and say nothing about our own interference having narrowed it. A reading
# narrowed by us must refuse rather than shrink quietly.
_COULD_NOT_RUN = (3, 4)


def worst(codes: list[int]) -> int:
    """One exit code for a run made of many. Zero when every part passed, 1 when the parts that
    failed failed their tests, and otherwise the first code that means no run happened.

    Ordered that way because the two callers ask different questions of it and both need the
    same answer: a part that could not run at all is what makes the whole unmeasurable, and a
    part whose tests failed is a measurement.

    A PART WITH NOTHING TO RUN IS NOT A PART THAT COULD NOT RUN, and conflating the two cost
    a whole reading. K-Dense-AI/scientific-agent-skills is collected one folder at a time,
    157 of them, because its own conftest asks for that, and `collection_targets` keeps every
    directory under `tests/` on purpose: two of the skills it asks us to collect are
    `tests/_contract` and `tests/_meta`, so folders holding no test file are expected rather
    than a filtering mistake. One of those answered 5, this function returned the first code
    that was not 0 or 1, and the row then read "coverage not measured: the test suite did not
    complete a valid run (pytest collected no tests)" beside its own quotation of "40 passed,
    21 subtests passed" from the folders that did run. Its L1.19, its line share and its
    L1.20 were all absent.

    So exit 5 is an answer about the suite only when every part gives it. Otherwise the parts
    that had nothing to run are set aside and the parts that ran decide, which keeps the
    original ordering intact for them: a part that genuinely could not run still settles the
    whole, and `worst([0, 5, 2])` is 2.
    """
    if not codes:
        return 4
    if all(code == _NO_TESTS_COLLECTED for code in codes):
        return _NO_TESTS_COLLECTED
    # A code that is neither a measurement nor one of the two we set aside still decides the
    # whole, which is the original rule and is why exit 2 and this harness's own 124 are not
    # in `_COULD_NOT_RUN`. Asked first, so setting parts aside can never swallow one.
    for code in codes:
        if code not in (0, 1, _NO_TESTS_COLLECTED, *_COULD_NOT_RUN):
            return code
    ran = [code for code in codes if code in (0, 1)]
    if not ran:
        # Nothing ran, so the first part that could not run is the answer about the whole.
        for code in codes:
            if code != _NO_TESTS_COLLECTED:
                return code
        return _NO_TESTS_COLLECTED
    return 0 if all(code == 0 for code in ran) else 1


def over_folders(targets: list[str], failed: list[str], a_workspace: bool,
                 empty: int, crashed: list[str]) -> str:
    """What the provenance says when the suite was collected one folder at a time.

    Two reasons and two sentences, because they are not the same fact. A conftest that
    refused our invocation is something the project did to this run; a uv workspace is where
    the project keeps its suites, and saying "this project's own conftest asks for" about a
    workspace would be a sentence a reader could check and find false.

    `a_workspace` carries no default on purpose. A caller that forgot to say which reason it
    collected for would silently publish the conftest sentence over a workspace, which is
    the false sentence this argument exists to prevent, and nothing would have failed.
    """
    said = (f"; collected one member at a time, {len(targets)} of them, because this "
            "repository declares a uv workspace and each member holds its own suite"
            if a_workspace else
            f"; collected one folder at a time, {len(targets)} of them, "
            "which is the invocation this project's own conftest asks for")
    # How many of them held no test file, beside how many did not pass. Expected rather than
    # a mistake, since every directory under `tests/` is kept on purpose, and worth stating
    # because 157 collected with 60 of them empty is a different measurement from 157
    # collected with none, and a reader can otherwise only infer it. See `worst`, where one
    # of those empty folders used to decide the whole reading.
    if empty:
        said += f"; folders holding no test file: {empty} of {len(targets)}"
    # KEPT APART FROM THE ONES WHOSE TESTS FAILED, because they are different facts and were
    # being printed under one heading. A reader of "folders whose tests did not pass:
    # tests/cellprofiler, tests/geomaster, tests/relion" could not tell which of the three had
    # crashed pytest, and the tail quoted beneath came from folders that succeeded, so the one
    # part worth reading was the one part not shown.
    if crashed:
        said += (f"; folders where pytest itself could not run, so this reading is over the "
                 f"{len(targets) - len(crashed) - empty} that did: {', '.join(crashed[:3])}")
    if failed:
        said += f"; folders whose tests did not pass: {', '.join(failed[:3])}"
    return said


def _collection_was_empty(output: str) -> str:
    """Our own sentence for a run that recorded nothing, or the empty string.

    A repository whose suite ran and covered nothing is a real finding. A repository whose
    own coverage session collided with ours is our bug. Both printed the same words, so a
    reader could not tell which had happened, and the one they were shown blamed them."""
    if "No data was collected" not in output:
        return ""
    return ("the suite ran and this tool recorded nothing, which usually means the "
            "repository starts its own coverage session and it collided with ours. "
            "That is our failure and not a reading of your tests")


def line_totals(totals: object) -> tuple[int, int] | None:
    """(covered, total) LINES from coverage.py's totals block, or None when they are absent.

    coverage.py writes `covered_lines` and `num_statements` whenever it runs, so None here
    means the block was not the shape this reads rather than a project with no lines.
    Criterion 6 compares decision-space coverage against line coverage and section 3.6 claims
    the line figure overstates verification, so both come out of one run.
    """
    if not isinstance(totals, dict):
        return None
    covered, total = totals.get("covered_lines"), totals.get("num_statements")
    if not isinstance(covered, int) or not isinstance(total, int):
        return None
    return covered, total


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


def _first_line(text: str) -> str:
    for line in (text or "").splitlines():
        if line.strip():
            return line.strip()[:200]
    return "no output"


def _said(stdout: str, stderr: str) -> str:
    """The last lines pytest printed. One spelling for every language, in `disclosure`."""
    return disclosure.tail(stdout, stderr)


# ---------------------------------------------------------------------------
# L1.19 decision-space coverage
# ---------------------------------------------------------------------------

# What pytest's own exit codes mean, in one table.
#
# Why a pytest exit code is not a coverage figure. 0 and 1 mean the suite ran; everything
# else means it did not, and a percentage computed over a run that never happened reads as
# real-but-terrible coverage, which is the silent failure this package exists to name.
#
# There were two tables. This one held five codes and L1.20 kept its own copy of three of
# them, inside the function, with its own wording for one. Two tables for one fact about
# pytest is two places for the next code to be missing from, and it is the same defect as the
# two flag lists in `pytest_arguments`: what the harness learns about running a suite has to
# be written once or the two indicators drift apart.
#
# 124 is not here. It is this harness's own timeout rather than pytest's code, both callers
# reach it before they reach this table, and each owes a different sentence: coverage says
# nothing was measured and determinism says which seed was cut short.
_PYTEST_EXIT = {
    2: "the run was interrupted",
    3: "pytest hit an internal error",
    4: "pytest usage or collection error",
    5: "pytest collected no tests",
}

# KILLED BY THIS MACHINE, which is never pytest's code and never the project's answer. A
# process stopped by SIGKILL is reported as -9 when Python ran it directly and as 137 when a
# shell reported it, and SIGTERM is -15 or 143; all four are the same fact. Named here
# because the JVM lane found what the absence costs: a 9.5 GB test JVM was killed by the
# kernel's OOM killer at 07:37 on 2026-11-13, on a 92 GB machine four lanes were sharing,
# after 112 minutes of running, and Bazel prints FAILED for a killed target exactly as it
# does for one whose assertions failed. That driver first scored it 0 of 1 clean runs, which
# records our own contention as JetBrains/intellij-community's flakiness. Three tracers had
# no name for it at all.
_KILLED_BY_THIS_HOST = {-9: "SIGKILL", 137: "SIGKILL", -15: "SIGTERM", 143: "SIGTERM"}


def killed_by_this_host(returncode: int) -> str | None:
    """Why this run did not finish, when this machine stopped it, or None.

    A sentence rather than a flag, because the row has to say the cause is ours: a suite the
    host killed is owed a real measurement, and a reader who is told only that it failed will
    file it against the project. The OOM killer is named as the usual cause and not asserted
    as this one, since a signal does not say who sent it.
    """
    signalled = _KILLED_BY_THIS_HOST.get(returncode)
    if signalled is None:
        return None
    return (f"this machine stopped the run with {signalled}, which is our limit and not this "
            f"project's answer; on this host that is usually the kernel's OOM killer taking "
            f"the largest process while several measurements share the machine")


class BranchTotals(TypedDict, total=False):
    """The two numbers coverage.py writes for branch coverage.

    Not total, because a report can carry the count and not the covered count, and telling
    those apart is what stops a malformed report being graded zero. Declared as a mapping of
    names to anything, so both numbers reached `int()` as values nothing said were numbers,
    which is the read that decides the whole indicator."""

    num_branches: int
    covered_branches: int


def _coverage_verdict(returncode: int, totals: BranchTotals, provenance: str,
                      timeout_seconds: float, said: str,
                      lines: tuple[int, int] | None, uncollected: int) -> L1Result:
    """L1.19 from a finished run and coverage.py's totals. No I/O, so it can be asserted.

    Extracted because it could not be reached otherwise. `decision_space_coverage` runs the
    suite, opens a temp directory, shells out again for `coverage json`, reads the report and
    decides the band inside one function, so the exit-code table below was only ever provable
    through a replaced `_run_untrusted` - a fake that ignored its arguments, and so would have
    passed had the harness invoked pytest with the wrong flags against the wrong interpreter.

    An exit code no row names reports the code itself. That is a named miss and not a default:
    it cannot be mistaken for a row somebody wrote, which is the thing a default does wrong.

    `said` carries the last lines the suite printed, and it defaults to empty only so that the
    assertions below can name an exit code without inventing output for it. Every caller passes
    it. Without it this function names an outcome and keeps no evidence, which is what left 34
    rows of the Paper A panel saying `the run was interrupted` and nothing more.
    """
    if returncode not in (0, 1):
        shown = f": {said}" if said else ""
        if returncode == 124:
            # The seconds it was allowed, and the flag that raises them. Ten Python rows of
            # the Paper A panel refused here and none of them said how long the suite had
            # been given, while the determinism refusal beside them had said so since the day
            # `disclosure.timeout_note` was written.
            return _na("the test suite timed out before coverage could be measured"
                       + disclosure.timeout_note(timeout_seconds) + shown)
        # A negative code is a signal and not a pytest verdict. "pytest exit -15" reads as a
        # pytest outcome nobody wrote a row for; it is this host killing the run, and it says
        # nothing about the suite.
        #
        # ONE SENTENCE FOR ALL FOUR SPELLINGS, since 2026-11-13. This said "the run was
        # killed by signal 9", which is true and does not say the cause is ours, and 137 was
        # the same kill reported through a shell and fell through to "pytest exit 137". A
        # reader told only that a run was killed files it against the project. See
        # `killed_by_this_host`, and the 9.5 GB test JVM the kernel took at 07:37 that the
        # JVM lane's driver first scored as the project's flakiness.
        why = (killed_by_this_host(returncode)
               or (f"the run was killed by signal {-returncode}" if returncode < 0
                   else _PYTEST_EXIT.get(returncode, f"pytest exit {returncode}")))
        # The provenance travels with the refusal. It is the field that says how we ran the
        # suite, so it holds the flags this project refused, the ones we added, and whether we
        # reached our own repair bound, and the refusal path dropped all of it: a row that said
        # only "pytest usage or collection error" had been run four times by us, with three
        # flags dropped, and said none of it. What a reader needs most when a run refuses is
        # what we did to it.
        return _na(f"the test suite did not complete a valid run ({why}); "
                   f"coverage not measured (ran under {provenance}){shown}")
    num_branches = int(totals.get("num_branches", 0))
    if num_branches and "covered_branches" not in totals:
        # A total with no covered count is a malformed report, not a coverage of zero.
        # coverage.py writes both fields together whenever branch coverage is on, so there
        # is no shape a working tool produces that lands here. Grading it 0% would publish
        # Slop for a repository whose coverage was never measured, which is the same lie as
        # the zero denominator below and harder to spot: nothing looks like nothing, but
        # 0% looks like a measurement.
        raise incomplete.refuse(
            "L1.19 decision-space coverage",
            f"the coverage report carried {num_branches} branches but no covered count")
    covered = int(totals.get("covered_branches", 0))
    if num_branches == 0:
        # Raised rather than returned, now that the boundary covers this measure. A share of
        # no branches is absent and not zero, and `incomplete` exists so that the absence
        # cannot be spelled as a value by a caller who forgets to check one.
        raise incomplete.refuse(
            "L1.19 decision-space coverage",
            "no enumerable decision branches found in the measured tree")
    pct = covered / num_branches * 100
    suite = "suite passed" if returncode == 0 else f"suite exit {returncode}"
    return {
        "value": round(pct, 1),
        "band": coverage_band(pct),
        # The tool that produced the numbers, named, as every other language's line names
        # its own. This path builds its sentence rather than going through the shared
        # `_coverage_verdict` above, and that is where the omission lived: Java, C#,
        # JavaScript and Ruby all say what measured them and Python did not. Found on
        # 2026-09-23 by the first corpus that executes anything, where the Rust port had been
        # naming it all along.
        # The LINE pair in the same spelling the shared verdict uses, for criterion 6. And
        # the modules pytest could not import, because a share measured over the modules that
        # loaded is not a share over the suite, and a reader cannot tell without being told.
        # The sentence is built by `uncollected_note`, which L1.20 uses too.
        "details": f"{covered}/{num_branches} decision branches exercised by tests "
                   f"(coverage.py branch totals; {suite}; ran under {provenance})"
                   + (f"; lines {lines[0]}/{lines[1]}" if lines else "")
                   + uncollected_note(uncollected, "",
                                      "so this share is over the modules that did"),
    }


def decision_space_coverage(repo: Path, lang: str, timeout_seconds: float,
                            python_executable: str | None) -> L1Result:
    """L1.19: branch-level decision coverage from coverage.py.

    Bands (spec 03-layer1-indicators.md): >90% Healthy, 60-90% Not Healthy,
    <60% Slop. `python_executable` selects the interpreter that runs the suite; the target
    package must be importable there, or coverage records nothing.
    """
    if lang != "python":
        return _na(f"runtime decision-coverage harness is Python-only; {lang} not supported yet")
    exe, provenance = resolve_interpreter(repo, python_executable)
    for module in ("pytest", "coverage"):
        available, why = _module_available(module, exe)
        if not available:
            return _na(f"needs pytest and coverage.py in the target environment "
                       f"({provenance}): {why}")

    with tempfile.TemporaryDirectory(prefix="l1-cov-") as directory:
        data_file = Path(directory) / ".coverage"
        report_file = Path(directory) / "coverage.json"
        env = {"COVERAGE_FILE": str(data_file)}
        # The flags are in `pytest_arguments`, which L1.20 calls too. They were written
        # out here and nowhere else, and that is why L1.20 ran a different suite.
        arguments = pytest_arguments(_module_available("pytest_cov", exe)[0])
        under = [exe, "-m", "coverage", "run", "--branch", "-m", "pytest"]
        run = _run_untrusted([*under, *arguments], cwd=repo, env=env,
                             timeout_seconds=timeout_seconds)
        # BOTH streams, read as one. This was `run.stdout or run.stderr`, which looks at
        # stderr only when stdout is empty, so a suite that chattered on stdout and explained
        # itself on stderr lost the explanation - the same defect `disclosure.tail` was
        # widened to fix, left live here.
        spoke = (run.stdout or "") + (run.stderr or "")
        # A project that reads the command line itself, or pins a pytest older than a flag,
        # answers with "unrecognized arguments" and never runs. Run it again the way it
        # expects, and say in the provenance which flags were dropped. See
        # `refused_arguments`; 3b1b/manim is the repository that found this.
        # Repaired until the run stops asking, up to `_MOST_REPAIRS`. One repair was the old
        # bound and a project can need two: `refused_arguments` reads the flags the project will
        # not take, `repaired_arguments` reads the ones it needs that we did not pass, and the
        # second only becomes visible in the output of a run made without the first. Read on
        # every run and not only on a failing one, because the symptom `_REPAIRS` was written for
        # arrives with exit 1 and a suite that looks as though it ran.
        for _ in range(_MOST_REPAIRS):
            dropped = refused_arguments(spoke, arguments) if run.returncode not in (0, 1) else []
            added, why_added = repaired_arguments(spoke, arguments, repo)
            if not (dropped or added):
                break
            provenance += ran_without(dropped) + why_added
            arguments = [*without(arguments, dropped), *added]
            run = _run_untrusted([*under, *arguments], cwd=repo, env=env,
                                 timeout_seconds=timeout_seconds)
            spoke = (run.stdout or "") + (run.stderr or "")
        else:
            # Said only when another repair was still wanted, which is the difference between
            # reaching our bound and happening to need every attempt it allowed.
            if (refused_arguments(spoke, arguments)
                    or repaired_arguments(spoke, arguments, repo)[0]):
                provenance += repairs_exhausted(_MOST_REPAIRS)
        # Last of the three repairs, and last for a reason: a project that refused one of our
        # own flags has to be run again without it first, or every folder below pays for the
        # same refusal and the retry never happens. See `collection_targets`. `-p` appends a
        # data file per run and `coverage combine` merges them, so the share is still over one
        # union of the whole tree.
        folders = collection_targets(repo, spoke)
        if folders:
            parallel = [exe, "-m", "coverage", "run", "-p", "--branch", "-m", "pytest"]
            codes: list[int] = []
            spoken: list[str] = []
            for folder in folders:
                part = _run_untrusted([*parallel, *arguments, folder], cwd=repo, env=env,
                                      timeout_seconds=timeout_seconds)
                codes.append(part.returncode)
                spoken.append((part.stdout or "") + (part.stderr or ""))
            subprocess.run([exe, "-m", "coverage", "combine"], cwd=str(repo),
                           env={**os.environ, **env}, capture_output=True, text=True,
                           check=False)
            crashed = [name for name, code in zip(folders, codes) if code in _COULD_NOT_RUN]
            provenance += over_folders(
                folders, [name for name, code in zip(folders, codes) if code == 1],
                a_workspace=bool(workspace_members(repo)),
                empty=sum(1 for code in codes if code == _NO_TESTS_COLLECTED),
                crashed=crashed)
            # THE CRASHING PART'S OUTPUT FIRST, because `disclosure.tail` keeps the END of
            # what it is given and the parts are joined in the order they ran. With 157
            # folders the tail was the last folder's "40 passed in 0.97s", so the one part a
            # reader needed to see was the one part never shown. A part that printed a
            # traceback is the part worth the bytes.
            crashed_first = [said for said, code in zip(spoken, codes) if code in _COULD_NOT_RUN]
            ordered = [*(said for said, code in zip(spoken, codes)
                         if code not in _COULD_NOT_RUN), *crashed_first]
            run = subprocess.CompletedProcess(parallel, worst(codes), "\n".join(ordered), "")
            # And what the folders said is what the lines below read.
            spoke = run.stdout
        # The count goes to the verdict, which has always taken a count; the packages go in
        # the provenance, which is the field that says how the suite was run. See
        # `missing_note`.
        lost = collection_losses(spoke)
        provenance += missing_note(spoke) + errored_note(setup_losses(spoke))
        if run.returncode not in (0, 1):
            return _coverage_verdict(run.returncode, {}, provenance, timeout_seconds,
                                     _said(run.stdout, run.stderr), None, lost)
        # `coverage json` is our own trusted, fast step.
        #
        # --ignore-errors, because one vanished file otherwise costs the whole report.
        # coverage.py stops on the first source it cannot re-read and writes nothing at all:
        # on mingrammer/diagrams it refused with "No source for code: .../test_diagram.py",
        # a file the suite itself creates at the repository root and deletes again, and the
        # row then said "coverage produced no data" about a suite that had just exercised 177
        # of 210 branches. Any suite that writes a temporary module does this. The flag drops
        # the file that is gone and reports the rest, and a file absent from the tree is not
        # part of the repository being audited, so no branch of it belonged in the
        # denominator.
        reporting = subprocess.run(
            [exe, "-m", "coverage", "json", "--ignore-errors", "-o", str(report_file)],
            cwd=str(repo), env={**os.environ, **env}, capture_output=True, text=True, check=False,
        )
        if not report_file.exists():
            # `spoke`, not one stream. coverage.py prints "No data was collected" to stderr
            # and pytest's own session summary to stdout, and this read whichever one was not
            # empty, so the sentence that tells our bug from the repository's was missed
            # every time the suite had printed anything at all.
            collided = _collection_was_empty(spoke)
            if collided:
                return _na(collided)
            # What COVERAGE said, before what the suite said. This quoted the suite's first
            # line and threw the reporting step's own stderr away, so a row refusing here
            # printed a line of pytest progress dots while the sentence naming the cause had
            # been captured and dropped on the floor.
            return _na(f"coverage produced no data (suite exit {run.returncode}): "
                       + (_said(reporting.stdout, reporting.stderr)
                          or _first_line(spoke)))
        try:
            report = json.loads(report_file.read_text())
        except (OSError, json.JSONDecodeError):
            return _na("coverage report was unreadable")

    return _coverage_verdict(run.returncode, report.get("totals", {}), provenance,
                             timeout_seconds, _said(run.stdout, run.stderr),
                             line_totals(report.get("totals")), lost)


# ---------------------------------------------------------------------------
# L1.20 test determinism
# ---------------------------------------------------------------------------

_SUMMARY_LINE = re.compile(r"(\d+ (?:failed|passed|error)[^\n]*)")

_FAILED = re.compile(r"\b(\d+) failed\b")

# How long pytest says the run took, from its own counts line: `... in 20996.72s (5:49:56)`.
_ELAPSED = re.compile(r"\bin (\d+(?:\.\d+)?)s\b")


def seconds_taken(output: str) -> float | None:
    """How long the run took by pytest's own clock, or None when it did not say.

    On the row because the duration is what tells a slow suite from a short bound.
    coqui-ai/TTS needs 20,997 seconds for one randomized run, measured unbounded on
    2026-11-12, and its earlier rows said only "timed out" and "it was allowed 3600s": a reader
    met our stopwatch and could not tell it from a fact about TTS. A row that failed carried the
    figure already, inside the counts line `_pytest_summary` quotes, and a row that passed
    carried nothing, which is the reading most likely to be compared against its neighbours.
    """
    found = _ELAPSED.findall(output)
    return float(found[-1]) if found else None


def took(seconds: float | None) -> str:
    """What the details say about duration, or nothing when pytest did not say."""
    if seconds is None:
        return ""
    return f"; the longest run took {seconds:.1f}s"


def tests_failed(output: str) -> int:
    """How many tests pytest says failed, from its own counts line. Zero when it says none.

    This is what separates a flaky suite from a suite that cannot run, and the separation is
    the same one `determinism_tally` makes for the compiled languages: tests that all ran and
    all passed, against a run that still exited non-zero, is a broken build and not a
    reading. Python reaches it by a different road. Since L1.19's repair the harness passes
    `--continue-on-collection-errors`, so a repository with one unimportable module now exits
    1 rather than 2, and counting that as a failed run would publish 0/5 Slop about a suite
    whose every test passed in every order.
    """
    found = _FAILED.search(output)
    return int(found.group(1)) if found else 0


def _pytest_summary(output: str) -> str:
    """The last pytest summary counts line (e.g. `3 failed, 1219 passed in 10.0s`), or a
    generic note. This is what turns a bare 0/5 into a reason a reader can act on."""
    matches = _SUMMARY_LINE.findall(output)
    return matches[-1].strip() if matches else "no summary line"


def test_determinism(repo: Path, lang: str, runs: int, timeout_seconds: float,
                     python_executable: str | None) -> L1Result:
    """L1.20: run the suite `runs` times in randomized order and count the runs
    where every test passes. Value is "passing/runs".

    Bands (spec): 5/5 Healthy, 4/5 Not Healthy, <4/5 Slop.

    A run that does not complete (collection or usage error, exit 2/3/4) means the suite did
    not execute, not that it is non-deterministic, so return n/a with the reason rather than a
    misleading 0/5. When the suite runs but some tests fail (exit 1), the failing seeds' counts
    are surfaced in `details`, because a silent 0/5 reads as flakiness when it is a broken run.
    `python_executable` selects the interpreter; the target package must import there.

    A run that exits 1 with NO test having failed is two cases wearing one exit code, and they
    are separated by whether pytest listed a module it could not import. A module short of a
    dependency is our own `--continue-on-collection-errors` speaking: the tests that ran all
    passed, so the run counts and the sentence says how much of the suite it covered. Anything
    else is a suite that cannot be run as published, such as the project's own
    `--cov-fail-under`, and section 2.4 of the preregistration records that as a build failure
    and excludes it from L1.20 rather than publishing the 0/5 Slop it used to.
    """
    if lang != "python":
        return _na(f"runtime determinism harness is Python-only; {lang} not supported yet")
    exe, provenance = resolve_interpreter(repo, python_executable)
    available, why = _module_available("pytest", exe)
    if not available:
        return _na(f"needs pytest in the target environment ({provenance}): {why}")
    available, why = _module_available("pytest_randomly", exe)
    if not available:
        return _na(f"needs pytest-randomly to randomize execution order "
                   f"(install it in {provenance}): {why}")

    arguments = pytest_arguments(_module_available("pytest_cov", exe)[0])
    passing = 0
    failing: list[str] = []
    lost = ""
    lost_modules = 0
    # The longest of the runs, by pytest's own clock. The longest rather than the mean, because
    # the question a duration answers is whether the bound is short. See `seconds_taken`.
    longest: float | None = None
    folders: list[str] = []
    # Fixed seeds make the audit itself reproducible; each seed is a different order.
    # Fewer runs when a repair pass asks for fewer, through the one reader every language
    # uses. The LOWER of the two: the variable shortens a measurement and may not lengthen one
    # past what the caller is prepared to wait for. js_trace reads it the same way.
    runs = min(runs, panel_seeds())
    # Fewer runs when a repair pass asks for fewer, through the one reader every language uses.
    runs = min(runs, panel_seeds())
    for seed in range(1, runs + 1):
        seeded = [*arguments, f"--randomly-seed={seed}"]
        run = _run_untrusted([exe, "-m", "pytest", *seeded], cwd=repo, env={},
                             timeout_seconds=timeout_seconds)
        spoke = (run.stdout or "") + (run.stderr or "")
        # Repaired until the run stops asking, up to `_MOST_REPAIRS`, and whatever is dropped
        # or added is kept for every later seed, so the provenance says it once and the seeds
        # that follow do not each pay for the same refusal again.
        for _ in range(_MOST_REPAIRS):
            dropped = refused_arguments(spoke, seeded) if run.returncode not in (0, 1) else []
            if f"--randomly-seed={seed}" in dropped:
                # Without the seed there is no randomized order, so there is nothing to measure.
                # A project that refuses the seed has refused the indicator, and saying so beats
                # five identical runs reported as determinism. See `refused_arguments`.
                return _na(f"this project reads pytest's command line itself and refused "
                           f"--randomly-seed, so its execution order cannot be randomized "
                           f"(seed {seed}); determinism not measured: "
                           + (_said(run.stdout, run.stderr) or "no output"))
            added, why_added = repaired_arguments(spoke, arguments, repo)
            if not (dropped or added):
                break
            provenance += ran_without(dropped) + why_added
            arguments = [*without(arguments, dropped), *added]
            seeded = [*arguments, f"--randomly-seed={seed}"]
            run = _run_untrusted([exe, "-m", "pytest", *seeded], cwd=repo, env={},
                                 timeout_seconds=timeout_seconds)
            spoke = (run.stdout or "") + (run.stderr or "")
        else:
            if (refused_arguments(spoke, seeded)
                    or repaired_arguments(spoke, arguments, repo)[0]):
                provenance += repairs_exhausted(_MOST_REPAIRS)
        # One folder at a time where the project asks for it, and the seed is clean only if
        # every folder passed. After the two flag repairs above, not before: a project that
        # refused one of our flags would otherwise pay for that refusal once per folder and
        # never be run again without it. See `collection_targets`.
        folders = folders or collection_targets(repo, spoke)
        if folders:
            codes = []
            spoken = []
            for folder in folders:
                part = _run_untrusted([exe, "-m", "pytest", *arguments,
                                       f"--randomly-seed={seed}", folder], cwd=repo, env={},
                                      timeout_seconds=timeout_seconds)
                codes.append(part.returncode)
                spoken.append((part.stdout or "") + (part.stderr or ""))
            if seed == 1:
                provenance += over_folders(
                    folders, [name for name, code in zip(folders, codes) if code == 1],
                    a_workspace=bool(workspace_members(repo)),
                    empty=sum(1 for code in codes if code == _NO_TESTS_COLLECTED),
                    crashed=[name for name, code in zip(folders, codes)
                             if code in _COULD_NOT_RUN])
            # The crashing part's output last, for the same reason as the coverage path
            # above: `disclosure.tail` keeps the END of what it is given, and the part that
            # printed a traceback is the part worth the bytes.
            ordered = [*(said for said, code in zip(spoken, codes)
                         if code not in _COULD_NOT_RUN),
                       *(said for said, code in zip(spoken, codes) if code in _COULD_NOT_RUN)]
            run = subprocess.CompletedProcess([exe], worst(codes), "\n".join(ordered), "")
            spoke = run.stdout
        taken = seconds_taken(spoke)
        if taken is not None and (longest is None or taken > longest):
            longest = taken
        lost_modules = lost_modules or collection_losses(spoke)
        lost = lost or (uncollected_note(collection_losses(spoke), spoke,
                                        "so these runs are over the modules that did")
                        + errored_note(setup_losses(spoke)))
        if run.returncode < 0:
            # Killed from outside: the research host runs several measurements at once and
            # ran at a load average of 247 on 2026-11-11, so a run that is cut short says
            # nothing about the suite. Named, because the next branch would otherwise read it
            # as "the suite cannot run as published" and blame the project for our machine.
            return _na(f"{killed_by_this_host(run.returncode)} (seed {seed}), so "
                       "nothing was measured about this suite; determinism not measured")
        if run.returncode == 5:
            return _na(f"{_PYTEST_EXIT[5]} (seed {seed})")
        if run.returncode == 124:
            return _na(f"a randomized run timed out (seed {seed}); determinism not "
                       "measured" + disclosure.timeout_note(timeout_seconds))
        # Asked before the codes below, because a killed run is not a run that answered.
        # Counting it among the clean runs or the failing ones both state something about the
        # project, and the thing that happened was ours.
        stopped_by_us = killed_by_this_host(run.returncode)
        if stopped_by_us is not None:
            return _na(f"{stopped_by_us} (seed {seed}); determinism not measured")
        if run.returncode in (2, 3, 4):
            return _na(f"the suite did not complete a valid run (seed {seed}: "
                       f"{_PYTEST_EXIT[run.returncode]}); determinism not measured: "
                       f"{_said(run.stdout, run.stderr) or 'no output'}")
        if run.returncode == 0:
            passing += 1
        elif tests_failed(spoke):  # exit 1: the suite ran, but not every test passed
            failing.append(f"seed {seed}: {_pytest_summary(spoke)}")
        elif collection_losses(spoke):
            # Every test that ran passed, and pytest exited 1 because a module would not
            # import. That is this harness's own `--continue-on-collection-errors` speaking,
            # not a build failure: without the flag the same run would be exit 2, and with it
            # the run below it is a clean pass over the modules that did import.
            #
            # L1.19 already reports a share over those modules and says so in one sentence,
            # which `uncollected_note` writes for both indicators. This path computed the same
            # sentence and then threw the whole reading away. Measured 2026-11-12:
            # ultralytics/yolov5 (13 passed, 1 module short of flask), 666ghj/BettaFish (90
            # passed, 14 skipped, 7 modules short) and chatchat-space/Langchain-Chatchat all
            # read "the suite cannot run as published" while their tests passed in every order.
            # A refusal that follows from our own flag is a hole in the panel, not a reading.
            passing += 1
        else:
            # Every test that ran passed, pytest named no module it could not import, and it
            # still exited non-zero. That is a suite that cannot be run as published, which
            # section 2.4 of the preregistration records as a build failure and excludes from
            # L1.20 rather than scoring. Reading it as 0 of 5 would publish maximal flakiness
            # about a suite that never varied.
            return _na(f"the suite cannot run as published (seed {seed}: "
                       f"{_pytest_summary(spoke)}{lost}); determinism not measured: "
                       + (_said(run.stdout, run.stderr) or "no output"))

    details = f"{passing} of {runs} randomized-order runs passed cleanly (under {provenance})"
    details += took(longest)
    if failing:
        details += f"; runs with failures: {'; '.join(failing[:3])}"
    # The same disclosure L1.19 owes its reader. A suite measured with modules missing is not
    # the suite, and five runs over the same fraction of it agreeing says less than it looks.
    #
    # And no band over that fraction. A caveat in prose beside a clean number is read as a clean
    # number, and a reader comparing a column of bands never reaches the sentence: Healthy over
    # a tenth of a suite sits in that column beside Healthy over a whole one. So the count and
    # the loss are published and the band is withheld, which is the rule the TypeScript lane now
    # applies to a coverage share taken over a corner of a tree. Ruled 2026-11-12.
    band = "n/a" if lost_modules else determinism_band(passing, runs)
    if lost_modules:
        # The count and the consequence are `lost`'s to state, and this sentence says only why
        # there is no band. Both said it, so ultralytics/yolov5's row read "no band, because 1
        # test module(s) did not import and these runs are over the rest; 1 test module(s) did
        # not import, so these runs are over the modules that did". One fact, twice, in one line.
        details += "; no band, because this is a reading over part of the suite"
    return {"value": f"{passing}/{runs}", "band": band, "details": details + lost}
