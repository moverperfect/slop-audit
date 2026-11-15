"""A count is only comparable to a count the same instrument produced.

The self-audit ratchet stores how many vacuous paths the checker found and fails the build
when today's count is higher. A bare number cannot carry that comparison: when the checker
itself improves, the stored figure and the fresh one come from two different instruments and
the comparison means nothing.

This is the shape the instrument exists to name, one level up: a number that means different
things at two times, with nothing saying so. A ratchet that cannot tell "the code got worse"
from "the checker got better" teaches whoever meets it to run --record, which discards
whichever of the two it actually was.

So the baseline records what produced the number, and a comparison across two instruments
refuses rather than reporting a verdict it cannot support.

The identity has to move exactly when behaviour moves, which is why it is taken over the
parse tree with the prose removed. Taken over the bytes, it moves on a comment, the ratchet
refuses a comparison that was valid, and the lesson is the same one again: re-record without
reading.
"""

from __future__ import annotations

import json
import sys

import pytest

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "scripts"))
import self_audit


def test_the_recorded_baseline_names_the_checker_that_produced_it():
    """Without it the two numbers are not comparable and nothing can say so."""
    recorded = json.loads(self_audit.BASELINE.read_text())
    assert "vacuity_checker" in recorded, sorted(recorded)


def test_the_recorded_checker_is_the_one_running_now():
    """The baseline in the repository has to have been recorded by the checker in the
    repository, or the ratchet in the repository is comparing two instruments."""
    recorded = json.loads(self_audit.BASELINE.read_text())
    assert recorded["vacuity_checker"] == self_audit.vacuity_checker()


_RULE = "def f(x):\n    return x or 1\n"


def test_a_comment_leaves_the_identity_alone():
    """A comment decides nothing, so it is not a different instrument."""
    assert self_audit._rules_in(_RULE) == self_audit._rules_in(
        "# anything at all\n" + _RULE)


def test_a_docstring_leaves_the_identity_alone():
    """A docstring decides nothing either, and `ast.parse` keeps it where it drops a
    comment, so it is the one piece of prose this reader has to remove by name."""
    assert self_audit._rules_in(_RULE) == self_audit._rules_in(
        'def f(x):\n    """Say what it does."""\n    return x or 1\n')


def test_a_function_that_is_only_a_docstring_still_parses_back():
    """Removing the docstring empties the body, and a body cannot be empty. Without the
    `pass` that replaces it, taking the prose out raises instead of answering."""
    assert self_audit._rules_in('def f():\n    """Nothing else here."""\n')


def test_a_changed_rule_is_a_different_instrument():
    """The direction that has to keep working. A reading taken by a checker that decides
    differently is not comparable, and this is what says so."""
    assert self_audit._rules_in(_RULE) != self_audit._rules_in(
        "def f(x):\n    return x or 2\n")


@pytest.mark.parametrize("count,recorded,expect", [
    (7, 6, "regressed"),
    (5, 6, "improved"),
    (6, 6, "unchanged"),
])
def test_two_counts_from_one_checker_are_compared_as_before(count, recorded, expect):
    """The ratchet's whole job, unchanged where the instrument is the same."""
    assert self_audit.vacuity_verdict(count, {"vacuity": recorded,
                                              "vacuity_checker": "same"}, "same") == expect


@pytest.mark.parametrize("recorded,why", [
    ({"vacuity": 6, "vacuity_checker": "old"},
     "a baseline another checker produced, which is what made the false regression"),
    ({"vacuity": 6},
     "a baseline recorded before this rule, which carries no checker at all"),
], ids=["another-checker", "no-checker"])
def test_a_count_this_checker_did_not_produce_is_not_a_verdict(recorded, why):
    """Neither number is wrong. They answer different questions, and the honest report says
    the instrument moved rather than that the code did."""
    assert self_audit.vacuity_verdict(7, recorded, "new") == "incomparable", why
