"""A gate that read nothing must not print a clean line.

The pass line names two readings: "0 production god-files" and "finitely testable". Both
were printed whether or not anything was read. A repository the god-file indicator could not
parse got the same sentence as one it read and cleared.

That is the reading this instrument exists to refuse, on the instrument's own output. The
god-file indicator is already honest: handed a tree with no source it raises rather than
returning zero, and says a share over no files is absent. The gate then tested the value for
being a number, found it was not, appended no problem, and printed the zero itself.

Named on 2026-09-05 by the session working on the Honest Framework, which put the general
case better than the gherkin note here had: a measure unavailable where the discipline is
absent, whose silence reads as a pass, rewards the least organised codebase with the best
result. This file is that argument applied to our own gate.

The state half already had the machinery, `report.census_unread`, and it did not fire here
either: it needs declarations to have been found, and a tree with none has none.
"""

import subprocess

import pytest
from l1_analyzer import cli


def _ratchet(repo) -> int:
    """The type-escape baseline the pre-commit config runs with."""
    import re

    config = (repo / ".pre-commit-config.yaml").read_text()
    found = re.search(r"--max-type-escapes (\d+)", config)
    assert found, "the gate config no longer names a type-escape baseline"
    return int(found.group(1))


def boundary(fn):
    """Mark this file's one edge, and change nothing about it.

    Spelled here rather than imported. This is a test module, and its edge is its own."""
    return fn


@pytest.fixture
@boundary
def no_source(tmp_path):
    (tmp_path / "README.md").write_text("# documentation only\n")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return tmp_path


def test_a_tree_with_no_source_does_not_pass_the_gate(no_source, capsys):
    """Nothing was measured, so there is nothing to pass."""
    code = cli.main([str(no_source), "--gate"])
    printed = capsys.readouterr().out
    assert "0 production god-files" not in printed, printed
    assert code != 0 or "not measured" in printed.lower() or "unread" in printed.lower()


def test_the_line_says_which_reading_was_not_taken(no_source, capsys):
    """A refusal a reader cannot act on is a refusal that stops the work. It has to name
    the measure that could not answer, not merely decline to praise."""
    cli.main([str(no_source), "--gate"])
    printed = capsys.readouterr().out.lower()
    assert "god-file" in printed or "l1.17" in printed


def test_both_unmeasured_arms_of_one_line_answer_the_same_way(no_source, capsys):
    """One gate, one answer for a reading that was not taken.

    The thread-safety half settled this on 2026-08-16: an arm that read nothing says so in
    the line and does not fail the commit, because a commit fails on a reading that was
    taken and exceeded. The god-file half was written on 2026-09-05 to refuse instead, so
    the same docs-only tree got a pass from one half and a non-zero exit from the other, and
    nothing in the file made them agree. That is the two-owners shape, inside one sentence.
    """
    code = cli.main([str(no_source), "--gate", "--max-thread-exposed", "4"])
    printed = capsys.readouterr().out
    assert code == 0, printed
    assert "god-file concentration not measured" in printed, printed
    assert "thread-safety surface not measured" in printed, printed
    assert "Lower the baseline" not in printed, "an unread meter drove the ratchet"


def test_a_tree_the_gate_did_read_still_says_so(capsys):
    """The other direction, so the refusal cannot become a way of never passing. This
    repository has source, the indicator reads it, and the clean line is earned.

    The type-escape baseline is read from the config the gate runs with. It was written here
    as 18, and the gate refuses a baseline looser than reality as well as a count over it,
    so typing four escapes away made this copy of the number fail on code that had improved.
    A number pinned in two places is how one of them goes stale, which is the reason the
    sibling test in test_the_cli_paths_run.py already reads it from the config."""
    from pathlib import Path

    here = Path(__file__).resolve().parents[3]
    assert cli.main([str(here), "--gate", "--max-type-escapes", str(_ratchet(here)),
                     "--max-honest-code", "0"]) == 0
    assert "0 production god-files" in capsys.readouterr().out
