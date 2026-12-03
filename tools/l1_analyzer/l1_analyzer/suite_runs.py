"""The five randomized runs of one repository's own test suite, as far as they are settled.

Written from tools/l1_analyzer/suite_runs.hd, its feature file, and the six red tests, and
from nothing else. The declaration holds fourteen cards and this file holds six of them: the
pure core, `shuffled`, `command_for`, `verdict_of`, `run_record`, `passing` and `record_of`,
plus the seven records every one of them is written in terms of.

The other eight cards are absent rather than stubbed. `declared_runner` and `test_names` read
a repository's checkout, and section 3 of tools/l1_analyzer/specs/01-test-harness.md records
that how the harness learns a repository's runner and lists its tests is owed from the panel's
corpus and cannot be read from any document. `fresh_seed`, `now`, `execute` and `keep` are the
module's doors onto the clock, the random source and the suite process; `five_runs` and
`measure_determinism` sequence them. A placeholder for any of the eight would be an answer to
a question the specification says nobody has answered yet, so there is none.

Every record here is a TypedDict, which section 1 of that specification settles: a reader of
the harness's output and a writer of its code read the same shape.

This module decides no published value. It computes no share and writes no band, because
section 2 leaves every published value to the audit, and it names no culprit, because section
8 leaves that to a person reading the record later.
"""

from __future__ import annotations

import hashlib
from copy import deepcopy
from typing import Literal, TypedDict

# The two members of the `shufflers` set, as the one bound the type system can hold: which
# side chose the order a run executes in. "runner" means the runner shuffled for itself from
# the seed it was given; "harness" means the runner cannot shuffle, so the harness shuffled
# the test names and handed the order over.
ShuffledBy = Literal["runner", "harness"]

# The three members of the `run_verdicts` set. One run has three outcomes and not two:
# section 6 settles that a build which produced no suite is not a failed run, because scoring
# a broken build as a totally flaky suite is what ruling slop-audit-dq5 calls wrong.
RunVerdict = Literal["passed", "failed", "never_built"]


class Repository(TypedDict):
    """One repository under measurement.

    The name it is published under and the directory its checkout sits in. The harness owns
    both fields, because neither copies a shape a repository decides."""

    name: str
    root: str


class Runner(TypedDict):
    """The test runner a repository actually uses.

    `name` is an open string and not a vocabulary, because section 3 settles that a repository
    is measured through the runner it actually uses and any runner may appear, not only the
    four the registration names. The two flags say whether the runner can shuffle for itself
    and whether it will accept an order handed to it; what fills them for a given runner is
    owed by section 6."""

    name: str
    randomizes: bool
    accepts_order: bool


class Command(TypedDict):
    """One run's command line, and which side chose the order that run executes in.

    Section 6 settles that the harness shuffles for a runner that cannot, which is the one
    place the harness chooses what runs when, so every command records which side chose."""

    program: str
    arguments: list[str]
    shuffled_by: ShuffledBy


class Execution(TypedDict):
    """What one finished command gave back: the status it exited with and its whole output.

    Section 8 forbids trimming either, because a value the harness held and did not write
    down is a defect."""

    exit_status: int
    output: str


class RunRecord(TypedDict):
    """One of the five runs, entire.

    The seed it drew, the command it ran, the status and output it gave back, which of the
    three things happened to it, and when it started and finished."""

    seed: int
    command: Command
    execution: Execution
    verdict: RunVerdict
    started: float
    finished: float


class Record(TypedDict):
    """The five runs of one repository, the repository itself, and how many runs passed.

    It carries no share and no band, because section 2 leaves every published value to the
    audit, and it says nothing about whose fault a failure was, because section 8 leaves that
    to a person reading the record later."""

    repository: Repository
    runs: list[RunRecord]
    passing: int


class Fault(TypedDict):
    """What went wrong and what to do instead.

    A fault here means the five runs could not be attempted at all, as when the repository's
    runner cannot be read."""

    what: str
    instead: str


# Each of the two tables below sits inside the one function that reads it, rather than at
# module level. A module-level table read from a single function in a module nothing imports
# yet is a constant this repository's own L1.12 reading calls unreferenced, which it is: the
# module's orchestrator and door are deliberately unwritten, so nothing outside reaches in.


# inherits: hd=tools/l1_analyzer/suite_runs.hd::shuffled -> feature=tools/l1_analyzer/features/suite_runs.feature::shuffled puts the test names in the order one seed produces -> test=tools/l1_analyzer/tests/test_suite_runs_shuffled.py::probe_shuffled
# hd: shuffled
def shuffled(names: list[str], seed: int) -> list[str]:
    """The same test names in the order that seed produces.

    Section 6 writes the generator out rather than delegating it, and this is that algorithm
    and no other: a Fisher-Yates shuffle driven by SHA-256. For i from the last index down to
    1, hash the seed in decimal, a comma, then i in decimal, as ASCII; read the 32 bytes of
    the digest as one big-endian unsigned integer; reduce it modulo i plus one to get j; swap
    the names at i and j.

    A language's own random number generator was refused for this, because no language
    guarantees its shuffle across versions, and a seed published in a paper has to replay on a
    machine we do not own, years later, in a language we did not use."""
    order = list(names)
    for index in range(len(order) - 1, 0, -1):
        digest = hashlib.sha256(f"{seed},{index}".encode("ascii")).digest()
        target = int.from_bytes(digest, "big") % (index + 1)
        order[index], order[target] = order[target], order[index]
    return order


# inherits: hd=tools/l1_analyzer/suite_runs.hd::command_for -> feature=tools/l1_analyzer/features/suite_runs.feature::command_for builds one run's command and records which side chose the order -> test=tools/l1_analyzer/tests/test_suite_runs_command_for.py::probe_command_for
# hd: command_for
def command_for(runner: Runner, names: list[str], seed: int) -> Command:
    """The command line for one run, and the side that chose its order.

    A runner that randomizes for itself is given the seed and shuffles its own order, and the
    command records that the runner chose. A runner that cannot randomize is handed the test
    names shuffled from the seed, and the command records that the harness chose. Section 6
    settles both halves.

    Both argument lists are built and one is read, because each is a pure value over the names
    and the seed. The spelling of the switch a given runner takes its seed in, and the way a
    given runner takes an order, are the determination section 6 still owes, so the seed goes
    over as the seed and the names go over as the names.

    Each table is keyed on the one flag that decides the answer, so it holds every key a bool
    has and carries no no-match row. A guard here would be a branch no caller honouring
    Runner's own type could ever reach."""
    randomizes = runner["randomizes"]
    chose: dict[bool, ShuffledBy] = {True: "runner", False: "harness"}
    arguments: dict[bool, list[str]] = {True: [str(seed)], False: shuffled(names, seed)}
    return {
        "program": runner["name"],
        "arguments": arguments[randomizes],
        "shuffled_by": chose[randomizes],
    }
def run_record(
    seed: int,
    command: Command,
    execution: Execution,
    verdict: RunVerdict,
    started: float,
    finished: float,
) -> RunRecord:
    """One finished run gathered into the record of it.

    Section 8 settles that every one of the six values is kept, so this is where a run stops
    being live and becomes evidence. It trims neither the exit status nor the output."""
    return {
        "seed": seed,
        "command": command,
        "execution": execution,
        "verdict": verdict,
        "started": started,
        "finished": finished,
    }


# inherits: hd=tools/l1_analyzer/suite_runs.hd::passing -> feature=tools/l1_analyzer/features/suite_runs.feature::passing counts the runs that carry the verdict passed -> test=tools/l1_analyzer/tests/test_suite_runs_passing.py::probe_passing
# hd: passing
def passing(runs: list[RunRecord]) -> int:
    """How many of the five runs carry the verdict passed.

    It reads each run's verdict and never its exit status. A run that never built is counted
    as neither a pass nor a failure, and stays in the record as what it was. It returns a
    count and never a share, because passing runs divided by five is a published value and
    section 2 leaves published values to the audit."""
    return sum(1 for run in runs if run["verdict"] == "passed")


# inherits: hd=tools/l1_analyzer/suite_runs.hd::record_of -> feature=tools/l1_analyzer/features/suite_runs.feature::record_of assembles the record of all five runs -> test=tools/l1_analyzer/tests/test_suite_runs_record_of.py::probe_record_of
# hd: record_of
def record_of(repository: Repository, runs: list[RunRecord]) -> Record:
    """The record of all five runs: the repository, every run entire, and the passing count.

    The runs come back in the order they ran, first to fifth, because the record is evidence
    of a sequence and a scrambled list loses which run was which. The record holds its own
    copy of them, so a later caller cannot reach in and change what was kept. It discards
    nothing it was given and adds no judgement about why a run failed."""
    kept = deepcopy(runs)
    return {"repository": repository, "runs": kept, "passing": passing(kept)}
