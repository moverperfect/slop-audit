"""A gate run must be the build it is grading, or refuse to grade.

`uv run slop-audit-l1 . --gate` at this repository's root resolves to whatever
`slop-audit-l1` is first on PATH, which on Adam's laptop is a uv tool installed on
2026-09-12. The root project declares no dependency on the analyzer, so nothing imports this
tree and nothing said so. The September build read 61 Honest Code findings where this tree
reads 16, and on 2026-11-13 it told an agent to strip boundary declarations from functions
that read the filesystem. The agent spent an hour on findings that belonged to another build.

So the gate compares two directories: the package source the repository carries, and the
package source this process is running from. Those two tests are the whole rule. The third
guards the case the rule must not break, a gate run over somebody else's repository, which
carries no copy of this package and where the question does not arise.
"""

from __future__ import annotations

from pathlib import Path

from l1_analyzer import gate


def test_a_gate_over_this_package_from_another_build_refuses_and_names_both(tmp_path):
    fake_repo = tmp_path / "slop-audit"
    (fake_repo / "tools" / "l1_analyzer" / "l1_analyzer").mkdir(parents=True)
    refused = gate._a_different_analyzer_than_the_one_under_audit(fake_repo)
    assert refused is not None
    assert str(Path(gate.__file__).resolve().parent) in refused
    assert "--project tools/l1_analyzer" in refused


def test_a_gate_over_the_tree_it_is_running_from_is_allowed():
    running = Path(gate.__file__).resolve().parent
    repo = running.parent.parent.parent
    assert gate._a_different_analyzer_than_the_one_under_audit(repo) is None


def test_a_gate_over_a_repository_that_carries_no_copy_of_this_package_is_allowed(tmp_path):
    (tmp_path / "src").mkdir()
    assert gate._a_different_analyzer_than_the_one_under_audit(tmp_path) is None
