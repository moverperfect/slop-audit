"""L1.19 over a checkout: the repository's own steerable paths over its own total paths.

The sum, not an average of the functions. A repository of many tiny settled functions and
one large unsteerable one is mostly unsteerable, and averaging the functions would say the
opposite. The three functions below were counted by hand and the arithmetic is written out
in the assertions rather than left for the reader to redo.

The test tree is there to be excluded. L1.19 reads the production scope, and a decision
inside a test file is not a decision in the code being measured.
"""

import pathlib
import subprocess

import pytest
from l1_analyzer import paths

GRADE = '''
def grade(score, bonus):
    total = score + bonus
    if total > 90:
        return "A"
    if total > 80:
        return "B"
    return "C"
'''

COUNTER = '''
class Counter:
    def bump(self):
        self.count = self.count + 1

    def over(self, limit):
        if self.count > limit:
            return 1
        return 2
'''

A_TEST = '''
def test_grade_is_a_letter():
    if grade(100, 0) == "A":
        assert True
    assert grade(0, 0) == "C"
'''


@pytest.fixture
def repository(tmp_path) -> pathlib.Path:
    """One checkout: two production files and one test file."""
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "grade.py").write_text(GRADE)
    (tmp_path / "src" / "counter.py").write_text(COUNTER)
    (tmp_path / "tests" / "test_grade.py").write_text(A_TEST)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return tmp_path


def test_the_share_is_the_repositorys_paths_not_an_average_of_its_functions(repository):
    """grade has three paths and a test of it steers all three. bump has one path and no
    decision. over has two paths and its only decision reads a field bump writes, so a
    test of over steers neither. Four steerable paths out of six."""
    reading = paths.path_shares(repository, "python")
    assert reading["functions"] == 3
    assert reading["total"] == 6
    assert reading["exercisable"] == 4
    assert reading["share"] == pytest.approx(4 / 6)


def test_the_function_counts_sit_beside_the_share(repository):
    """Two functions a test steers completely, and one it cannot steer at all."""
    reading = paths.path_shares(repository, "python")
    assert reading["fully_steerable"] == 2
    assert reading["not_steerable_at_all"] == 1
    assert reading["unread_functions"] == 0
    assert reading["shapes"] == {"field": 1}


def test_a_decision_in_the_test_tree_is_not_a_decision_in_the_code(repository):
    """The test file holds a function with a branch in it. Counting it would measure the
    fixtures. Three functions are read, and the test file's is not one of them."""
    with_tests = paths.path_shares(repository, "python")["functions"]
    (repository / "tests" / "test_more.py").write_text(A_TEST.replace("grade_is", "more_is"))
    assert paths.path_shares(repository, "python")["functions"] == with_tests


def test_a_language_with_no_vocabulary_is_refused_by_name_rather_than_scored(repository):
    """A zero would read as a finding about the code. A refusal names what is missing."""
    reading = paths.path_shares(repository, "ruby")
    assert "ruby" in reading["refused"]
    assert "share" not in reading


def test_the_row_says_how_much_of_itself_its_largest_function_is(repository):
    """Path counts multiply inside a function and add across functions, so one function can
    hold almost every path a repository has, and the share is then a reading of that one
    function. grade holds three of the six paths here, which is half of them."""
    reading = paths.path_shares(repository, "python")
    assert reading["largest_function_share"] == pytest.approx(3 / 6)


def test_the_median_function_sits_beside_the_sum_because_the_sum_is_not_the_middle(repository):
    """The three functions score 1.0, 1.0 and 0.0, so the middle one is 1.0 while the
    repository's own paths come out at two thirds. Both are true and they are not the
    same statement."""
    reading = paths.path_shares(repository, "python")
    assert reading["median_function_share"] == 1.0
    assert reading["share"] == pytest.approx(4 / 6)
