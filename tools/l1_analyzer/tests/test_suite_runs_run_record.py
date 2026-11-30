# scenario: run_record gathers one finished run into the record of it
# inherits: hd=tools/l1_analyzer/suite_runs.hd::run_record -> feature=tools/l1_analyzer/features/suite_runs.feature::run_record gathers one finished run into the record of it
"""The six values handed to run_record are the six values the RunRecord carries.

Section 8 of tools/l1_analyzer/specs/01-test-harness.md is the sentence the scenario rests
on: a value the harness held and did not write down is a defect. So each row below hands in
one finished run and pins the whole RunRecord it must produce, written out as a literal. The
comparison is whole-record equality, which fails on a trimmed value and fails again on a
field nobody asked for.

The third row is the boundary this module is most likely to lose: a run that never built,
with an empty output, an empty argument list, a seed of 0 and the same clock reading either
side. Every one of those is written out rather than left to a default, because an empty
string that comes back empty by accident proves nothing.
"""

from l1_analyzer.suite_runs import run_record

_CASES = [
    {
        # An ordinary passed run, the order chosen by a runner that randomizes for itself.
        "given": {
            "seed": 4815162342,
            "command": {
                "program": "pytest",
                "arguments": ["-q", "--randomly-seed=4815162342"],
                "shuffled_by": "runner",
            },
            "execution": {
                "exit_status": 0,
                "output": "collected 318 items\n318 passed in 41.02s\n",
            },
            "verdict": "passed",
            "started": 1764374400.5,
            "finished": 1764374441.52,
        },
        "expect": {
            "seed": 4815162342,
            "command": {
                "program": "pytest",
                "arguments": ["-q", "--randomly-seed=4815162342"],
                "shuffled_by": "runner",
            },
            "execution": {
                "exit_status": 0,
                "output": "collected 318 items\n318 passed in 41.02s\n",
            },
            "verdict": "passed",
            "started": 1764374400.5,
            "finished": 1764374441.52,
        },
    },
    {
        # A failed run the harness shuffled, six hours long, killed by a signal. The
        # negative exit status and the multi-line output are both kept as they arrived.
        "given": {
            "seed": 7,
            "command": {
                "program": "go",
                "arguments": ["test", "./pkg/alpha", "./pkg/beta", "./pkg/gamma"],
                "shuffled_by": "harness",
            },
            "execution": {
                "exit_status": -9,
                "output": (
                    "--- FAIL: TestConcurrentWrite (0.00s)\n"
                    "    race detected during execution of test\n"
                    "FAIL\n"
                ),
            },
            "verdict": "failed",
            "started": 1764374500.0,
            "finished": 1764396100.0,
        },
        "expect": {
            "seed": 7,
            "command": {
                "program": "go",
                "arguments": ["test", "./pkg/alpha", "./pkg/beta", "./pkg/gamma"],
                "shuffled_by": "harness",
            },
            "execution": {
                "exit_status": -9,
                "output": (
                    "--- FAIL: TestConcurrentWrite (0.00s)\n"
                    "    race detected during execution of test\n"
                    "FAIL\n"
                ),
            },
            "verdict": "failed",
            "started": 1764374500.0,
            "finished": 1764396100.0,
        },
    },
    {
        # The absence row: nothing was built, so there is no output and there were no
        # arguments. The seed is 0, and the run started and finished at the same reading.
        "given": {
            "seed": 0,
            "command": {"program": "mvn", "arguments": [], "shuffled_by": "harness"},
            "execution": {"exit_status": 1, "output": ""},
            "verdict": "never_built",
            "started": 1764374600.25,
            "finished": 1764374600.25,
        },
        "expect": {
            "seed": 0,
            "command": {"program": "mvn", "arguments": [], "shuffled_by": "harness"},
            "execution": {"exit_status": 1, "output": ""},
            "verdict": "never_built",
            "started": 1764374600.25,
            "finished": 1764374600.25,
        },
    },
]


def probe_run_record():
    """The RunRecord holds every one of the six values handed in, trims neither the exit
    status nor the output, and adds nothing."""
    bad = []
    for case in _CASES:
        got = run_record(**case["given"])
        if got != case["expect"]:
            bad.append(
                f"run_record({case['given']}) -> {got}, expected {case['expect']}"
            )
    return bad


def test_run_record_keeps_every_value_it_was_handed():
    assert probe_run_record() == []
