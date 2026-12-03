# scenario: passing counts the runs that carry the verdict passed
# inherits: hd=tools/l1_analyzer/suite_runs.hd::passing -> feature=tools/l1_analyzer/features/suite_runs.feature::passing counts the runs that carry the verdict passed
"""How many of one repository's five runs carry the verdict passed, and nothing else.

Three claims of the scenario are each pinned by their own row of data. The count is a count
and never a share, so five passing runs out of five is 5 and not 1.0. A run whose verdict is
never_built is counted as neither a pass nor a failure, so five never-built runs are 0 and
not 5. The count is of verdicts and not of exit statuses, so a run carrying passed after
exiting 7 is a pass and a run carrying failed after exiting 0 is not.

Every RunRecord below is written out in full, with the field names and the vocabulary members
tools/l1_analyzer/suite_runs.hd declares: seed, command (program, arguments, shuffled_by),
execution (exit_status, output), verdict, started and finished. The seeds, programs,
arguments, outputs and clock readings are representative literals the declaration leaves
open; no row's expected count depends on which of them was chosen.
"""

from __future__ import annotations

from l1_analyzer.suite_runs import RunRecord, passing

# Five runs, every one of them passed. A share would read 1.0 here; the count reads 5.
_FIVE_PASSED: list[RunRecord] = [
    {"seed": 101,
     "command": {"program": "pytest", "arguments": ["-p", "randomly", "--randomly-seed=101"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 0, "output": "412 passed in 31.08s"},
     "verdict": "passed", "started": 1000.0, "finished": 1031.1},
    {"seed": 102,
     "command": {"program": "pytest", "arguments": ["-p", "randomly", "--randomly-seed=102"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 0, "output": "412 passed in 30.44s"},
     "verdict": "passed", "started": 1100.0, "finished": 1130.5},
    {"seed": 103,
     "command": {"program": "pytest", "arguments": ["-p", "randomly", "--randomly-seed=103"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 0, "output": "412 passed in 32.77s"},
     "verdict": "passed", "started": 1200.0, "finished": 1232.8},
    {"seed": 104,
     "command": {"program": "pytest", "arguments": ["-p", "randomly", "--randomly-seed=104"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 0, "output": "412 passed in 30.02s"},
     "verdict": "passed", "started": 1300.0, "finished": 1330.1},
    {"seed": 105,
     "command": {"program": "pytest", "arguments": ["-p", "randomly", "--randomly-seed=105"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 0, "output": "412 passed in 31.90s"},
     "verdict": "passed", "started": 1400.0, "finished": 1432.0},
]

# Five runs: two passed, one failed, two never built. The two never-built runs are neither
# passes nor failures, so the count is the two passes.
_TWO_PASSED_ONE_FAILED_TWO_NEVER_BUILT: list[RunRecord] = [
    {"seed": 201,
     "command": {"program": "go", "arguments": ["test", "./...", "-shuffle=201"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 0, "output": "ok  	example/pkg	12.004s"},
     "verdict": "passed", "started": 2000.0, "finished": 2012.1},
    {"seed": 202,
     "command": {"program": "go", "arguments": ["test", "./...", "-shuffle=202"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 1, "output": "--- FAIL: TestLedger (0.02s)"},
     "verdict": "failed", "started": 2100.0, "finished": 2112.6},
    {"seed": 203,
     "command": {"program": "go", "arguments": ["test", "./...", "-shuffle=203"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 2, "output": "build failed: undefined: ledger.Post"},
     "verdict": "never_built", "started": 2200.0, "finished": 2203.4},
    {"seed": 204,
     "command": {"program": "go", "arguments": ["test", "./...", "-shuffle=204"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 2, "output": "build failed: undefined: ledger.Post"},
     "verdict": "never_built", "started": 2300.0, "finished": 2303.1},
    {"seed": 205,
     "command": {"program": "go", "arguments": ["test", "./...", "-shuffle=205"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 0, "output": "ok  	example/pkg	11.880s"},
     "verdict": "passed", "started": 2400.0, "finished": 2411.9},
]

# Five runs, none of which ever built. A never-built run is not a pass, so this is 0, and it
# is not a failure either, so the five runs stay in the list as what they were.
_FIVE_NEVER_BUILT: list[RunRecord] = [
    {"seed": 301,
     "command": {"program": "mvn", "arguments": ["test", "-Dsurefire.runOrder=random"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 1, "output": "BUILD FAILURE: no tests to run"},
     "verdict": "never_built", "started": 3000.0, "finished": 3041.2},
    {"seed": 302,
     "command": {"program": "mvn", "arguments": ["test", "-Dsurefire.runOrder=random"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 1, "output": "BUILD FAILURE: no tests to run"},
     "verdict": "never_built", "started": 3100.0, "finished": 3140.8},
    {"seed": 303,
     "command": {"program": "mvn", "arguments": ["test", "-Dsurefire.runOrder=random"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 1, "output": "BUILD FAILURE: no tests to run"},
     "verdict": "never_built", "started": 3200.0, "finished": 3242.0},
    {"seed": 304,
     "command": {"program": "mvn", "arguments": ["test", "-Dsurefire.runOrder=random"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 1, "output": "BUILD FAILURE: no tests to run"},
     "verdict": "never_built", "started": 3300.0, "finished": 3339.7},
    {"seed": 305,
     "command": {"program": "mvn", "arguments": ["test", "-Dsurefire.runOrder=random"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 1, "output": "BUILD FAILURE: no tests to run"},
     "verdict": "never_built", "started": 3400.0, "finished": 3443.3},
]

# Five runs whose exit statuses contradict their verdicts, because which status means which
# is a determination section 6 still owes and no mapping is assumed. Two runs carry passed,
# so the count is 2, whatever the three runs that exited 0 exited with.
_VERDICTS_AGAINST_EXIT_STATUSES: list[RunRecord] = [
    {"seed": 401,
     "command": {"program": "rspec", "arguments": ["--order", "random:401"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 7, "output": "48 examples, 0 failures"},
     "verdict": "passed", "started": 4000.0, "finished": 4008.2},
    {"seed": 402,
     "command": {"program": "rspec", "arguments": ["--order", "random:402"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 0, "output": "48 examples, 3 failures"},
     "verdict": "failed", "started": 4100.0, "finished": 4109.0},
    {"seed": 403,
     "command": {"program": "rspec", "arguments": ["--order", "random:403"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 0, "output": "An error occurred while loading ./spec"},
     "verdict": "never_built", "started": 4200.0, "finished": 4201.5},
    {"seed": 404,
     "command": {"program": "rspec", "arguments": ["--order", "random:404"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 3, "output": "48 examples, 0 failures"},
     "verdict": "passed", "started": 4300.0, "finished": 4308.8},
    {"seed": 405,
     "command": {"program": "rspec", "arguments": ["--order", "random:405"],
                 "shuffled_by": "runner"},
     "execution": {"exit_status": 0, "output": "48 examples, 1 failure"},
     "verdict": "failed", "started": 4400.0, "finished": 4409.6},
]

# A run the harness shuffled itself, to show the count reads neither side of the order.
_ONE_PASSED_SHUFFLED_BY_THE_HARNESS: list[RunRecord] = [
    {"seed": 501,
     "command": {"program": "mocha",
                 "arguments": ["test/ledger.spec.js", "test/post.spec.js"],
                 "shuffled_by": "harness"},
     "execution": {"exit_status": 0, "output": "19 passing (204ms)"},
     "verdict": "passed", "started": 5000.0, "finished": 5000.3},
]

_CASES = [
    {"name": "five runs, all passed",
     "given": {"runs": _FIVE_PASSED},
     "expect": 5},
    {"name": "five runs: two passed, one failed, two never built",
     "given": {"runs": _TWO_PASSED_ONE_FAILED_TWO_NEVER_BUILT},
     "expect": 2},
    {"name": "five runs, all never built",
     "given": {"runs": _FIVE_NEVER_BUILT},
     "expect": 0},
    {"name": "five runs whose exit statuses contradict their verdicts",
     "given": {"runs": _VERDICTS_AGAINST_EXIT_STATUSES},
     "expect": 2},
    {"name": "one passed run whose order the harness chose",
     "given": {"runs": _ONE_PASSED_SHUFFLED_BY_THE_HARNESS},
     "expect": 1},
    {"name": "no runs at all",
     "given": {"runs": []},
     "expect": 0},
]


def probe_passing() -> list[str]:
    """passing returns how many RunRecords carry the verdict passed: a count and never a
    share, with a never-built run counted as neither a pass nor a failure, and with each
    run's own exit status changing nothing."""
    bad = []
    for case in _CASES:
        got = passing(**case["given"])
        if got != case["expect"]:
            bad.append(
                f"passing({case['name']}) -> {got!r}, expected {case['expect']!r}")
        elif type(got) is not int:
            bad.append(
                f"passing({case['name']}) -> {got!r}, expected the int count "
                f"{case['expect']!r} and not a share")
    return bad


def test_passing_counts_the_runs_that_carry_the_verdict_passed():
    assert probe_passing() == []
