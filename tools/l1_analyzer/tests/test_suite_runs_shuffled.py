# scenario: shuffled puts the test names in the order one seed produces
# inherits: hd=tools/l1_analyzer/suite_runs.hd::shuffled -> feature=tools/l1_analyzer/features/suite_runs.feature::shuffled puts the test names in the order one seed produces
"""The three claims the scenario makes about shuffled, each as its own table of cases.

`shuffled : (names: list<str>, seed: int) -> list<str>` returns the same test names in the
order that seed produces, the same seed always gives the same order, and it declares no side
effect, so the order follows from the names and the seed alone.

Three tables, because the scenario makes three separable claims and a row of one table
cannot carry the other two:

  _SAME_NAMES   the output holds the same names the input held, nothing added and nothing
                dropped, written out as the sorted literal each row must produce.
  _ONE_ORDER    the same names and the same seed produce one order, however many times the
                function is called.
  _SEED_CHOOSES the seed is what produces the order, so distinct seeds over one list do not
                collapse to a single order. Without this the scenario's five replayable
                orders are one order and the seed is decoration.

Which permutation a given seed produces is not fixed by the scenario, and this file does not
invent one. See the GAPS note at the foot of the file.

The module has no implementation yet. The import below is the real one and it fails until
l1_analyzer/suite_runs.py exists, which is the red state this file is written in.
"""

from __future__ import annotations

from l1_analyzer.suite_runs import shuffled

# Six test names, as a pytest-style suite declares them. The values are representative: the
# scenario fixes nothing about what a test name looks like, only that the names come back.
_SIX = [
    "tests/test_card.py::test_a_card_names_its_repository",
    "tests/test_card.py::test_a_card_with_no_runner",
    "tests/test_report.py::test_a_report_keeps_the_whole_output",
    "tests/test_report.py::test_a_report_names_no_culprit",
    "tests/test_seed.py::test_every_run_draws_its_own_seed",
    "tests/test_seed.py::test_no_seed_is_fixed_in_advance",
]

# The same six names, sorted, written out rather than computed, so the expectation is a
# literal and not a value derived from the function under test.
_SIX_SORTED = [
    "tests/test_card.py::test_a_card_names_its_repository",
    "tests/test_card.py::test_a_card_with_no_runner",
    "tests/test_report.py::test_a_report_keeps_the_whole_output",
    "tests/test_report.py::test_a_report_names_no_culprit",
    "tests/test_seed.py::test_every_run_draws_its_own_seed",
    "tests/test_seed.py::test_no_seed_is_fixed_in_advance",
]

# Eight names, for the two tables that count distinct orders. Eight names have 40320
# orders, so a real shuffle collapsing several distinct seeds onto one order is not a thing
# this test has to allow for.
_EIGHT = [
    "a_test",
    "b_test",
    "c_test",
    "d_test",
    "e_test",
    "f_test",
    "g_test",
    "h_test",
]

# "it returns the same test names": every row's expectation is the exact multiset the output
# must hold, as a sorted literal. The first row is the absence case, the empty list of names,
# with its empty result written out instead of left to a default.
_SAME_NAMES = [
    {"names": [], "seed": 7, "expect": []},
    {"names": ["tests/test_only.py::test_the_one_test"], "seed": 7,
     "expect": ["tests/test_only.py::test_the_one_test"]},
    {"names": _SIX, "seed": 7, "expect": _SIX_SORTED},
    {"names": _SIX, "seed": 1559, "expect": _SIX_SORTED},
    {"names": _SIX, "seed": 0, "expect": _SIX_SORTED},
    {"names": _SIX, "seed": -4, "expect": _SIX_SORTED},
]

# "the same seed always gives the same order": one seed, called several times, yields one
# order. The expectation is the literal count of distinct orders those calls may produce.
_ONE_ORDER = [
    {"names": _EIGHT, "seed": 7, "calls": 3, "expect_distinct": 1},
    {"names": _EIGHT, "seed": 1559, "calls": 3, "expect_distinct": 1},
    {"names": [], "seed": 7, "calls": 3, "expect_distinct": 1},
]

# "the order that seed produces": the seed is what chooses the order, so these seeds do not
# all produce the same order. The expectation is the floor on distinct orders, not an exact
# count, because the scenario fixes no permutation for any seed.
_SEED_CHOOSES = [
    {"names": _EIGHT, "seeds": [1, 2, 3, 4, 5], "at_least_distinct": 2},
    {"names": _EIGHT, "seeds": [1559, 20260, 441, 8, 777777], "at_least_distinct": 2},
]


def probe_shuffled():
    """shuffled returns the same test names in the order that seed produces, and the same
    seed always gives the same order."""
    bad = []

    for case in _SAME_NAMES:
        got = shuffled(case["names"], case["seed"])
        if sorted(got) != case["expect"]:
            bad.append(
                f"shuffled({case['names']!r}, {case['seed']}) -> {got!r}, "
                f"whose names sorted are {sorted(got)!r}, "
                f"expected the same names {case['expect']!r}"
            )

    for case in _ONE_ORDER:
        orders = {
            tuple(shuffled(case["names"], case["seed"]))
            for _ in range(case["calls"])
        }
        if len(orders) != case["expect_distinct"]:
            bad.append(
                f"shuffled({case['names']!r}, {case['seed']}) called {case['calls']} times "
                f"produced {len(orders)} distinct orders, "
                f"expected {case['expect_distinct']}"
            )

    for case in _SEED_CHOOSES:
        orders = {tuple(shuffled(case["names"], seed)) for seed in case["seeds"]}
        if len(orders) < case["at_least_distinct"]:
            bad.append(
                f"shuffled({case['names']!r}, seed) over seeds {case['seeds']!r} "
                f"produced {len(orders)} distinct orders, "
                f"expected at least {case['at_least_distinct']}"
            )

    return bad


def test_shuffled_puts_the_test_names_in_the_order_one_seed_produces():
    faults = probe_shuffled()
    assert faults == [], "\n".join(faults)


# GAPS, carried with the file because the next reader of this test needs them:
#
# 1. Which order a seed produces is not fixed. The scenario says "the order that seed
#    produces" and names no order for any seed, so no row here pins one. A reader who wants
#    to replay the five orders a repository was measured in needs the seeding discipline
#    named (which generator, how the seed enters it), and the feature does not name it.
#    Owner: feature, and behind it suite_runs.hd.
# 2. The floor of 2 distinct orders over 5 distinct seeds was chosen here. The scenario says
#    the seed produces the order; it does not say how strongly the order must vary with the
#    seed. Owner: feature.
