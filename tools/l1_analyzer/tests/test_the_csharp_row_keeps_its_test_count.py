"""A C# row must say how many tests ran, and the number was being read and thrown away.

`dotnet test` prints its summary once per target framework, and that line carries the count:
"Passed!  - Failed: 0, Passed: 2645, Skipped: 0, Total: 2645, Duration: 2m 14s". Three
patterns in the tracer read that line to decide whether a suite ran, and none of them kept
the number, so a kept answer could say a suite passed and not say how many tests did. Worse,
`_run_summary` is appended only on a refusal or a failed run, so the counts survived exactly
when the suite did badly and vanished when it passed.

The count is the most direct evidence that a suite executed, which is the only question a
repair pass asks. On 2026-11-13 the C# lane had to run three suites a second time by hand to
answer it, because not one of the 75 kept answers held a count.

The last test is what stops the fix printing "(0 tests reported)" over a runner whose summary
is worded differently, which would be a claim about somebody's suite that we had not read.
"""

from __future__ import annotations

from l1_analyzer import csharp_trace, dotnet_output

A_PASSING_RUN = ("Passed!  - Failed: 0, Passed: 12, Skipped: 0, Total: 12, "
                 "Duration: 1 s - X.Tests.dll (net10.0)")
TWO_FRAMEWORKS = (
    "Passed!  - Failed: 0, Passed: 12, Skipped: 0, Total: 12, Duration: 1 s - X.dll (net10.0)\n"
    "Passed!  - Failed: 0, Passed: 8, Skipped: 0, Total: 8, Duration: 1 s - X.dll (net472)")


def test_one_summary_line_is_counted():
    assert dotnet_output._tests_counted(A_PASSING_RUN) == 12


def test_a_multi_targeted_suite_sums_its_frameworks():
    """Two frameworks are two summaries of two different runs of the same tests, and the
    suite reported both, so the row reports both."""
    assert dotnet_output._tests_counted(TWO_FRAMEWORKS) == 20


def test_a_run_that_printed_no_count_is_counted_as_nothing():
    assert dotnet_output._tests_counted("MSBUILD : error MSB1009: Project file does not exist.") is None


def test_the_row_reports_the_count_and_still_tallies_the_runs():
    got = csharp_trace._determinism_verdict([(0, A_PASSING_RUN), (0, A_PASSING_RUN)],
                                            "dotnet 10.0.403", 3600.0)
    assert "12 tests reported" in str(got["details"]), got["details"]
    assert str(got["value"]) == "2/2", got["value"]


def test_five_runs_of_one_suite_are_not_five_times_the_tests():
    """The largest count any run reported, not the sum across runs."""
    got = csharp_trace._determinism_verdict([(0, A_PASSING_RUN)] * 5,
                                            "dotnet 10.0.403", 3600.0)
    assert "12 tests reported" in str(got["details"]), got["details"]
    assert "60 tests" not in str(got["details"])


def test_a_runner_that_words_its_summary_differently_gets_no_invented_count():
    got = csharp_trace._determinism_verdict(
        [(0, "Test run completed. 7 tests succeeded.")], "dotnet 10.0.403", 3600.0)
    assert "tests reported" not in str(got["details"]), got["details"]


def test_a_generator_of_outcomes_is_still_tallied():
    """`outcomes` is typed Iterable and `determinism_tally` consumes it, so reading it here
    for the count has to materialise it first or the tally finds nothing left."""
    got = csharp_trace._determinism_verdict(
        ((0, A_PASSING_RUN) for _ in range(3)), "dotnet 10.0.403", 3600.0)
    assert str(got["value"]) == "3/3", got["value"]
    assert "12 tests reported" in str(got["details"])


def test_a_terminal_first_run_is_still_the_only_run_made():
    """THE REGRESSION THIS COUNTER NEARLY SHIPPED. `outcomes` is a generator that MAKES each
    run as it is read, and the tally stops reading once a run proves the suite cannot run.
    The first version of the counter called `list(outcomes)` to find the largest count, which
    ran a stranger's suite five times to learn what the first run had already settled.
    `test_a_terminal_run_stops_the_remaining_runs_from_being_made` in test_csharp_trace.py
    caught it; this asserts it from the counting side.
    """
    made: list[int] = []

    def runs():
        for number in range(1, 6):
            made.append(number)
            yield 1, "MSBUILD : error MSB1009: Project file does not exist."

    csharp_trace._determinism_verdict(runs(), "dotnet 10.0.403", 3600.0)
    assert made == [1], made
