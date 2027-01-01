"""Coverage-gap prove loop for Python - the pytest counterpart to coverage_prove (Rust).

Same discipline: the structure is deterministic, the model only fills an already-located gap,
and EXECUTION decides. The gap is an uncovered decision branch:

  locate   python_facets over the module + coverage.py's per-file missing lines
  propose  a model writes one calling test: import, build the inputs, call, assert a property
  render   a pytest test function that imports the module under test
  run      via the TARGET's own interpreter (dir-agnostic, so imports and deps resolve)
  repair   (optional, on by default) when the test errors on setup, feed the error back and
           let the model rewrite the arrange step
  retain   iff the test FAILS ON ITS OWN ASSERTION (an assert, or a `pytest.raises` or
           `pytest.warns` that saw nothing) - the uncovered branch is also a bug. A test
           that errors on setup (ImportError, TypeError building args) is the tool's own
           noise, reported separately, never dressed up as a proven bug.

slop-audit proves the gap; it never writes into the user's test file. Opt-in and CLI-only (it
runs code): needs ANTHROPIC_API_KEY and the target's pytest environment.
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import tempfile
import textwrap
from collections.abc import Callable
from pathlib import Path
from typing import TypedDict

from l1_analyzer import budget, coverage_prove, prove_gap, pytest_trace, python_facets
from l1_analyzer import model_call as llm
from l1_analyzer.boundary import boundary

# The sweep shape, shared rather than restated. Both provers hand back the same six
# fields, and the python one declared them as a mapping of anything to anything.
from l1_analyzer.coverage_prove import (
    CoverageProof,
    Outcomes,
    Sweep,
    SweepProgress,
    _call_model,
    _valid,
    ceiling_detail,
    model_available,
    sweep_detail,
)
from l1_analyzer.python_facets import CoverageGap

_PROPOSE_INSTRUCTION = (
    "You are given ONE Python function and one of its decision branches that no test ever reached. "
    "The function's module is importable as the given dotted path. Infer the caller-facing behaviour the "
    "branch SHOULD have from the function name, its parameters, and the branch - do not just echo what the "
    "code visibly does. Write the BODY of a pytest test that exercises exactly that branch: import what you "
    "need from the module (a plain `from <module> import name`), construct the argument values, call the "
    "function into a binding named `result`, then `assert <property>, <message>` on `result`. If the function "
    "is a method (is_method true) construct an instance first. The proof is kept only if execution contradicts "
    "your assertion, so assert the behaviour a correct implementation MUST have, not a prediction of the "
    "current output. Return ONLY a JSON object with keys: \"body\" (the Python statements, NOT indented and "
    "with no def wrapper) and \"explanation\" (one plain sentence stating the behaviour you assert)."
)
_REPAIR_INSTRUCTION = (
    "The pytest test below errored during setup (not on its assertion). Here is the exact error. Rewrite the "
    "test BODY so it imports and constructs correctly and still asserts the same intended behaviour. Keep the "
    "final `result = ...` and the `assert` on `result`. Return ONLY a JSON object with keys \"body\" and "
    "\"explanation\"."
)

# pytest's short-summary line for a failure/error: `FAILED file::proof_0 - AssertionError: ...`.
# NOT the only source of the verdict, because pytest truncates this line's ` - reason`
# suffix to the terminal width, and the proof file lives under a macOS tmpdir whose path
# alone overflows 80 columns. For as long as this regex was the only reader, the reason
# never survived, every fired assertion was binned "incidental", and the repair loop then
# rewrote the test until it agreed with the buggy code. Found on 2026-08-20 by a planted
# positive control whose two correct assertions both came back "passed (branch correct)".
# The short-summary line, whose reason pytest CUTS TO FIT THE TERMINAL. The rest of the
# line is captured so a cut one can be refused: at eighty columns, which is what every
# unattended run gets, this path lands mid-word and the line reads `- AssertionE...`. A
# reader taking `\w+` off it gets `AssertionE`, decides that is not `AssertionError`, and
# files a fired assertion as somebody else's exception. A partial match is worse than no
# match, and the failure needs the string to be nearly right.
#
# Found on 2026-09-06 by the session auditing turso, who bisected it on terminal width
# rather than on pytest version: 70 reads right, 76 through 80 read wrong, 84 reads right.
# The band is narrow because the word has to be present and incomplete, and it moves with
# the length of the temporary directory's name.
_OUTCOME = re.compile(r"^(?:FAILED|ERROR)\s+\S*::proof_0\s*-\s*(\w+)([^\n]*)$", re.MULTILINE)
# The `--tb=line` row, `.../test_l1_coverage_proof.py:N: ExceptionName: msg`, which pytest
# does not truncate. Anchored to the proof file's own name so another file's traceback
# (a conftest raising while the proof fails to import) cannot claim the verdict.
_TB_LINE = re.compile(r"test_l1_coverage_proof\.py:\d+:\s*(\w+)")
# The traceback's own last line, which `--tb=native` prints and the other modes prefix with
# `E `. Python writes it, not pytest, so it is the one spelling that does not move between
# pytest versions. Third pattern rather than a replacement for the two above, because each
# is the only one present in some run this reader has met.
_RAISED = re.compile(r"^E?\s*(\w*(?:Error|Exception))(?::|$)", re.MULTILINE)
# How pytest opens the reason for an assertion that fired. It drops the exception's name when
# the text after it already starts with `assert`, so `assert total < 2` reads
# `assert 3 < 2` and there is no name to look for. An exception of any other kind is named
# first, and `assert` is a keyword, so no class statement can use it as a name.
#
# `pytest.raises` and `pytest.warns` are assertions too, and `body_asserts` accepts them. When
# nothing was raised they fail with pytest's own `Failed`, which `pytest.fail` also uses, so
# the words after it decide.
_FIRED = re.compile(r"(?:AssertionError|assert)(?=[\s:]|$)|Failed: DID NOT (?:RAISE|WARN)\b")
# The proof did not run at all: pytest collected or imported it and gave up. Read before any
# exception name, because a proof that never ran asserted nothing, and a conftest raising
# AssertionError while the proof fails to import would otherwise read as the proof's own
# assert firing.
_ERRORED = re.compile(r"^ERROR\s+\S*test_l1_coverage_proof\.py", re.MULTILINE)


# Directories that hold packages without being part of the import path. `src` is the
# convention; the repository root is the other stopping point and is passed in.
_SOURCE_ROOTS = frozenset({"src", "lib"})


# The same two shapes the Rust sweep names, for the same reason: a gap is one uncovered
# decision, an answer is what a model returned for it. The key is pinned and the value left
# open, because each carries whatever produced it.
# A gap already had a name. `python_facets.CoverageGap` has described one since before this
# module was written, and a bulk rename yesterday invented a second name for the same thing:
# the rename matched a pattern rather than a meaning, and nothing could see two names for one
# shape until a type checker ran. This module reads the one that exists.


class Answer(TypedDict, total=False):
    """What a model returned for one gap, or as much of it as arrived.

    Not total, because the model may answer partly or not at all, and a missing field is the
    honest record of that. Reading one as a string is what every caller did, and nothing
    checked it until now."""

    function: str
    explanation: str
    test_source: str
    module: str
    # A refinement answers with a narrowed body, and the caller reads it back. Added by
    # reading what the code does rather than by guessing which record a key belongs to,
    # which is how the first split of these two put `body` on the wrong one.
    body: str



def _import_path(repo: Path, file_path: Path) -> str:
    """The dotted import path of a module: every directory between the source root and the
    file, so src/pkg/sub/mod.py is pkg.sub.mod and planted/pricing.py is planted.pricing.

    It walked up only while `__init__.py` existed, which is a rule about REGULAR packages
    and PEP 420 namespace packages have no `__init__.py`. So `planted/pricing.py` resolved
    to `pricing`, the model was told a module name that does not import, and its correct
    proposals died on ModuleNotFoundError and were binned as incidental noise. The repair
    loop then spent its rounds trying to fix a test that was never wrong.

    Stopping at the source root rather than at the first missing `__init__.py` covers both:
    a namespace package is walked through like any other directory, and `src` is still
    dropped because it is where the import path starts, not part of it."""
    parts = [file_path.stem]
    directory = file_path.parent
    repo = repo.resolve()
    while directory.resolve() != repo and directory.name not in _SOURCE_ROOTS:
        parts.append(directory.name)
        parent = directory.parent
        if parent == directory:      # reached the filesystem root without meeting the repo
            break
        directory = parent
    return ".".join(reversed(parts))


def _signature(gap: CoverageGap) -> str:
    params = ", ".join(p["name"] + (f": {p['annotation']}" if p["annotation"] else "") for p in gap["parameters"])
    return f"def {gap['function']}({params})"



def propose(gap: CoverageGap, import_path: str) -> Answer | None:
    """First calling test for the located gap: {body, explanation} or None."""
    payload = json.dumps({
        "module": import_path, "function_source": gap["function_source"], "signature": _signature(gap),
        "is_method": gap["is_method"],
        "uncovered_branch": f"the `{gap['kind']}` branch at line {gap['line']} is never exercised",
    })
    return _valid(_call_model(_PROPOSE_INSTRUCTION, payload), body_asserts)


def repair(gap: CoverageGap, import_path: str, test_source: str, error: str) -> Answer | None:
    payload = json.dumps({
        "module": import_path, "signature": _signature(gap), "function_source": gap["function_source"],
        "test_that_errored": test_source, "error": error[-4000:],
    })
    return _valid(_call_model(_REPAIR_INSTRUCTION, payload), body_asserts)


def _indent(body: str) -> str:
    return "\n".join(("    " + ln) if ln.strip() else ln for ln in body.splitlines())


# Statements that HOLD other statements and still execute them: a loop runs its body, a
# `with` runs its block, a branch runs one arm, a `try` runs its. A function, lambda or
# class definition does not: it binds a name, and the body has to call it. That is the whole
# distinction, and it is why the rule can be decided without running anything.
_EXECUTES_ITS_BODY = (ast.For, ast.AsyncFor, ast.While, ast.If, ast.With, ast.AsyncWith,
                      ast.Try, ast.TryStar, ast.Match, ast.match_case, ast.ExceptHandler,
                      ast.Module)


def body_asserts(body: str) -> bool:
    """Whether this proof body will evaluate an assertion when it runs.

    A body that asserts nothing cannot produce evidence either way, and the loop used to
    file it under `pass`, whose report reads "branch correct". Found 2026-08-19: hand the
    loop a whole test module rather than a body - a plausible model reply, and the shape of
    every pytest file a model has read - and the assertion lands inside a nested function
    nobody calls. pytest collects the wrapper, runs it, defines the inner function, and
    passes. A proof that measured nothing published a clean bill for the branch it was sent
    to cover, which is the category this package exists to name.

    `pytest.raises` and its kind count: the assertion IS the context manager, and a `with`
    block runs. A body that will not parse asserts nothing, since it will not run either."""
    try:
        tree = ast.parse(textwrap.dedent(body))
    # honest-code-allow: L1.21.8 - a body that will not parse asserts nothing, because it will not run either. False is the true answer to the question asked rather than a stand-in for one
    except SyntaxError:
        return False

    def reachable(node: ast.AST) -> bool:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.Assert, ast.With, ast.AsyncWith)):
                return True
            if isinstance(child, _EXECUTES_ITS_BODY) and reachable(child):
                return True
        return False

    return reachable(tree)


def render_test(body: str) -> str:
    """One proof as a pytest function. The body carries its own imports and its assert (with
    the explanation as the message), so a failing AssertionError is attributable to the test.
    `python_functions=proof_*` (passed on the pytest command) makes pytest collect it."""
    return f"def proof_0():\n{_indent(body)}\n"


def verdict_from_junit(report: str) -> str | None:
    """The verdict pytest recorded about one proof, or nothing when it recorded none.

    pytest writes this without being asked twice: `--junit-xml` is built in, needs no
    plugin, and puts the exception's name in an attribute, so no terminal width and no
    summary-line wording applies to it.

    It exists because a verdict taken out of pytest's prose rests on a parser that is
    repaired three times in one day: a version moved the name off the summary line, an
    unparsable transcript was filed as noise, and the summary reason is cut to the terminal
    width so a partial match read as a different exception. Three repairs to one parser is
    the architecture rather than the bug.

    A failure whose exception is AssertionError is the proof's own assert firing, named or
    not: pytest can leave the name off, as for `assert x < y`. So is a `pytest.raises` or
    `pytest.warns` that saw nothing. Any other exception is a setup failure and proves
    nothing about the branch. An error is pytest failing to run the case at all, which is
    the same.

    Nothing at all where pytest wrote no usable record. That is not a verdict, and the
    caller asks the prose readings next rather than inventing one here."""
    from xml.etree import ElementTree

    try:
        root = ElementTree.fromstring(report)
    except ElementTree.ParseError:
        return None
    case = root.find(".//testcase")
    if case is None:
        return None
    if case.find("error") is not None:
        return "incidental"
    failure = case.find("failure")
    if failure is None:
        return "pass"
    return "divergence" if _FIRED.match(failure.get("message") or "") else "incidental"


def _classify(output: str, returncode: int, record: str) -> str:
    """pass | divergence | incidental | unreadable | error, from one pytest run of a proof.

    A failure whose exception is AssertionError is the test's own assert firing, and so is a
    `pytest.raises` or `pytest.warns` that saw nothing: a proven divergence. Any other
    exception is a setup failure and proves nothing about the branch, so it is incidental
    noise.

    THE RECORD IS ASKED FIRST AND PROSE IS THE FALLBACK, NAMED RATHER THAN SILENT. The
    prose readings are three patterns, because
    pytest has printed the exception's name in three different places across the versions
    this reader has met, and on pytest 9 the short-summary line carries no name at all.

    An unreadable transcript is its own answer, never incidental. Filing it as incidental
    puts a fired assertion in a noise bucket, so the proof is discarded and the loop reports
    clean. That happens on a box whose pytest prints a shape neither of the
    first two patterns matched. The two answers send a reader to different places:
    incidental is the generated test's fault and unreadable is ours."""
    if returncode == 124:
        return "error"
    # The record first, because pytest wrote it for a machine. The readings below take
    # pytest's prose, which is the fragile half and is here only to answer when no record
    # was written. That happens when pytest cannot start at all.
    recorded = verdict_from_junit(record)
    if recorded is not None:
        return recorded
    if returncode == 0 and "1 passed" in output:
        return "pass"
    if _ERRORED.search(output):
        return "incidental"
    match = _summary_reason(output) or _TB_LINE.search(output) or _RAISED.search(output)
    if match:
        return "divergence" if _FIRED.match(output, match.start(1)) else "incidental"
    return "unreadable"


def _summary_reason(output: str) -> re.Match[str] | None:
    """The short-summary line's reason, or nothing when pytest cut it to fit the terminal.

    A cut reason is refused rather than read. The two readings below it look at the
    traceback, which pytest writes at column zero and does not truncate, so falling through
    reaches the same verdict by a line whose shape does not depend on how wide somebody's
    window was."""
    match = _OUTCOME.search(output)
    if match is None or match.group(0).rstrip().endswith("..."):
        return None
    return match


@boundary
def _run(repo: Path, interpreter: str, test_source: str,
         timeout_seconds: float) -> tuple[int, str, str]:
    """Write one generated test into a temporary directory and run it.

    An edge. What the run MEANS is decided by the caller; this obtains an exit code and the
    output, and removes the directory either way."""
    with tempfile.TemporaryDirectory(prefix="l1-pyproof-") as directory:
        test_file = Path(directory) / "test_l1_coverage_proof.py"
        test_file.write_text(test_source)
        report = Path(directory) / "junit.xml"
        run = pytest_trace._run_untrusted(
            [interpreter, "-m", "pytest", str(test_file), "-q", "-p", "no:cacheprovider",
             "--tb=line", "-o", "python_functions=proof_*", f"--junit-xml={report}"],
            cwd=repo, env={}, timeout_seconds=timeout_seconds)
        # Read inside the directory, which is removed on the way out. The record is what the
        # caller settles the verdict from; the output is what a reader is shown.
        recorded = report.read_text() if report.is_file() else ""
    return run.returncode, (run.stdout or "") + (run.stderr or ""), recorded


# `unreadable` is a transcript this reader could not get a verdict out of, which is a fact
# about the reader rather than about the generated test. It has a bucket because a verdict
# with nowhere to be tallied is dropped on the way to the report, which is the same silence
# one step along.
EMPTY_OUTCOMES = {"divergence": 0, "incidental": 0, "pass": 0, "error": 0, "declined": 0,
                  "unreadable": 0}


def _prove_one(repo: Path, interpreter: str, gap: CoverageGap, import_path: str,
               repair_rounds: int, timeout_seconds: float,
               propose_fn: Callable[..., Answer | None],
               repair_fn: Callable[..., Answer | None],
               run_fn: Callable[..., tuple[int, str, str]]) -> tuple[str, str, str, str]:
    """One gap, proven or not. The loop is `prove_gap.prove_one`, shared with the Rust
    prover since 2026-09-02; what is here is Python's own three steps.

    THE THREE COLLABORATORS ARE PARAMETERS, as `prove.prove` already takes `model_call` and
    `run_generated`. They were module-level lookups, so the only way to test this loop was
    to patch the module's own globals, and a test that reaches in to replace what it is
    testing asserts against its own fixture. Those tests went in the 2026-08-17 sweep.

    Required, not defaulted. A default would put the real model call and a real subprocess
    one forgotten argument away from a test, which is the open-input failure this
    repository refuses everywhere else.

    The runner settles the verdict as well as executing it, because Python reads its verdict
    out of a second pass over the output while Rust's runner returns one. Doing that here
    keeps the shared loop's parameters to what genuinely differs."""
    def run(_gap: CoverageGap, _proposal: prove_gap.Answer, source: str) -> tuple[str, str]:
        rc, output, record = run_fn(repo, interpreter, source, timeout_seconds)
        return _classify(output, rc, record), output

    return prove_gap.prove_one(
        gap,
        propose=lambda g: propose_fn(g, import_path),
        render=render_test,
        run=run,
        repair=lambda g, source, output: repair_fn(g, import_path, source, output),
        # A test that errored in setup is the one worth another call: the model wrote a
        # fixture the module does not have, and the error names what was missing.
        repairable="incidental",
        rounds=repair_rounds,
    )


def _prove_module(repo: Path, relpath: str, interpreter: str, gaps: list[CoverageGap],
                  repair_rounds: int, timeout_seconds: float,
                  propose_fn: Callable[..., Answer | None],
                  repair_fn: Callable[..., Answer | None],
                  run_fn: Callable[..., tuple[int, str, str]]) -> tuple[list[CoverageProof], Outcomes]:
    """Every gap in one module. Threads the three collaborators through rather than
    reaching for the module's globals, for the reason `_prove_one` gives."""
    import_path = _import_path(repo, repo / relpath)

    def retain(gap: CoverageGap, explanation: str, source: str, failure: str) -> CoverageProof:
        return _retained_entry(relpath, gap, explanation, source, failure)

    return prove_gap.prove_each(
        gaps,
        lambda gap: _prove_one(repo, interpreter, gap, import_path, repair_rounds,
                               timeout_seconds, propose_fn, repair_fn, run_fn),
        retain,
        outcomes=dict(EMPTY_OUTCOMES),
    )


def _retained_entry(relpath: str, gap: CoverageGap, explanation: str, source: str,
                    failure: str) -> CoverageProof:
    """One retained Python proof. Named beside Rust's so a test can hold the two records to
    one shape: a field on one and not the other is how this report came to show a location
    on some proofs and not others."""
    return {"function": gap["function"], "language": "python",
            "location": f"{relpath}:{gap['line']}",
            "explanation": explanation, "test_source": source.strip(),
            "failure": failure.strip()}


@boundary
def _python_sources(repo: Path, measured: dict[str, frozenset[int]]) -> dict[str, str]:
    """The text of every file coverage measured, keyed the way coverage keys them.

    The one read the sweep's choosing needs, done at the edge so the choosing has none. A
    file that will not open is left out rather than given back empty: an empty module has no
    functions and no gaps, which reads as a file with nothing to prove instead of a file
    nobody could read."""
    read: dict[str, str] = {}
    for relpath in measured:
        try:
            read[relpath] = (repo / relpath).read_text(errors="ignore")
        except OSError:
            continue
    return read


def prove_coverage_repo(repo: Path, cap_per_module: int, repair_rounds: int,
                        timeout_seconds: float, python_executable: str | None,
                        progress: SweepProgress | None, max_attempts: int) -> Sweep:
    """Sweep the whole package: one coverage run to locate uncovered branches, then every module
    with uncovered branches is proven. Retained proofs (assertion-divergences) aggregate across
    the package. Directory-insensitive: the suite runs under the target's own interpreter."""
    # Read before anything else, so a ceiling of zero costs nothing: no interpreter probe,
    # no coverage run, no key, no network. A budget of nothing must be free to honour.
    if max_attempts <= 0:
        return {"retained": [], "attempted": 0, "outcomes": {}, "modules": 0,
                "detail": f"attempted nothing: the ceiling is {max_attempts}"}
    if not model_available():
        return {"retained": [], "attempted": 0,
                "detail": f"no coverage proofs generated: {llm.WHY[llm.unavailable_reason(llm.anthropic_sdk)]}"}
    interpreter, provenance = pytest_trace.resolve_interpreter(repo, python_executable)
    for module in ("pytest", "coverage"):
        available, why = pytest_trace._module_available(module, interpreter)
        if not available:
            return {"retained": [], "attempted": 0,
                    "detail": f"needs pytest and coverage.py in the target environment "
                              f"({provenance}): {why}"}
    cov = _uncovered_lines(repo, interpreter, timeout_seconds)
    if not cov["measured"]:
        return {"retained": [], "attempted": 0, "detail": f"coverage not measured: {cov['reason']}"}

    def gaps_of(source: str, lines: frozenset[int]) -> list[CoverageGap]:
        return python_facets.uncovered_gaps(python_facets.module_functions(source), lines)

    work, located, attempted_gaps = budget.gaps_to_attempt(
        cov["files"], _python_sources(repo, cov["files"]), gaps_of, cap_per_module, max_attempts)
    retained: list[CoverageProof] = []
    outcomes = dict(EMPTY_OUTCOMES)
    modules = 0
    for relpath, gaps in work:
        modules += 1
        if progress:
            progress(relpath, len(gaps), len(retained))
        # The real three, named at the one place that knows which they are.
        module_retained, module_outcomes = _prove_module(
            repo, relpath, interpreter, gaps, repair_rounds, timeout_seconds,
            propose, repair, _run)
        retained.extend(module_retained)
        for k in outcomes:
            outcomes[k] += module_outcomes[k]
    # `attempted` is every gap handed to a model, declines included: that is the unit that
    # cost money, and a budget that did not count the declines could not be reconciled.
    # `ran` is the subset that produced a test to execute, which is what the breakdown counts.
    attempted = sum(outcomes.values())
    ran = attempted - outcomes["declined"]
    detail = sweep_detail(len(retained), modules, located, outcomes, provenance,
                          coverage_prove.LAST_REFUSAL["reason"],
                          coverage_prove.LAST_REFUSAL["cause"])
    if ran:
        detail += (f"Of {ran} generated tests: {outcomes['divergence']} retained as "
                   f"behavioural divergences (bug proven), {outcomes['pass']} passed (branch correct), "
                   f"{outcomes['incidental']} errored on setup (kept out of findings), "
                   f"{outcomes['error']} timed out.")
    detail += ceiling_detail(attempted_gaps, located, max_attempts)
    return {"retained": retained, "attempted": attempted, "outcomes": outcomes, "modules": modules, "detail": detail}


@boundary
def _uncovered_lines(repo: Path, interpreter: str, timeout_seconds: float) -> dict:
    """{measured, files: {relpath: frozenset(missing lines)}, reason} from one branch-coverage
    run of the target's suite, via coverage.py's per-file missing_lines."""
    with tempfile.TemporaryDirectory(prefix="l1-pycov-") as directory:
        data_file = Path(directory) / ".coverage"
        report_file = Path(directory) / "coverage.json"
        env = {"COVERAGE_FILE": str(data_file)}
        run = pytest_trace._run_untrusted(
            [interpreter, "-m", "coverage", "run", "--branch", "-m", "pytest", "-q", "-p", "no:cacheprovider"],
            cwd=repo, env=env, timeout_seconds=timeout_seconds)
        if run.returncode == 124:
            return {"measured": False, "files": {}, "reason": "the suite timed out before coverage could be measured"}
        if run.returncode not in (0, 1):
            return {"measured": False, "files": {}, "reason": f"the suite did not complete a valid run (pytest exit {run.returncode})"}
        subprocess.run([interpreter, "-m", "coverage", "json", "-o", str(report_file)],
                       cwd=str(repo), env={**os.environ, **env}, capture_output=True, text=True, check=False)
        if not report_file.exists():
            return {"measured": False, "files": {}, "reason": "coverage produced no data"}
        try:
            report = json.loads(report_file.read_text())
        except (OSError, json.JSONDecodeError):
            return {"measured": False, "files": {}, "reason": "coverage report was unreadable"}
    return {"measured": True, "files": missing_by_file(report, repo), "reason": ""}


class FileCoverage(TypedDict, total=False):
    """One file's entry in coverage.py's JSON report. `missing_lines` is the only field this
    module reads; not total, because a report written by a version that spells it otherwise
    should be read as nothing missing rather than crash."""

    missing_lines: list[int]


class CoverageReport(TypedDict, total=False):
    """What `coverage json` writes for a whole run, keyed by path.

    Named because the parameter below said `CoverageGap`, which is one uncovered branch of
    one function. The body read `report["files"]`, and a gap has no files. Both names came
    out of the 2026-08-17 bulk rename that matched spellings rather than meanings, and
    nothing could see it until the annotations were checked."""

    files: dict[str, FileCoverage]


def missing_by_file(report: CoverageReport, repo: Path) -> dict[str, frozenset[int]]:
    """The uncovered lines a coverage report holds, for this repository's files only.

    A suite that imports an installed package reports coverage for it too, and those lines
    are not this repository's to answer for. A file with nothing missing is left out rather
    than carried as an empty set: the caller asks this what is uncovered."""
    root = repo.resolve()
    files: dict[str, frozenset[int]] = {}
    for path_str, data in report.get("files", {}).items():
        missing = data.get("missing_lines") or []
        if not missing:
            continue
        resolved = (repo / path_str).resolve()
        if root == resolved or root in resolved.parents:
            files[resolved.relative_to(root).as_posix()] = frozenset(int(n) for n in missing)
    return files
