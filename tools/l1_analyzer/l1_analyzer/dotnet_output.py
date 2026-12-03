"""What `dotnet test` printed, read for the facts a row can carry.

Both of a run's streams are read as one text, because the runner prints its build banners on
stdout and a test host's refusal to start on stderr, and a reader of either stream alone keeps
the line saying a run began and throws away the line saying why it stopped.

The rest reads the summary the runner prints last: whether a suite built and ran at all, how
many tests it reported, and what each target framework said. A suite that targets several
frameworks prints one summary per framework, so a count of tests is a sum over them and a
verdict is a sentence per target rather than whichever summary happened to come last.

Both indicators read this output, so it sits below both rather than inside one of them. Split
out of `csharp_trace` on 2026-11-16, when that module crossed the god-file line a second time,
following `js_output` in the JavaScript lane the same day.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator

from l1_analyzer import disclosure

# `dotnet test` prints one of these banners only when the test runner actually executed a
# suite. Their absence means the build failed or no tests were discovered, not 0/5.
# `dotnet test` prints "Failed:     2" in its own banner. A non-zero count there is a test
# that failed; a zero count with a non-zero exit code is the build.
_NONZERO_FAILED = re.compile(r"Failed:\s*([1-9]\d*)")
_RAN = ("Passed!", "Failed!", "Passed: ", "Failed: ", "Total tests:", "Passed :", "Failed :")


def _printed(stdout: str, stderr: str) -> str:
    """Both of a run's streams as one text, so a reason printed on either one is read.

    `dotnet test` prints its build and its test banners on stdout and the test host's own
    refusal to start on stderr, and `disclosure.tail` reads the second stream only when the
    first is empty. Cysharp/UniTask ended on stdout with "A total of 1 test files matched the
    specified pattern" while stderr named the .NET 7 runtime its test host needs and could not
    find, so the refusal kept the line saying a run began and threw away the line saying why
    it stopped. Devolutions/UniGetUI and MathewSachin/Captura refused the same way."""
    return f"{stdout}\n{stderr}"


# One `dotnet test` run summary and the target framework it belongs to. The runner prints one
# of these per framework, each ending in the assembly and its target: "Passed!  - Failed: 0,
# Passed: 2645, Skipped: 0, Total: 2645, Duration: 2m 14s - MahApps.Metro.Tests.dll (net6.0)".
_RUN_SUMMARY_LINE = re.compile(r"^\s*(Passed|Failed)!.*?\(([^()]+)\)\s*$", re.MULTILINE)


def _across_targets(output: str) -> str:
    """Every target framework this run reported, with what each one said, or nothing when it
    reported fewer than two. No I/O, so it is a value.

    A multi-targeted suite prints one summary per framework and the tail keeps the end, so a
    reader of the row saw whichever came last. MahApps/MahApps.Metro builds for net462, net6.0,
    net8.0-windows and net9.0-windows; net462 and net6.0 each passed 2,645 tests and the two
    newer targets fail real assertions, so the run exits non-zero because tests failed and
    "0 of 1 runs passed cleanly" is honest. What a reader could not do was reconcile that count
    with the "Passed! - Failed: 0, Passed: 2645" the tail had kept. Measured on a Windows
    runner on 2026-11-12.

    Nothing for a single-target suite, whose tail already says everything there is to say."""
    found = _RUN_SUMMARY_LINE.findall(output)
    if len(found) < 2:
        return ""
    said = ", ".join(f"{target} {verdict.lower()}" for verdict, target in found)
    return f" | across {len(found)} target frameworks: {said}"


def _run_summary(output: str) -> str:
    """What one `dotnet test` run said, for a refusal or for the list of runs that failed.

    The END of the output. This passed `_first_line` until 2026-11-10, and `dotnet test`
    opens with "Determining projects to restore...", so every failing run was described by a
    line that says only that the command started. Three C# repositories re-measured that day
    reported `0/5` runs passed with that sentence against all three. `dotnet test` prints its
    counts last, as "Failed! - Failed: 3, Passed: 40".

    And every target framework the run reported, after the tail, because the end of the output
    is one framework's summary when a suite multi-targets. See `_across_targets`.
    """
    return disclosure.tail(output, "") + _across_targets(output)


def _ran_tests(output: str) -> bool:
    """True when `dotnet test` actually built and ran a suite, false when nothing ran (a build
    error, a test host that would not start, or a project with no discovered tests).

    Both indicators ask it. For L1.20 it separates a real determinism data point from a suite
    that never executed. For L1.19 it decides whether a Cobertura report is evidence at all:
    coverlet writes one when the session closes whether or not a test ran, so a report alone
    does not say that anything was traced."""
    return any(marker in output for marker in _RAN)


# HOW MANY TESTS ONE `dotnet test` RUN REPORTED. The runner prints its summary once per
# target framework, so a multi-targeted suite prints several and they sum:
# "Passed!  - Failed: 0, Passed: 2645, Skipped: 0, Total: 2645, Duration: 2m 14s".
#
# `_RAN`, `_RUN_SUMMARY_LINE` and `_NONZERO_FAILED` all read that line already and none of
# them kept the number, so a kept answer could say a suite passed and not say how many tests
# did. `_run_summary` is appended only on a refusal or a failed run, so the counts survived
# exactly when the suite did badly and vanished when it passed. The count is the most direct
# evidence that a suite executed, which is the only question a repair pass asks. The C# lane
# had to run three suites a second time by hand on 2026-11-13 to answer it, because not one
# of the 75 kept answers held a count.
_RUN_TOTAL = re.compile(r"\bTotal:\s*(\d+)")


def _tests_counted(output: str) -> int | None:
    """How many tests this run reported, summed over every framework's summary, or None when
    the run printed no count. Reads a string and decides nothing else."""
    found = [int(number) for number in _RUN_TOTAL.findall(output)]
    return sum(found) if found else None


def _counting(runs: Iterable[tuple[int, str]], into: list[int]) -> Iterator[tuple[int, str]]:
    """Each run passed straight through, with the count it reported appended to `into`.

    AT MODULE LEVEL AND NOT INSIDE THE VERDICT, because `_determinism_verdict` may hold no
    loop of its own: `test_neither_language_keeps_a_loop_of_its_own` parses that function and
    fails on any `for` or `while`, since a language that keeps its own loop is a language that
    can drift on any of the four rules the shared tally owns. This loop counts tests and not
    runs, and the guard cannot tell the difference, which is the right way round for a guard
    on the rule the whole panel rests on.

    A generator, so the tally still decides when to stop reading. `determinism_tally` stops
    once a run proves the suite cannot run, and `outcomes` MAKES each run as it is read, so
    anything eager here runs a stranger's suite five times to learn what the first run
    settled.
    """
    for code, output in runs:
        found = _tests_counted(output)
        if found is not None:
            into.append(found)
        yield code, output
