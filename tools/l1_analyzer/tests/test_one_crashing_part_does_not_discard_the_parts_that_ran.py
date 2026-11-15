"""One part that could not run must not discard the parts that did, and must be named.

K-Dense-AI/scientific-agent-skills is collected one folder at a time, 157 of them, because
its own conftest asks for that. One folder exits 3, pytest's internal error, and `worst`
returned the first code that was not 0, 1 or 5, so that single crash discarded the coverage
of the 74 folders that held tests and ran. Three consecutive instruments produced no L1.19,
no line share and no L1.20 for it.

The codebase already answers this at a finer granularity: huggingface/diffusers reports a
share with "503 test module(s) did not import, so this share is over the modules that did".
A part that could not run is that same fact at the granularity of a folder.

AND THE ROW COULD NOT SAY WHICH PART. "pytest hit an internal error" named no folder and
quoted nothing it printed, the crashed folder was listed among "folders whose tests did not
pass", and `disclosure.tail` keeps the END of the joined output, which with 157 folders was
the last folder's "40 passed in 0.97s". So the one part a reader needed was the one part
never shown.
"""

from __future__ import annotations

from l1_analyzer import pytest_trace


def test_one_crashing_part_among_passing_ones_does_not_fail_the_suite():
    assert pytest_trace.worst([0, 3, 0]) == 0


def test_a_suite_where_no_part_ran_still_reports_the_crash():
    assert pytest_trace.worst([3, 3, 3]) == 3


def test_a_failing_test_outranks_a_crashed_part_because_it_is_a_measurement():
    assert pytest_trace.worst([0, 3, 5, 1]) == 1


def test_a_usage_or_collection_error_in_one_part_behaves_the_same_way():
    """Exit 4 was not seen doing this. It is set aside with 3 because the module level
    already discloses exactly this case, and because the next repository to hit one would
    otherwise lose every other folder in the same way. Exit 2 is NOT set aside; see below."""
    assert pytest_trace.worst([0, 4, 0]) == 0
    assert pytest_trace.worst([4]) == 4


def test_a_part_that_only_had_nothing_to_run_is_still_separate():
    assert pytest_trace.worst([5, 5, 5]) == 5
    assert pytest_trace.worst([3, 5]) == 3


def test_a_crashed_folder_is_named_apart_from_a_failing_one():
    said = pytest_trace.over_folders(
        ["tests/a", "tests/b", "tests/c"], ["tests/b"],
        a_workspace=False, empty=0, crashed=["tests/c"])
    assert "folders whose tests did not pass: tests/b" in said
    assert "folders where pytest itself could not run" in said
    assert "tests/c" in said.split("could not run")[1]
    # The reading is over the parts that ran, and the row says how many those were.
    assert "over the 2 that did" in said


def test_a_run_with_no_crashed_folders_says_nothing_about_them():
    said = pytest_trace.over_folders(["tests/a"], [], a_workspace=False, empty=0, crashed=[])
    assert "could not run" not in said


def test_an_interrupted_part_still_decides_because_the_interruption_may_be_ours():
    """Exit 2 is deliberately not set aside. On this host an interruption is as likely to be
    ours as theirs: four lanes share 24 cores and the kernel's OOM killer has already taken
    one measurement. Setting it aside would publish a share over the remaining folders and
    say nothing about our own interference having narrowed it. A reading narrowed by us must
    refuse rather than shrink quietly."""
    assert pytest_trace.worst([0, 5, 2]) == 2
    assert pytest_trace.worst([0, 3, 2]) == 2


def test_our_own_timeout_code_is_never_swallowed_either():
    """124 is this harness's own stopwatch and reaches callers before this function, but if
    one ever arrives here it must decide rather than be set aside with the crashes."""
    assert pytest_trace.worst([0, 0, 124]) == 124
