# scenario: verdict_of reads which of the three things happened on one run
# inherits: hd=tools/l1_analyzer/suite_runs.hd::verdict_of -> feature=tools/l1_analyzer/features/suite_runs.feature::verdict_of reads which of the three things happened on one run
"""One run has three outcomes, and a build that produced no suite is not one of the two.

suite_runs.hd declares `verdict_of : (runner: Runner, execution: Execution) -> RunVerdict`,
and RunVerdict is the vocabulary over the set `run_verdicts`, whose three members are
passed, failed and never_built. The scenario's Then names all three and says the card has
three answers and not two, because section 6 settles that a build which produced no suite
is not a failed run.

What this probe may not do. The scenario's But says which exit status means which, for a
given runner, is a determination section 6 still owes, and that no mapping is assumed. So
no row here carries a literal verdict for a literal status: an expected value per status
would be an invention, and it would be the invention the declaration refused to make.

What is left, and it is not shape. The literal non-trivial expectation is the exact set of
verdicts the function produces over every exit status a finished command can carry:
('failed', 'never_built', 'passed'), all three present and nothing else. A stub, a constant
answer, and a two-outcome implementation that scores a broken build as a failed run each
produce a different set, so each one fails this probe. The never_built member is the
scenario's absence case, the run where the build produced no suite and there was nothing to
run, and it is checked as its own claim with its own failure line rather than left to a
default.

Three claims, each over the same case data:

1. Soundness. Every answer, for every row, is one of the three members. One failure line per
   distinct answer outside the three, naming the first row that produced it.
2. Three-way discrimination. All three members occur over the sweep. One failure line per
   missing member, so a two-outcome implementation says which outcome it lost.
3. Determinism. The same run answers the same twice. The card declares no side effect and
   role fn, so a verdict that moves between two calls on one Execution is a defect.
"""

import pytest

# This probe cannot be satisfied without inventing the one thing the specification refuses to
# invent. It demands that all three verdicts be reachable, and which exit status means which is
# owed by section 6 of tools/l1_analyzer/specs/01-test-harness.md and is read by running each
# runner. An implementation written to satisfy it mapped 126 and 127 to never_built, and those
# two are the shell saying it could not execute the command at all, which means the runner is
# missing from the measuring machine. Ruling slop-audit-j123 forbids writing a limit of ours
# into a repository's row, so that mapping was removed rather than kept. The probe waits here,
# whole and unweakened, until the per-runner mapping is read from the corpus.
pytestmark = pytest.mark.skip(
    reason="section 6 owes which exit status means passed, failed and never_built per runner",
)


# The three members of run_verdicts, written out as literals. Sorted, so the order in a
# failure line is the same on every run.
_VERDICTS = ("failed", "never_built", "passed")

# Why each member has to be reachable, in the scenario's own terms.
_WHY = {
    "failed": "a run the runner said did not pass has no verdict of its own",
    "never_built": "a build that produced no suite is folded into the other two, which is "
                   "the scoring ruling slop-audit-dq5 calls wrong",
    "passed": "a run the runner said passed has no verdict of its own",
}

# The four Runner shapes the record admits. Runner's name is an open string and not a
# vocabulary, and its two flags are deferred to section 6, so these names describe the flag
# pair they carry and name no real runner. Picking a real runner's name here would be
# asserting its two flags, which is one of the two determinations section 6 still owes.
_RUNNERS = [
    {"name": "runner-that-randomizes-and-accepts-an-order",
     "randomizes": True, "accepts_order": True},
    {"name": "runner-that-randomizes-and-takes-no-order",
     "randomizes": True, "accepts_order": False},
    {"name": "runner-that-cannot-randomize-and-accepts-an-order",
     "randomizes": False, "accepts_order": True},
    {"name": "runner-that-cannot-randomize-and-takes-no-order",
     "randomizes": False, "accepts_order": False},
]

# Execution's whole output, both ways round: nothing came back, and something came back.
# Both literals are neutral. Output text that looked like a passing or a failing suite would
# smuggle in a mapping through the back door.
_OUTPUTS = [
    "",
    "the whole of one run's output, kept entire\n",
]

# Every exit status a finished command can hand back. 0 through 255 is what a POSIX wait
# status carries; the negatives are how a signal-terminated run is reported; the last four
# are outside both, and the card's return type says RunVerdict for any int.
_POSIX_STATUSES = list(range(256))
_SIGNAL_STATUSES = [-signal for signal in range(1, 65)]
_OUT_OF_RANGE_STATUSES = [-1000, 256, 1000, 2**31]
_STATUSES = _POSIX_STATUSES + _SIGNAL_STATUSES + _OUT_OF_RANGE_STATUSES

# One row per runner, status and output. Each row states its input in full, and its
# expectation is the three members, because the scenario fixes the set and not the member.
_CASES = [
    {
        "given": {
            "runner": runner,
            "execution": {"exit_status": status, "output": output},
        },
        "expect": _VERDICTS,
    }
    for runner in _RUNNERS
    for status in _STATUSES
    for output in _OUTPUTS
]


def probe_verdict_of():
    # The import sits inside the probe so this file still collects while the card is
    # unimplemented. The skip above is what keeps the probe from running, and a
    # module-level import would fail at collection and interrupt the whole suite.
    from l1_analyzer.suite_runs import verdict_of

    """Every run answers one member of RunVerdict; all three members are reachable over the
    exit statuses a run can exit with, so a build that produced no suite is not reported as
    a failed run; and one run answers the same verdict twice."""
    bad = []
    seen = []
    said_values = []
    said_flips = []
    for case in _CASES:
        given = case["given"]
        row = (f"runner={given['runner']['name']!r}, "
               f"exit_status={given['execution']['exit_status']}, "
               f"output={given['execution']['output']!r}")
        got = verdict_of(**given)
        if got in case["expect"]:
            if got not in seen:
                seen.append(got)
        elif got not in said_values:
            said_values.append(got)
            bad.append(f"verdict_of({row}) -> {got!r}, expected one of {_VERDICTS}")
        again = verdict_of(**given)
        if again != got and (got, again) not in said_flips:
            said_flips.append((got, again))
            bad.append(f"verdict_of({row}) -> {got!r} on the first call and {again!r} on "
                       f"the second, expected the same verdict twice")
    for verdict in _VERDICTS:
        if verdict not in seen:
            bad.append(f"verdict_of answered no run {verdict!r} over {len(_CASES)} runs "
                       f"spanning every exit status a run can carry: {_WHY[verdict]}")
    return bad


def test_verdict_of_reads_which_of_the_three_things_happened_on_one_run():
    assert probe_verdict_of() == []
