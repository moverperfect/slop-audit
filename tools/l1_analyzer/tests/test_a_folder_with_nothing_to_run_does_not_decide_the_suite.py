"""A part with nothing to run is not a part that could not run, and conflating them cost a row.

K-Dense-AI/scientific-agent-skills is collected one folder at a time, 157 of them, because
its own conftest asks for that. `collection_targets` keeps every directory under `tests/` on
purpose: two of the skills the project asks us to collect are `tests/_contract` and
`tests/_meta`, so a folder holding no test file is expected rather than a filtering mistake.

pytest exits 5 when it collected no test. `worst` returned the first code that was not 0 or
1, so one empty folder among 157 decided the whole reading, and the row then read "coverage
not measured: the test suite did not complete a valid run (pytest collected no tests)" beside
its own quotation of "40 passed, 21 subtests passed in 1.14s" from the folders that did run.
Its L1.19, its line share and its L1.20 were all absent.

The first two cases are the only ones that distinguish the fix: the last two pass under
either version, so a suite of just those would have tested nothing.
"""

from __future__ import annotations

from l1_analyzer import pytest_trace


def test_an_empty_folder_among_passing_ones_does_not_fail_the_suite():
    assert pytest_trace.worst([0, 5, 0]) == 0


def test_a_part_that_genuinely_could_not_run_still_decides():
    assert pytest_trace.worst([0, 5, 2]) == 2


def test_a_suite_where_every_part_collected_nothing_still_says_so():
    """The one case where exit 5 is an answer about the suite."""
    assert pytest_trace.worst([5, 5, 5]) == 5


def test_a_failed_test_beside_an_empty_folder_is_still_a_failed_test():
    assert pytest_trace.worst([0, 5, 1]) == 1


def test_no_parts_at_all_is_unchanged():
    assert pytest_trace.worst([]) == 4


def test_the_provenance_counts_the_empty_folders_beside_the_failing_ones():
    said = pytest_trace.over_folders(["tests/a", "tests/b", "tests/c"], ["tests/b"],
                                     a_workspace=False, empty=1, crashed=[])
    assert "3 of them" in said
    assert "tests/b" in said
    assert "folders holding no test file: 1 of 3" in said


def test_a_run_with_no_empty_folders_says_nothing_about_them():
    said = pytest_trace.over_folders(["tests/a"], [], a_workspace=False, empty=0, crashed=[])
    assert "holding no test file" not in said
