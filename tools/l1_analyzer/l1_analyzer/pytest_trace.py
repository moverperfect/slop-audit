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
import subprocess
import tempfile
from pathlib import Path
from typing import TypedDict

from l1_analyzer import disclosure, incomplete
from l1_analyzer.harness import (
    L1Result,
    _first_line,
    _module_available,
    _na,
    _run_untrusted,
    coverage_band,
    determinism_band,
    panel_seeds,
    resolve_interpreter,
)
from l1_analyzer.pytest_collection import (
    _MOST_REPAIRS,
    _pytest_summary,
    collectable_folders,
    collection_losses,
    collection_targets,
    errored_note,
    missing_note,
    pytest_arguments,
    ran_without,
    refused_arguments,
    repaired_arguments,
    repairs_exhausted,
    setup_losses,
    uncollected_note,
    without,
    workspace_members,
)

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
        collectable = collectable_folders(repo)
        for _ in range(_MOST_REPAIRS):
            dropped = refused_arguments(spoke, arguments) if run.returncode not in (0, 1) else []
            added, why_added = repaired_arguments(spoke, arguments, collectable)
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
                    or repaired_arguments(spoke, arguments, collectable)[0]):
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
    # The folders a retry could collect, read once for the whole measurement rather than
    # inside the repair loop: five seeds and three repairs asked the filesystem fifteen times
    # for a fact that cannot change while one repository is measured.
    collectable = collectable_folders(repo)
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
            added, why_added = repaired_arguments(spoke, arguments, collectable)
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
                    or repaired_arguments(spoke, arguments, collectable)[0]):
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
