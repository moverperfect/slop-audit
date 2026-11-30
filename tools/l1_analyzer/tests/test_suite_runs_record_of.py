# scenario: record_of assembles the record of all five runs
# inherits: hd=tools/l1_analyzer/suite_runs.hd::record_of -> feature=tools/l1_analyzer/features/suite_runs.feature::record_of assembles the record of all five runs
"""Every run handed to `record_of` comes back entire and in order, beside a count and nothing else.

Two properties are the whole of this test. The Record carries every RunRecord it was given,
in the order it was given them, with nothing dropped and nothing added. And it carries the
count of runs whose verdict is `passed` and no second number about the rest: a Record built
from five failed runs says five runs and zero passing, and says nothing about why any of the
five failed.

The expected value of every case is the Record written out in full, so an extra field is a
failure here and not a detail the comparison skips. A share, a band, a flake rate or a culprit
added to the Record changes the dict and fails every case below.

The runs are dict literals of the shapes `suite_runs.hd` declares: RunRecord over Command and
Execution, with the verdict drawn from the three members of RunVerdict (`passed`, `failed`,
`never_built`) and the order's chooser from the two members of ShuffledBy (`runner`,
`harness`). They are written out rather than built by `run_record`, so a fault in that card
cannot move the answer this probe reads.
"""

from l1_analyzer.suite_runs import record_of

_REPOSITORY = {"name": "react-hook-form", "root": "/corpus/react-hook-form"}

# A runner that shuffles for itself: the seed goes on the command line and the runner chose.
_RUNNER_CHOSE = {
    "program": "npx",
    "arguments": ["vitest", "run", "--sequence.shuffle", "--sequence.seed"],
    "shuffled_by": "runner",
}
# A runner that cannot shuffle: the harness hands over an order it chose.
_HARNESS_CHOSE = {
    "program": "npx",
    "arguments": ["vitest", "run", "useForm.test.ts", "useWatch.test.ts"],
    "shuffled_by": "harness",
}

# Five runs of one repository, each with its own seed, its own clock readings and its own
# whole output. Two passed, one failed, two never built.
_MIXED_RUNS = [
    {"seed": 711_043_001,
     "command": _RUNNER_CHOSE,
     "execution": {"exit_status": 0, "output": "Test Files 92 passed (92)\n"},
     "verdict": "passed",
     "started": 1764115200.0,
     "finished": 1764115412.5},
    {"seed": 711_043_002,
     "command": _RUNNER_CHOSE,
     "execution": {"exit_status": 0, "output": "Test Files 92 passed (92)\n"},
     "verdict": "passed",
     "started": 1764115420.0,
     "finished": 1764115630.25},
    {"seed": 711_043_003,
     "command": _HARNESS_CHOSE,
     "execution": {"exit_status": 1, "output": "FAIL useWatch.test.ts > unregisters\n"},
     "verdict": "failed",
     "started": 1764115640.0,
     "finished": 1764115851.75},
    {"seed": 711_043_004,
     "command": _HARNESS_CHOSE,
     "execution": {"exit_status": 127, "output": "sh: vitest: command not found\n"},
     "verdict": "never_built",
     "started": 1764115860.0,
     "finished": 1764115860.5},
    {"seed": 711_043_005,
     "command": _HARNESS_CHOSE,
     "execution": {"exit_status": 127, "output": "sh: vitest: command not found\n"},
     "verdict": "never_built",
     "started": 1764115870.0,
     "finished": 1764115870.5},
]

# Five runs that all failed. The scenario's own sentence: this Record says five runs and zero
# passing, and nothing about why any of the five did not pass.
_ALL_FAILED_RUNS = [
    {"seed": 711_044_001,
     "command": _RUNNER_CHOSE,
     "execution": {"exit_status": 1, "output": "FAIL useForm.test.ts > resets\n"},
     "verdict": "failed",
     "started": 1764201600.0,
     "finished": 1764201790.5},
    {"seed": 711_044_002,
     "command": _RUNNER_CHOSE,
     "execution": {"exit_status": 1, "output": "FAIL useWatch.test.ts > unregisters\n"},
     "verdict": "failed",
     "started": 1764201800.0,
     "finished": 1764201995.0},
    {"seed": 711_044_003,
     "command": _RUNNER_CHOSE,
     "execution": {"exit_status": 2, "output": "FAIL useFieldArray.test.ts > swaps\n"},
     "verdict": "failed",
     "started": 1764202000.0,
     "finished": 1764202201.25},
    {"seed": 711_044_004,
     "command": _HARNESS_CHOSE,
     "execution": {"exit_status": 1, "output": "FAIL useForm.test.ts > resets\n"},
     "verdict": "failed",
     "started": 1764202210.0,
     "finished": 1764202404.75},
    {"seed": 711_044_005,
     "command": _HARNESS_CHOSE,
     "execution": {"exit_status": 1, "output": "FAIL useController.test.ts > binds\n"},
     "verdict": "failed",
     "started": 1764202410.0,
     "finished": 1764202611.5},
]

_CASES = [
    # Five runs, two of them passed: every run comes back in the order it was handed in, and
    # the count is two. A never-built run stays in the record and is not a pass.
    {"name": "five runs, two passed, one failed, two never built",
     "given": {"repository": _REPOSITORY, "runs": _MIXED_RUNS},
     "expect": {"repository": _REPOSITORY, "runs": _MIXED_RUNS, "passing": 2}},
    # Five failed runs: five runs, zero passing, and no further field about them.
    {"name": "five runs, all five failed",
     "given": {"repository": _REPOSITORY, "runs": _ALL_FAILED_RUNS},
     "expect": {"repository": _REPOSITORY, "runs": _ALL_FAILED_RUNS, "passing": 0}},
    # Handed no runs at all, it carries no runs at all and counts zero.
    {"name": "no runs at all",
     "given": {"repository": _REPOSITORY, "runs": []},
     "expect": {"repository": _REPOSITORY, "runs": [], "passing": 0}},
]


def probe_record_of():
    """The Record holds the repository, every run handed in entire and in order, and the count
    of passing runs, with no share, no band and no judgement about why a run failed."""
    bad = []
    for case in _CASES:
        got = record_of(**case["given"])
        if got != case["expect"]:
            bad.append(
                f"record_of({case['name']}) -> {got}, expected {case['expect']}"
            )
    return bad


def test_record_of_assembles_the_record_of_all_five_runs():
    bad = probe_record_of()
    assert not bad, "\n".join(bad)
