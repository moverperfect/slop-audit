"""A uv workspace keeps its suites in its members, and we were measuring its root.

Every other reason to collect folder by folder is something the run did, and the rule in
`collection_targets` is right that the trigger is what the run did rather than which
repository it was. A workspace is the one case where the fact is not in the output: the root
holds a handful of stray tests, so the root run prints a counts line and looks exactly like a
project whose tree collects normally, and the fallback never fires.

crewAIInc/crewAI at 9b38b545, measured on 2026-11-13, read `3/60 decision branches exercised
by tests ... lines 65/202`. 202 lines is not crewAI. Its code is in five members named by its
own root `pyproject.toml`, and its own `.github/workflows/tests.yml` runs `cd lib/crewai &&
uv run pytest`, `cd lib/crewai-tools && uv run pytest` and `uv run pytest lib/cli/tests
lib/crewai-core/tests lib/crewai-files/tests`. It never runs pytest at the root at all.

The last test is the one that keeps the change confined: a tree that declares no workspace
must behave exactly as it did before, because every other repository in the panel is one.
"""

from __future__ import annotations

from l1_analyzer import pytest_collection, pytest_trace

A_PASSING_ROOT_RUN = "3 passed in 0.42s"


def _a_workspace(root, members: tuple[str, ...], with_tests: tuple[str, ...]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    listed = ", ".join(f'"{name}"' for name in members)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "fixture-workspace"\nversion = "0"\n\n'
        f"[tool.uv.workspace]\nmembers = [{listed}]\n")
    for member in with_tests:
        suite = root / member / "tests"
        suite.mkdir(parents=True, exist_ok=True)
        (suite / "test_a.py").write_text("def test_a():\n    assert True\n")


def test_the_members_that_hold_a_suite_are_named_and_the_others_are_not(tmp_path):
    _a_workspace(tmp_path, ("lib/*",), ("lib/one", "lib/two"))
    (tmp_path / "lib" / "three").mkdir(parents=True)
    assert pytest_collection.workspace_members(tmp_path) == ["lib/one", "lib/two"]


def test_a_workspace_is_collected_by_member_even_when_the_root_run_looked_fine(tmp_path):
    """The case the old code got wrong. A root run that printed a counts line satisfied
    `_ran_tests`, so `collection_targets` returned nothing and the row reported the root."""
    _a_workspace(tmp_path, ("lib/*",), ("lib/one", "lib/two"))
    stray = tmp_path / "tests"
    stray.mkdir()
    (stray / "test_root.py").write_text("def test_root():\n    assert True\n")
    assert pytest_collection.collection_targets(tmp_path, A_PASSING_ROOT_RUN) == ["lib/one", "lib/two"]


def test_a_glob_that_matches_nothing_leaves_the_tree_alone(tmp_path):
    _a_workspace(tmp_path, ("packages/*",), ())
    assert pytest_collection.workspace_members(tmp_path) == []
    assert pytest_collection.collection_targets(tmp_path, A_PASSING_ROOT_RUN) == []


def test_a_tree_that_declares_no_workspace_behaves_exactly_as_before(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "ordinary"\nversion = "0"\n')
    suite = tmp_path / "tests"
    (suite / "unit").mkdir(parents=True)
    (suite / "unit" / "test_a.py").write_text("def test_a():\n    assert True\n")
    assert pytest_collection.workspace_members(tmp_path) == []
    assert pytest_collection.collection_targets(tmp_path, A_PASSING_ROOT_RUN) == []
    assert pytest_collection.collection_targets(tmp_path, "") == ["tests/unit"]


def test_a_pyproject_that_will_not_parse_as_toml_is_still_read(tmp_path):
    """Matched on the text rather than parsed, because a parser would refuse the whole file
    over a syntax error elsewhere in somebody else's repository."""
    (tmp_path / "lib" / "one" / "tests").mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "x"\nthis line is not toml at all\n\n'
        '[tool.uv.workspace]\nmembers = ["lib/one"]\n')
    assert pytest_collection.workspace_members(tmp_path) == ["lib/one"]


def test_the_provenance_names_a_workspace_rather_than_a_conftest():
    a_workspace = pytest_trace.over_folders(["lib/one", "lib/two"], [], a_workspace=True, empty=0,
                                             crashed=[])
    assert "uv workspace" in a_workspace
    assert "conftest" not in a_workspace
    a_conftest = pytest_trace.over_folders(["tests/one"], [], a_workspace=False, empty=0, crashed=[])
    assert "conftest" in a_conftest
    assert "uv workspace" not in a_conftest
