"""Which Java repositories are still owed a reading, read from the logs rather than from
whoever last looked at them.

A LIMIT THIS HARNESS CHOSE IS NEVER A READING ABOUT THE PROJECT. A timeout, a seed count, a
load ceiling, a killed run: when a measurement ends because it hit one of ours, the repository
is still owed a real one, and nothing here may treat that as its answer. The queue's remaining
list used to be rebuilt by hand with "VERDICT appears in the log, so it is done", which closed
a repository out on our own clock: NationalSecurityAgency/ghidra was killed at the 900-second
install budget and recorded DID NOT RUN, and only a person reading the log kept it queued. One
lane found the same defect in its own repair pass an hour after building it.

So the verdict is read by its REASON and not by its presence, and a log with no verdict at all
is a run that was killed, which is also ours.

ONE LOG HOLDS SEVERAL REPOSITORIES, because a stream is given a list. The first version of
this read each file whole, so disruptor's "VERDICT: RAN" marked the three repositories
measured beside it as having run, and one timeout anywhere in a file marked every repository
in it as ours. Each file is split into its per-repository sections and nothing is read across
a boundary.

    uv run python javaremaining.py javarepos.txt > still-owed.txt
"""
import importlib.util
import pathlib
import re
import subprocess
import sys
from typing import TypedDict

from l1_analyzer.boundary import boundary

LOGS = pathlib.Path.home() / "javalogs"
PAPER = pathlib.Path("/home/debian/dev/honest/adamzwasserman/slop-audit/"
                     "openhonest-paper-a-finite-testability")

_STAMPED = re.compile(r"^\s*instrument: ([0-9a-f]{16})", re.M)


@boundary
def instrument_now() -> str:
    """The digest of the analyzer and the driver as they stand, from the driver's own function.

    run_panel.write_manifest hashes every module in l1_analyzer plus run_panel.py itself. It
    is the driver's digest and not one of this lane's making, on purpose: three lanes hashing
    three sets of inputs would each invalidate a different set of answers, which is worse than
    none. It takes the path to write, so it is already callable one repository at a time.
    """
    spec = importlib.util.spec_from_file_location("rp", PAPER / "run_panel.py")
    driver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)
    return driver.write_manifest(LOGS / ".instrument-now.json")["instrument"]


def stamps(body: str) -> frozenset[str]:
    """Every instrument digest recorded in one repository's section.

    Two of them means the analyzer changed while the measurement was running, which happened
    repeatedly on 2026-11-12 because the tracer was being repaired through the day. Neither
    digest can then be the current one, so the row is not diagnosed from, which is the honest
    outcome: part of it was measured by code that no longer exists.
    """
    return frozenset(_STAMPED.findall(body))


@boundary
def the_process_list() -> str:
    """Every process's arguments, as `ps` prints them. It obtains data and decides nothing:
    which of those lines is a measurement is decided by `being_measured` below."""
    try:
        listing = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True,
                                 timeout=30, check=False).stdout
    except (OSError, subprocess.TimeoutExpired) as exc:
        # A COUNTER THAT CANNOT SEE ITS WORK IS NOT A COUNTER. This returned an empty set,
        # which reads as "nothing is measuring" and puts every live repository back in the
        # owed list, and two runs of one repository share a checkout: on 2026-11-12 that
        # wrote a row saying "0 finite decision points across 0 files" for mem0. The pool's
        # cap failed the same way an hour later, reading a timed-out wait as permission to
        # start the next repository, 52 times. So this refuses rather than guesses.
        raise SystemExit(f"cannot read the process list ({exc}), so what is measuring now is "
                         "unknown and an owed list would start a second run of a live "
                         "repository") from exc
    return listing


def being_measured(listing: str) -> frozenset[str]:
    """The repositories a measurement is running against right now.

    Left out of the owed list, because a queue that cannot see them starts a second
    measurement of the same repository beside the first: two builds in one checkout tree, two
    sets of Gradle daemons, and two rows where one was asked for. In flight is a third state
    beside answered and owed, and it is temporary, so nothing is recorded about it.

    Pure: it reads the listing it is handed and runs nothing."""
    found: set[str] = set()
    for line in listing.splitlines():
        if "runone.py" not in line or "uv run" not in line:
            continue
        for word in line.split():
            if word.count("/") == 1 and not word.startswith(("/", "-", "~")):
                found.add(word)
    return frozenset(found)

# What a reason says when the measurement ended on a limit of ours. Each one is a sentence
# this harness writes about itself, never one a build tool writes about a project.
OURS = (
    "timed out",                      # a seed, a suite or an install run out of clock
    "TimeoutExpired",                 # run_bounded ended the process group
    "It was allowed",                 # disclosure.timeout_note, naming the budget
    "raise it with --timeout",
    "did not complete",               # java_trace's incomplete-measurement refusals
    "killed by signal",
    "Could not open init generic class cache",   # a JVM this Gradle cannot compile under
    "Unsupported class file major version",
    "the slop audit harness ran this init script",
    # The install's own words for a build that stopped part way and left compiled test
    # classes behind. alibaba/arthas reads 12.1 per cent that way, over the modules that
    # compiled before its reactor gave up, and nothing else in its row says the reading is
    # partial: the coverage number is real and it is a number about part of the project.
    "the build gave up before the end",
    # Every sentence java_trace writes when part of a Gradle suite never started: the two that
    # refuse outright and the two that keep the figure and withhold the band. All four carry
    # this phrase, and matching it rather than "no band" is deliberate: under PANEL_SEEDS=1
    # the shared tally also writes "no band", for a repair pass asking one seed instead of
    # five, and marking THAT as owed would leave the queue re-measuring every repository for
    # ever. A suite part of which never ran is our failure; a seed count we chose is our
    # decision, and the two cannot share a marker.
    "test tasks that never started",
)

_HEAD = re.compile(r"^===== (\S+)")


class Observed(TypedDict):
    """One repository's section of one log: its verdict, and what produced it."""
    state: str
    said: str
    log: str
    stamps: frozenset[str]


def _diagnosable(settled: list[Observed], now: str) -> str:
    """Whether the rows that settled a repository can still be reasoned from.

    A reason can be perfectly good and still come from a tracer that has since changed, and a
    phrase list cannot see that at all. This is the half that can: the digest beside the row
    either is the instrument in use or it is not.
    """
    held = set().union(*(one["stamps"] for one in settled))
    if held == {now}:
        return "under the instrument in use"
    if not held:
        return "under an unrecorded instrument, so do not diagnose from it"
    return (f"under {', '.join(sorted(held))}, which is not {now}, "
            f"so do not diagnose from it")


def sections(text: str) -> list[tuple[str, str]]:
    """(repository, its own lines) for each repository a log covers, in order."""
    found: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        head = _HEAD.match(line)
        if head:
            found.append((head.group(1), []))
        elif found:
            found[-1][1].append(line)
    return [(name, "\n".join(body)) for name, body in found]


_COUNTED = re.compile(r"L1\.20:.*Tests run: (\d+)")
_NO_TESTS = "the suite ran no tests"


def disagreed_with_itself(body: str) -> str:
    """The sentence for a section whose two indicators contradict each other, or empty.

    L1.19 and L1.20 each run the project's suite from scratch, and the FIRST run pays for
    whatever the build still has to fetch or generate. prestodb/presto on 2026-11-12 is the
    case: L1.19 reported "the suite ran no tests ... no test results under
    **/target/surefire-reports/TEST-*.xml" quoting a Surefire failure, and L1.20 then counted
    605 tests in every one of five seeds from those same reports. One of the two is wrong
    about the same checkout, and whichever it is, it is ours: a suite does not run no tests
    and 605 tests in one measurement. So the repository is owed another reading, where a
    warmed build makes the first run cost what the later ones did."""
    if _NO_TESTS not in body:
        return ""
    counted = _COUNTED.search(body)
    if counted is None or int(counted.group(1)) == 0:
        return ""
    return (f"L1.19 says the suite ran no tests and L1.20 counted "
            f"{counted.group(1)} of them")


def verdict_of(body: str) -> tuple[str, str]:
    """(state, the sentence that decides it) for one repository's section.

    A section with no VERDICT line is not a finished full-panel attempt: the install-only and
    single-indicator helpers never print one, and a run still in flight has not got there.
    That is reported as its own state rather than folded into either answer, because an
    unfinished attempt is not a reading and is not a refusal."""
    if "VERDICT: RAN" in body:
        return "RAN", ""
    if "VERDICT: DID NOT RUN" not in body:
        return "UNFINISHED", "no full-panel attempt has finished for it"
    said = next((line.strip() for line in body.splitlines()
                 if any(word in line for word in OURS)), "")
    ours = said or disagreed_with_itself(body)
    return ("OURS", ours) if ours else ("THEIRS", "")


# What a repository's state is worth, best first. A reading that ran settles it; a refusal
# whose reason is the project's settles it; anything ending on a limit of ours does not.
_SETTLES = ("RAN", "THEIRS")


def main(listed: pathlib.Path) -> None:
    wanted = [line.strip() for line in listed.read_text().splitlines()
              if line.strip() and not line.startswith("#")]
    running = being_measured(the_process_list())
    measured: dict[str, list[str]] = {}
    seen: dict[str, list[Observed]] = {}
    now = instrument_now()
    print(f"# the instrument is {now} as of this reading", file=sys.stderr)
    for log in sorted(LOGS.rglob("*.log")):
        for name, body in sections(log.read_text(errors="replace")):
            state, said = verdict_of(body)
            seen.setdefault(name, []).append(
                Observed(state=state, said=said or log.name, log=log.name,
                         stamps=stamps(body)))
    owed: list[str] = []
    for repo in wanted:
        if repo in running:
            print(f"# {repo}: being measured now", file=sys.stderr)
            continue
        states = seen.get(repo, [])
        if not states:
            owed.append(repo)
            print(f"# {repo}: never measured", file=sys.stderr)
            continue
        best = next((s for s in _SETTLES
                      if any(s == one["state"] for one in states)), None)
        if best is not None:
            settled = [one for one in states if one["state"] == best]
            answer = ("ran" if best == "RAN"
                      else "answered, the reason is the project's")
            for digest in sorted(set().union(*(one["stamps"] for one in settled))
                                 or {"unrecorded"}):
                measured.setdefault(digest, []).append(repo)
            print(f"# {repo}: {answer}, {_diagnosable(settled, now)}", file=sys.stderr)
            # A STALE STAMP IS NEVER A REASON TO MEASURE AGAIN. It does not matter which
            # version of the harness took a reading as long as the row says which one, which
            # is the same rule the panel already applies to a repository's commit. Re-queueing
            # on the digest is a treadmill: every row would go stale at the next repair, and
            # the slots belong to the repositories that have never produced a reading at all.
            continue
        owed.append(repo)
        ours = [one["said"] for one in states if one["state"] == "OURS"]
        why = ours[0] if ours else "no full-panel attempt has finished for it"
        print(f"# {repo}: still owed: {why[:110]}", file=sys.stderr)
    for digest, repos in sorted(measured.items()):
        print(f"# {len(repos)} settled rows under instrument {digest}: "
              f"{', '.join(sorted(repos))[:200]}", file=sys.stderr)
    print("# Java repositories still owed a reading. A limit of ours is not an answer.")
    print("\n".join(owed))


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]))
