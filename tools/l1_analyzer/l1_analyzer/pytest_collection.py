"""What this harness asks pytest to collect, what pytest refused, and the repair it retries
with.

Two indicators drive the same suite, so both ask the same questions: which folders hold tests,
which workspace members carry suites of their own, what arguments pytest is given, and what to
do when a run comes back having collected nothing. A second copy of any of that would be two
places for one measurement to start disagreeing, which is the shape this package reports in
other people's code.

Read `_REPAIRS` first. Each row names a refusal pytest can print, the argument that answers it,
and the sentence that goes on the row, so a retry is a lookup rather than a branch on somebody
else's error text. The harness had learned exactly one of these as a branch, in two functions
that had already drifted apart once.

Split out of `pytest_trace` on 2026-11-16, when that module crossed the god-file line.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from l1_analyzer.boundary import boundary, text_or_empty

_COLLECTED = re.compile(r"(\d+) error(?:s)? (?:in|during collection)")
_COLLECT_ERRORS = re.compile(r"Interrupted: (\d+) error")

# One line of pytest's short summary, and what it is about. `ERROR tests/test_a.py` is a
# module that would not import; `ERROR tests/test_a.py::Case::test_b` is one test whose
# fixtures failed. The count of modules has to read the first and not the second.
_ERROR_LINE = re.compile(r"^ERROR\s+(\S+)", re.MULTILINE)


def collection_losses(output: str) -> int:
    """How many test modules pytest could not import, read from its own summary.

    Counted from the lines that NAME a module, not from the total in the counts line. The
    counts line adds up every error pytest had, and a test whose fixtures fail is an error
    too: khoj-ai/khoj needs a database this machine has not got, so 176 tests errored in
    setup, every module imported cleanly, and the row said "176 test module(s) did not
    import". A disclosure that invents a cause is worse than no disclosure, because a reader
    acts on it - and the repair it pointed at, installing 176 packages, does not exist.

    The counts line is still the fallback, for a session pytest abandoned before it printed a
    summary at all. That is the shape `Interrupted: 8 errors during collection` names, and
    there the whole count IS collection.

    pytest aborts the WHOLE session when any one module fails to import, so a project with
    200 working modules and 2 broken ones produced no coverage at all. Twelve Python rows of
    the Paper A panel refused that way, microsoft/autogen on 8 modules and agno-agi/agno on
    264. `--continue-on-collection-errors` lets the rest run, and this number is what the row
    must then disclose: a share measured over the modules that imported is not a share over
    the suite, and the difference has to be visible rather than inferred.

    Zero when pytest collected everything, which is the ordinary case.
    """
    # Whether pytest listed its errors at all is the question, not whether any of them was a
    # module. khoj-ai/khoj listed 176, every one of them a test whose fixtures wanted a
    # database, and a first version of this read "no modules" as "nothing listed" and fell
    # through to the counts line, which said 176 again.
    listed = _ERROR_LINE.findall(output)
    if listed:
        return len({target for target in listed if "::" not in target})
    found = _COLLECT_ERRORS.search(output) or _COLLECTED.search(output)
    return int(found.group(1)) if found else 0


_MISSING = re.compile(r"No module named '([A-Za-z0-9_]+)")

# The WHOLE name pytest could not import, dots and all, where `_MISSING` above keeps only the
# top-level part on purpose so that `google.genai` and `google.auth` do not read as two gaps.
# `repaired_arguments` needs the dots: "No module named 'tests.unit'" is a test package that
# prepend cannot import and importlib can, while "No module named 'test_skill_loading'" is a
# bare sibling import that importlib is what BREAKS. The two call for opposite repairs and the
# stripped name cannot tell them apart, which is how the first draft of that repair could
# never have fired.
_MISSING_WHOLE_NAME = re.compile(r"No module named '([A-Za-z0-9_.]+)")

# How many missing module names a row carries. A suite that lost 78 modules names a handful
# of packages, because one absent dependency takes a dozen test files down with it, and the
# first few are the repair. Five, the same number of lines `disclosure.tail` keeps.
_NAMES = 5


def missing_imports(output: str) -> list[str]:
    """The packages pytest said it could not find, most-mentioned first, with their counts.

    A row that says "78 test module(s) did not import" and stops is a count without a cause,
    and the two causes a reader has to separate look identical from the outside: a project
    whose suite needs a GPU this machine has not got, and a project whose dependencies we
    failed to install. coqui-ai/TTS said `No module named 'torch'` 23 times on 2026-11-11 and
    nothing on its row said so, while the row read 0.0 per cent and banded Slop.

    The top-level name only, so `google.genai` and `google.auth` do not read as two unrelated
    gaps when one `pip install` answers both.

    Empty when pytest named no missing module, which is the case where the import failed for
    some other reason and `disclosure.tail` is already carrying the last lines it printed.
    """
    counted = Counter(_MISSING.findall(output))
    return [f"{name} ({count})" for name, count in counted.most_common(_NAMES)]


_UNRECOGNISED = re.compile(r"unrecognized arguments?:\s*([^\n]*)"
                           r"|(?:no such|unrecognized) option:?\s*(\S+)", re.IGNORECASE)


def refused_arguments(output: str, arguments: Iterable[str]) -> list[str]:
    """Which of the arguments we passed the run said it did not know.

    A project is allowed to read the command line itself, and one in the panel does. 3b1b/manim
    ships a conftest that hands `sys.argv` to its own argparse, so pytest's own flags come back
    as `__main__.py: error: unrecognized arguments: --continue-on-collection-errors
    --import-mode=importlib`, argparse raises SystemExit, and pytest reports an internal error.
    The suite is fine; the invocation is ours.

    The same message comes from a project that pins an old pytest. `--import-mode=importlib`
    arrived in pytest 6 and `--continue-on-collection-errors` in pytest 3, so a repository
    whose lock file predates them refuses them in exactly these words.

    Only the arguments WE passed are returned, matched against the list the caller holds, so a
    message naming a flag the project's own settings added is not read as ours to drop.

    Empty when the run named none, which is every ordinary failure. A caller that retries on an
    empty list would run the suite twice for nothing.
    """
    named = " ".join(part for found in _UNRECOGNISED.finditer(output)
                     for part in found.groups() if part)
    if not named:
        return []
    return [argument for argument in arguments
            if argument.startswith("-") and argument in named.split()]


# The options in `pytest_arguments` whose value is a separate word. Dropping `-p` and leaving
# `no:cacheprovider` behind hands pytest a positional argument, which it reads as a test path
# and refuses with a usage error: a second failure caused by the repair for the first.
_CARRIES_A_VALUE = ("-p",)


def without(arguments: list[str], dropped: Iterable[str]) -> list[str]:
    """`arguments` less the ones the run refused, and less the values they carry.

    Named so both indicators drop the same things the same way, and written as a walk rather
    than a filter because an option and its value are one argument in two words."""
    refused = set(dropped)
    kept: list[str] = []
    skip = False
    for argument in arguments:
        if skip:
            skip = False
            continue
        if argument in refused:
            skip = argument in _CARRIES_A_VALUE
            continue
        kept.append(argument)
    return kept


def ran_without(dropped: Iterable[str]) -> str:
    """What the provenance must say when the harness dropped flags the run refused.

    It goes in the provenance rather than beside the number, because provenance is already the
    field that says how the suite was run, and a reading taken under different flags from its
    neighbours is exactly what a reader comparing two rows has to be told."""
    named = ", ".join(dropped)
    return f"; run again without {named}, which this project refused" if named else ""


# What a run says when OUR invocation stopped the suite rather than the project, and the pytest
# argument that answers each complaint. A table, because the harness had learned exactly one of
# these and had learned it as a branch: `refused_arguments` reads "unrecognized arguments" and
# drops what the project would not take. Everything else our own invocation can do to somebody
# else's suite had nowhere to go, so the next symptom meant another branch written into two
# functions that had already drifted apart once.
#
# `redirected stdin is pseudofile` is pytest's own sentence for a suite that reads stdin while
# it imports. Under its default capture pytest hands the suite a stand-in with no file
# descriptor, so `sys.stdin.fileno()` raises and the module never loads. Measured on
# sqlmapproject/sqlmap, 2026-11-12: 107 of its 113 test modules refused to import and 94 tests
# ran, over 6.1 per cent of its branches. The same checkout with `-s` ran 2716 tests. The 94 was
# ours, and the row read it as the repository's.
#
# `-s` is added on the symptom rather than passed to every repository, because it turns off
# capture, and the whole of a chatty suite's output then has to be held in memory by the driver
# that reads it.
_REPAIRS = (
    ("redirected stdin is pseudofile", "-s",
     "the suite reads stdin while importing, which pytest's own capture refuses"),
    # PYTEST HAS TWO WORDINGS FOR THIS AND WE MATCHED ONE. A suite that calls `sys.stdin.read()`
    # while pytest imports it gets "reading from stdin while output is captured! Consider using
    # `-s`." where one that asks the file for its descriptor gets "redirected stdin is
    # pseudofile, has no fileno()". Both are the same refusal by pytest's capture and both are
    # answered by `-s`, and matching only the second meant the first ran the suite to no
    # purpose and reported a project whose tests never ran. Found on 2026-11-13 by a fixture
    # built to reach the repair bound, which read stdin and was never offered the repair.
    ("reading from stdin while output is captured", "-s",
     "the suite reads stdin while importing, which pytest's own capture refuses"),
)

# Where a project keeps its own test suite, when collecting the whole tree killed the session.
_TEST_FOLDERS = ("tests", "test")

# How many times this harness will repair its own invocation before it stops.
#
# Once was the bound, and it was not stated: a project needing two repairs got one, and the row
# then carried its own refusal as though the project had made it. 3b1b/manim refuses our flags
# AND reads stdin while importing, which is two, and `_REPAIRS` can only grow. Three, because
# each repair costs one more run of somebody else's suite and the table holds two entries beside
# the flags the project refused.
#
# A bound of ours is never the project's answer, so when the run still wants repairing and we
# stop, the row says we stopped. See `repairs_exhausted`.
_MOST_REPAIRS = 3


def repairs_exhausted(bound: int) -> str:
    """What the provenance says when the run still wanted repairing and we stopped trying."""
    return (f"; this harness repaired its own invocation {bound} times and stopped there, "
            "which is our bound and not this project's answer")


@boundary
def collectable_folders(repo: Path) -> list[str]:
    """Which of `_TEST_FOLDERS` this tree holds, in the table's order.

    Obtained here so `repaired_arguments` can stay a function of its input. It asked the
    filesystem itself, once per repair and up to four times a run, for a fact that cannot
    change while a repository is being measured."""
    return [folder for folder in _TEST_FOLDERS if (repo / folder).is_dir()]


def repaired_arguments(output: str, arguments: Iterable[str],
                       collectable: Iterable[str]) -> tuple[list[str], str]:
    """(arguments to add, what the provenance must say) for a run our own invocation stopped.

    Empty when the run named no symptom in the table, which is every ordinary run. A caller
    that retried on an empty list would run the suite twice for nothing, which is the rule
    `refused_arguments` already keeps.

    Nothing already held is added again, so a caller may hand over the arguments it is using
    and retry five seeds without its command line growing on each one.

    The last repair is a path rather than a flag. A file named `test_something.py` that is a
    script rather than a test calls `sys.exit` while pytest imports it, and SystemExit reaching
    pytest's main loop ends the whole session with an internal error: no test runs, in either
    indicator. OpenBMB/VoxCPM ships three of them in `scripts/` and seven real test modules in
    `tests/`, and both of its rows said only "pytest hit an internal error". So the retry
    collects the folder the project keeps its suite in, which is the suite its own CI runs, and
    the provenance says that is what was collected.
    """
    held = set(arguments)
    added: list[str] = []
    said: list[str] = []
    for symptom, argument, why in _REPAIRS:
        if symptom in output and argument not in held:
            added.append(argument)
            said.append(f"{argument} ({why})")
    # Our import mode, asked of the run rather than chosen in advance. A dotted name pytest
    # could not import is a test package: `tests.unit` with no `__init__.py` is a namespace
    # package, prepend refuses it, and importlib imports it. A bare name is the opposite case
    # and must not fire this, because importlib is what breaks a sibling import. See
    # `pytest_arguments` for the measurement on shareAI-lab/learn-claude-code that moved this
    # out of the fixed list.
    if "--import-mode=importlib" not in held and any(
            "." in name for name in _MISSING_WHOLE_NAME.findall(output)):
        added.append("--import-mode=importlib")
        said.append("--import-mode=importlib (a dotted test package pytest could not import "
                    "under its own default mode, which prepend refuses and importlib reads)")
    if "INTERNALERROR" in output:
        for folder in collectable:
            if folder not in held:
                added.append(folder)
                said.append(f"{folder}/ alone (collecting the whole tree raised SystemExit "
                            "from a file named like a test, which ends pytest's session)")
                break
    return added, (f"; run again with {', '.join(said)}" if said else "")


def uncollected_note(uncollected: int, output: str, consequence: str) -> str:
    """What a row owes its reader when part of the suite never loaded, or nothing.

    One sentence for both indicators. L1.19 reports a share and L1.20 reports five runs, so
    the consequence differs by a clause and the rest is the same fact about the same run;
    written twice, one of them would learn the module names and the other would not, which is
    how the two came to invoke pytest differently in the first place.

    Silent when the whole suite loaded, which is the ordinary case and the rule every note in
    `disclosure` keeps: a note on every result is one a reader learns to skip.
    """
    if not uncollected:
        return ""
    return f"; {uncollected} test module(s) did not import, {consequence}" + missing_note(output)


# One line of pytest's short summary about a single test rather than a module:
# `ERROR tests/test_a.py::Case::test_b` is one test whose fixtures would not set up.
# `collection_losses` deliberately does not count these, because a test that cannot set up is
# not a module that cannot import and the two send a reader to different repairs. Nothing then
# said how many there were.
_ERRORED_TEST = re.compile(r"^ERROR\s+(\S+::\S+)", re.MULTILINE)


def setup_losses(output: str) -> int:
    """How many individual tests pytest could not even start, read from its own summary.

    A test that errors in setup never ran, so no branch of the code it was written for is
    covered, and the share the row publishes is a share over the tests that did start.
    khoj-ai/khoj is the measured case: 176 of its tests want a database this host has not got,
    every module imported cleanly, and the row read 0.5 per cent of 2,992 branches with
    nothing beside it to say that 176 tests never started. A number like that reads as a
    finding about the repository's tests.

    Zero when every test that was collected ran, which is the ordinary case.
    """
    return len(set(_ERRORED_TEST.findall(output)))


def errored_note(errored: int) -> str:
    """What a row owes its reader when tests were collected and could not start, or nothing.

    In the provenance, for the reason `missing_note` gives: that field already says how the
    suite was run, and how many of its tests never got as far as running is part of how it ran.
    """
    if not errored:
        return ""
    return (f"; {errored} test(s) errored before running, so this is over the tests that "
            "started")


def missing_note(output: str) -> str:
    """The packages to install, for the provenance, or nothing.

    In the PROVENANCE and not beside the number, for the reason `ran_without` gives: that
    field already says how the suite was run, and which of its dependencies were absent is
    part of how it ran. Keeping it there also leaves `_coverage_verdict` taking the count it
    has always taken, so the three callers that pass a count still do."""
    named = missing_imports(output)
    return f"; packages pytest could not find: {', '.join(named)}" if named else ""


def _stop_their_coverage(pytest_cov_installed: bool) -> list[str]:
    """`--no-cov`, but only where pytest-cov is installed to understand it.

    It belongs on BOTH runs and sat on one. A repository with `--cov-fail-under` in its
    pytest settings exits 1 when every test passes and the share is short, so L1.20 counted a
    clean run as a failed one and read flakiness off a threshold the project set for itself.

    Reported by an adopter on 2026-08-28. A repository with `--cov` in its pytest settings
    starts a second coverage session inside the one we start; theirs wins, ours records
    nothing, and we published 0.0. Their real branch coverage was 84.4 per cent. Turning on
    coverage is the practice we ask for, so we were punishing it.

    Asked rather than assumed, because passing the flag to a pytest without the plugin is an
    unknown argument and the whole run dies on a usage error. That is what the first version
    of this fix did, and it turned a wrong number into no number at all.

    Told, not asked. Reaching for the probe here meant a test could only cover both answers
    by replacing a name inside this package, which is the shape this repository refuses:
    such a test asserts against its own stand-in and passes when the real thing is broken.
    The caller does the probe and hands in what it found."""
    return ["--no-cov"] if pytest_cov_installed else []


def pytest_arguments(pytest_cov_installed: bool) -> list[str]:
    """How this harness invokes pytest. One list, for both indicators.

    There were two lists, written out in two functions, and they disagreed. L1.19 learned
    `--continue-on-collection-errors`, `--import-mode=importlib` and `--no-cov`; L1.20 was
    never given any of them. So the two indicators ran the same suite two different ways, and
    the repair that made 34 coverage rows measurable left every one of those repositories
    reporting "the run was interrupted" for determinism.

    Measured on mingrammer/diagrams, 2026-11-11: coverage read 84.3 per cent while
    determinism refused at seed 2 with `Interrupted: 1 error during collection`. One suite,
    one machine, one minute apart.

    The flags, and what each one is for:

    `-q`, so the output a refusal quotes is the suite's own reason rather than a progress bar.

    `-p no:cacheprovider`, so the run writes no `.pytest_cache` into somebody else's clone.

    `--continue-on-collection-errors`, because pytest abandons the whole session over one
    unimportable module. The count of modules lost is disclosed on both rows.

    `--no-cov`, where the project ships pytest-cov. See `_stop_their_coverage`.

    `--import-mode` IS NOT HERE, and that is the correction of 2026-11-13. It was fixed at
    `importlib`, because prepend refused eleven rows with "No module named 'tests.unit'",
    which is a fact about our invocation. Fixing it the other way has the mirror-image cost
    and it reached the data: under importlib pytest does not put a test file's own directory
    on sys.path, so a test importing a sibling test module by bare name cannot import at all.
    shareAI-lab/learn-claude-code, one clone and two runs a minute apart at 7226f555: our
    flags gave "2 failed, 491 passed, 1 error", the project's own default gave "2 failed, 497
    passed" and no error. It ships no pytest settings of any kind, so prepend is how it runs
    itself. We lost six of its tests and manufactured the one collection error its row then
    reported as the project's, with "packages pytest could not find: test_skill_loading".

    Neither mode is safe as a fixed choice, so the choice is not fixed: the suite runs the
    way the project runs it, which is pytest's default unless the project's own settings say
    otherwise, and `repaired_arguments` adds `--import-mode=importlib` on the evidence of a
    dotted name that prepend could not import. A row's provenance therefore names the mode
    whenever it is not the project's own: absent means we changed nothing.
    """
    return ["-q", "-p", "no:cacheprovider",
            "--continue-on-collection-errors",
            *_stop_their_coverage(pytest_cov_installed)]


# A folder under the project's own test directory, when the whole tree cannot be collected in
# one process.
#
# K-Dense-AI/scientific-agent-skills refuses a whole-tree run in its own conftest, because its
# 155 skills each ship a `scripts/_common.py` and one process can only import one of them. It
# names the invocation it wants, one folder at a time, and that is the suite: both indicators
# recorded "pytest usage or collection error" and no number at all. We do not edit their guard.
#
# The trigger is what the run did, not which repository it was. A whole-tree run that executed
# no test at all, against a test directory holding folders, is the shape; a repository whose
# tree collects normally never reaches this and pays nothing.
#
# One folder is enough. A floor of two was a bound of ours, and the rule is whether the project
# keeps its tests in folders, not whether it keeps them in more than one: a project that refuses
# a whole-tree collection and has a single folder under `tests/` would have been left with its
# own refusal on the row, which reads as the project's property and is our number.


def _ran_tests(output: str) -> bool:
    """Whether pytest's own counts line says a test got as far as running.

    `_SUMMARY_LINE` is the same reader L1.20 quotes from, and a session abandoned before
    collection prints no counts line at all, which is the shape this is here to recognise."""
    return bool(_SUMMARY_LINE.search(output))


# How a uv workspace names the directories that hold its real suites. Matched on the text
# rather than parsed, because the analyzer reads a stranger's pyproject.toml and a TOML parser
# would refuse the whole file over a syntax error somewhere else in it.
_WORKSPACE_MEMBERS = re.compile(
    r"\[tool\.uv\.workspace\][^\[]*?members\s*=\s*\[(.*?)\]", re.DOTALL)


@boundary
def workspace_members(repo: Path) -> list[str]:
    """The member directories a uv workspace declares that hold a suite of their own.

    READ FROM THE DECLARATION AND NOT FROM THE RUN, which is the whole point. A workspace
    root collects a few stray tests, prints a counts line, and so looks to `_ran_tests`
    exactly like a project whose tree collects normally, so the folder-at-a-time fallback
    never fires for it. crewAIInc/crewAI reported 3 of 60 decision branches over 202 lines
    that way, at 9b38b545 on 2026-11-13, and 202 lines is not crewAI: its code sits in five
    members and its own `.github/workflows/tests.yml` runs `cd lib/crewai && uv run pytest`,
    `cd lib/crewai-tools && uv run pytest` and `uv run pytest lib/cli/tests
    lib/crewai-core/tests lib/crewai-files/tests`. It never runs pytest at the root at all.

    A glob such as `lib/*` is expanded here, so what comes back is directories that exist
    rather than patterns, and a member with no suite of its own is left out: collecting it
    costs one invocation that finds nothing and then reports itself as a folder whose tests
    did not pass, which is the same rule the `tests/__pycache__` exclusion below keeps.
    """
    # `text_or_empty` rather than a read wrapped in a catch of its own: a pyproject.toml that
    # is absent and one that cannot be read are the same answer to the question asked here,
    # which is whether this project declares workspace members, and that function is where
    # this package already says so.
    found = _WORKSPACE_MEMBERS.search(text_or_empty(repo / "pyproject.toml"))
    if not found:
        return []
    named = re.findall(r"[\"']([^\"']+)[\"']", found.group(1))
    return sorted({path.relative_to(repo).as_posix() for pattern in named
                   for path in repo.glob(pattern)
                   if path.is_dir() and any((path / folder).is_dir()
                                            for folder in _TEST_FOLDERS)})


@boundary
def collection_targets(repo: Path, output: str) -> list[str]:
    """The folders to collect one at a time, or an empty list to collect the tree as usual.

    Paths relative to the repository, sorted, so the same repository is collected in the same
    order on every run and the coverage of the whole is the union of the parts.

    A WORKSPACE IS ASKED FIRST, before the output is read at all. Every other reason to
    collect folder by folder is something the run did, and the comment below is right that
    the trigger is what the run did rather than which repository it was. A workspace is the
    one case where the fact is not in the output: the root run succeeds and says nothing
    wrong, and the suites it did not reach are named in the project's own declaration. See
    `workspace_members`."""
    members = workspace_members(repo)
    if members:
        return members
    if _ran_tests(output):
        return []
    for name in _TEST_FOLDERS:
        holder = repo / name
        if not holder.is_dir():
            continue
        # Not a hidden folder and not a dunder one. `tests/__pycache__` is bytecode, and
        # collecting it costs one pytest invocation that finds nothing and then reports itself
        # in the provenance as a folder whose tests did not pass. Measured on
        # K-Dense-AI/scientific-agent-skills, 2026-11-12: 158 folders found, 157 skills and
        # that. One underscore is kept, because the project's own `tests/_contract` and
        # `tests/_meta` are two of the skills it asks us to collect.
        found = sorted(f"{name}/{child.name}" for child in holder.iterdir()
                       if child.is_dir() and not child.name.startswith((".", "__")))
        if found:
            return found
    return []


# ---------------------------------------------------------------------------
# L1.20 test determinism
# ---------------------------------------------------------------------------

_SUMMARY_LINE = re.compile(r"(\d+ (?:failed|passed|error)[^\n]*)")


def _pytest_summary(output: str) -> str:
    """The last pytest summary counts line (e.g. `3 failed, 1219 passed in 10.0s`), or a
    generic note. This is what turns a bare 0/5 into a reason a reader can act on."""
    matches = _SUMMARY_LINE.findall(output)
    return matches[-1].strip() if matches else "no summary line"
