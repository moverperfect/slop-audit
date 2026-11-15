"""Our import mode must come from the run's evidence, because either fixed choice is wrong.

`pytest_arguments` passed `--import-mode=importlib` to every repository. The reason was
sound: prepend refused eleven rows with "No module named 'tests.unit'", and that is a fact
about how we invoked pytest rather than about the project. Fixing it the other way has the
mirror-image cost, and that cost reached the data. Under importlib pytest does not put a test
file's own directory on sys.path, so a test importing a sibling test module by bare name
cannot import at all.

Measured on shareAI-lab/learn-claude-code at 7226f555, one clone and two runs a minute apart:
our flags gave "2 failed, 491 passed, 1 error" and the project's own default gave "2 failed,
497 passed" with no error. The project ships no pytest.ini, no [tool.pytest.ini_options], no
setup.cfg, no tox.ini and no root conftest.py, so prepend is how it runs itself. We lost six
of its tests and manufactured the one collection error, and its row then read "packages
pytest could not find: test_skill_loading", which is a sentence about us pointing at them.

The third test is the one that matters most. The repair must fire on a dotted name and must
NOT fire on a bare one, and the first draft of it could not have told them apart: it asked
`missing_imports`, which strips a name to its top-level part on purpose, so `tests.unit`
arrives there as `tests` and no name it returns ever carries a dot.
"""

from __future__ import annotations

from pathlib import Path

from l1_analyzer import pytest_trace


def test_the_fixed_flag_is_gone_from_every_invocation():
    for shipping_pytest_cov in (True, False):
        assert "--import-mode=importlib" not in pytest_trace.pytest_arguments(shipping_pytest_cov)


def test_a_dotted_test_package_asks_for_importlib(tmp_path):
    added, said = pytest_trace.repaired_arguments(
        "ERROR tests/unit/test_a.py\nE   ModuleNotFoundError: No module named 'tests.unit'",
        [], tmp_path)
    assert added == ["--import-mode=importlib"]
    assert "dotted test package" in said


def test_a_bare_sibling_import_does_not_ask_for_importlib(tmp_path):
    """learn-claude-code's own case: importlib is what breaks this, so the repair that fires
    on a dotted name must stay silent here. A repair that fired would lose the six tests
    again, on the retry rather than the first run."""
    added, said = pytest_trace.repaired_arguments(
        "tests/test_subprocess_output_encoding.py:12: in <module>\n"
        "    from test_skill_loading import load_lesson\n"
        "E   ModuleNotFoundError: No module named 'test_skill_loading'",
        [], tmp_path)
    assert added == []
    assert said == ""


def test_the_flag_is_not_added_twice_when_a_retry_already_holds_it(tmp_path):
    added, _said = pytest_trace.repaired_arguments(
        "No module named 'tests.unit'", ["--import-mode=importlib"], tmp_path)
    assert added == []


def test_the_whole_name_pattern_keeps_the_dots_the_stripped_one_drops():
    output = "No module named 'tests.unit'"
    assert pytest_trace._MISSING_WHOLE_NAME.findall(output) == ["tests.unit"]
    assert pytest_trace._MISSING.findall(output) == ["tests"]
    assert not any("." in name for name in pytest_trace.missing_imports(output))


def test_both_of_pytest_s_stdin_refusals_ask_for_the_same_flag():
    """pytest refuses a suite that reads stdin in two different sentences, and we matched one.

    A suite calling `sys.stdin.read()` while pytest imports it gets "reading from stdin while
    output is captured! Consider using `-s`."; one that asks the file for its descriptor gets
    "redirected stdin is pseudofile, has no fileno()". Both are pytest's capture refusing the
    same thing and `-s` answers both. Matching only the second meant the first ran somebody's
    suite to no purpose and the row reported a project whose tests never ran, with no repair
    offered. Found on 2026-11-13 by a fixture built to reach the repair bound: it read stdin,
    and the harness never offered it the flag its own table names.
    """
    for said in ("E   OSError: pytest: reading from stdin while output is captured!  "
                 "Consider using `-s`.",
                 "ValueError: redirected stdin is pseudofile, has no fileno()"):
        added, why = pytest_trace.repaired_arguments(said, [], Path("."))
        assert added == ["-s"], said
        assert "reads stdin" in why
