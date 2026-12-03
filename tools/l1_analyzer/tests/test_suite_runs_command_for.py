# scenario: command_for builds one run's command and records which side chose the order
# inherits: hd=tools/l1_analyzer/suite_runs.hd::command_for -> feature=tools/l1_analyzer/features/suite_runs.feature::command_for builds one run's command and records which side chose the order
"""Which side chose the order of one run, for both kinds of runner.

`command_for : (runner: Runner, names: list<str>, seed: int) -> Command invokes shuffled`
has two halves and section 6 settles both. A runner that randomizes for itself is given the
seed and shuffles its own order, so the Command records "runner". A runner that cannot
randomize is handed the test names shuffled from the seed, so the Command records "harness".
ShuffledBy has exactly those two words, and every command carries one of them.

The cases below are built from the Runner record's two flags and never from a real runner's
spelling. Section 6 still owes which runners accept an order handed to them and which exit
status each runner uses for each verdict, so nothing here names a runner, a flag or a status
that a real runner uses. `program` and the spelling of `arguments` are not fixed by the
scenario and are not asserted.
"""

from l1_analyzer.suite_runs import command_for

_NAMES = [
    "tests/test_alpha.py::test_one",
    "tests/test_beta.py::test_two",
    "tests/test_gamma.py::test_three",
]

_SEED = 20261129

# Each row is one Runner's two flags, the names and the seed handed in, and the one word
# ShuffledBy must carry. The two rows with no names are the boundary the scenario's last
# clause fixes: every command records one of the two sides, including a run with no test
# names to hand over.
_SHUFFLED_BY_CASES = [
    {
        "given": {
            "runner": {"name": "a", "randomizes": True, "accepts_order": True},
            "names": _NAMES,
            "seed": _SEED,
        },
        "expect": "runner",
    },
    {
        "given": {
            "runner": {"name": "b", "randomizes": True, "accepts_order": False},
            "names": _NAMES,
            "seed": _SEED,
        },
        "expect": "runner",
    },
    {
        "given": {
            "runner": {"name": "c", "randomizes": False, "accepts_order": True},
            "names": _NAMES,
            "seed": _SEED,
        },
        "expect": "harness",
    },
    {
        "given": {
            "runner": {"name": "d", "randomizes": True, "accepts_order": True},
            "names": [],
            "seed": _SEED,
        },
        "expect": "runner",
    },
    {
        "given": {
            "runner": {"name": "e", "randomizes": False, "accepts_order": True},
            "names": [],
            "seed": _SEED,
        },
        "expect": "harness",
    },
]

# The harness half hands the names over, and `arguments` is the only field of Command that
# can carry them. Each row names every test name that must appear in the arguments the
# command was built with. The order those names come back in is whatever `shuffled` produces
# from the seed, which the shuffled scenario fixes for that function and not for this one.
_NAMES_HANDED_CASES = [
    {
        "given": {
            "runner": {"name": "c", "randomizes": False, "accepts_order": True},
            "names": _NAMES,
            "seed": _SEED,
        },
        "expect": _NAMES,
    },
]


def probe_command_for():
    """A randomizing runner's command records "runner"; a runner that cannot randomize is
    handed the names and its command records "harness"."""
    bad = []
    for case in _SHUFFLED_BY_CASES:
        got = command_for(**case["given"])["shuffled_by"]
        if got != case["expect"]:
            bad.append(
                f"command_for({case['given']}) -> shuffled_by {got!r}, "
                f"expected {case['expect']!r}"
            )
    for case in _NAMES_HANDED_CASES:
        arguments = " ".join(command_for(**case["given"])["arguments"])
        missing = [name for name in case["expect"] if name not in arguments]
        if missing:
            bad.append(
                f"command_for({case['given']}) -> arguments {arguments!r}, "
                f"expected it to hand over {missing}"
            )
    return bad


def test_command_for_records_which_side_chose_the_order():
    assert probe_command_for() == []
