"""Runtime harness for L1.19 and L1.20 on a repository built and tested by Bazel.

WHAT FORCED IT, and a correction to the brief that asked for it. JetBrains/intellij-community
is in the Paper A panel and was handed to this lane as a JPS repository, JPS being JetBrains'
own project-model build system. In the checkout of 2026-11-13 its tests do not run that way.
Three things in the tree say so:

- `tests.cmd`, which the repository's own testing guide names, ends with
  `exec bazel.cmd run //build:run_tests_build_target -- <jvm flags>`.
- `tools/bt.cmd --module intellij.platform.util.tests --filter <class> --dry-run` prints the
  label it resolved and the command it would run: `//platform/util:util-tests_test` and
  `bazel.cmd test --test_output=summary --test_summary=terse --test_filter=<class>
  //platform/util:util-tests_test`.
- `AGENTS.md` states the invariant that keeps the two models in step: "`*.iml` files are the
  source of truth. They generate the `BUILD.bazel` files."

So JPS is still the project model, and Bazel is the build system a harness has to speak to.
This driver speaks to Bazel, through the wrapper the repository ships, so the Bazel version
is the one the project pins in `.bazelversion` rather than whatever this machine carries.

THE SCOPE IS OURS AND IS NAMED IN EVERY SENTENCE. This repository ships no command that runs
its whole test suite: `tests.cmd` exits 1 with "Error: --module is required" and `bt.cmd`
refuses a run with no selector. `bazel test //...` would be the whole suite, and on a machine
four measurement lanes share it is also tens of gigabytes of build output, which is a cost
other lanes pay. So a named package pattern is measured instead, every reading says which,
and no band is published over it.

WHAT IS MEASURED.

- **L1.19** is JaCoCo's branch counters, read out of the LCOV report `bazel coverage` writes.
  Bazel's own Java coverage runner IS JaCoCo, so the counters are the same instrument every
  Maven and Ant row in this panel is measured with; what differs is the format it arrives in.
  LCOV's `BRF` and `BRH` records are branches found and branches hit, per source file, and
  summing them gives the covered-and-total pair every language's verdict is built from.

- **L1.20** is five runs with `--nocache_test_results`, because a cached result is not a run,
  and with JUnit 5's own class and method orderers seeded per run where a Jupiter engine is
  in the test runtime. Bazel has no test-order seed of its own: `--runs_per_test` repeats a
  test and does not reorder, and `--test_sharding_strategy` divides tests between shards
  rather than shuffling them. A scope with no Jupiter engine returns n/a naming the runner.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Literal

from l1_analyzer import disclosure, jvm_coverage
from l1_analyzer.boundary import boundary
from l1_analyzer.pytest_trace import (
    L1Result,
    RunWords,
    coverage_verdict,
    determinism_tally,
)

# What says a repository's build is Bazel's. Either module file, because Bazel is in the
# middle of moving from WORKSPACE to MODULE.bazel and a repository may ship both.
_BAZEL_ROOTS = ("MODULE.bazel", "WORKSPACE.bazel", "WORKSPACE")
# The wrapper a repository ships so that everybody builds with the Bazel version it pins.
# JetBrains/intellij-community's `bazel.cmd` downloads bazelisk and then the Bazel named in
# `.bazelversion`, which on 2026-11-13 was a JetBrains build, 9.3.1-jb_20261106_1451.29.0.
_WRAPPERS = ("bazel.cmd", "bazelw", "tools/bazel")
# A Maven or Gradle build at the root means the Maven and Gradle lane already measures this
# repository, and two harnesses measuring one repository is two figures for one row.
_SOMEBODY_ELSE = ("pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle",
                  "settings.gradle.kts")

# WHICH TARGETS ARE MEASURED, and why it is not `//...`.
#
# `//...` is the whole suite and is what a complete reading needs. It is also a build of
# every target JetBrains/intellij-community declares, which on a 24-core machine shared by
# four measurement lanes is hours of compilation and tens of gigabytes of output; a full
# volume cost one lane 48 rows on 2026-11-12. So the pattern below is a bound of OURS, the
# package the repository's own testing guide uses as its worked example, and every sentence
# this module writes names it.
SCOPE = "//platform/util:all"

# LCOV's branch records, which is how `bazel coverage` reports what JaCoCo counted.
# BRF is branches found in one source file and BRH is branches hit in it.
_BRANCHES_FOUND = re.compile(r"^BRF:(\d+)$", re.MULTILINE)
_BRANCHES_HIT = re.compile(r"^BRH:(\d+)$", re.MULTILINE)
# And the line records beside them, for the line share L1.19's sixth criterion asks for.
_LINES_FOUND = re.compile(r"^LF:(\d+)$", re.MULTILINE)
_LINES_HIT = re.compile(r"^LH:(\d+)$", re.MULTILINE)

# What Bazel calls the combined coverage report, under whichever directory it is writing its
# output to. The directory is ASKED FOR and never guessed: `bazel-out` in the workspace is a
# convenience symlink and a repository can move it. JetBrains/intellij-community does, with
# `common --symlink_prefix=out/bazel-` in its `common.bazelrc`, so its symlinks are at
# `out/bazel-out` and a reader looking for `bazel-out/_coverage/_coverage_report.dat` finds
# nothing and reports a missing report about a run that wrote one. Caught on 2026-11-13
# before the first figure was published. `bazel info output_path` is Bazel answering for
# itself, and it is right whatever the prefix is.
_COMBINED_TAIL = Path("_coverage") / "_coverage_report.dat"


def named_path(printed: str, key: str, returncode: int, reason: str) -> Path | str:
    """The directory `bazel info <key>` named, or the reason it named none.

    Pure, so the decision can be asserted against a captured answer. The reason is returned
    rather than a default path, because a guess that happens to be wrong reports a missing
    report about a run that wrote one, which is what this exists to stop."""
    found = [line.strip() for line in printed.splitlines() if line.strip().startswith("/")]
    if not found:
        return (f"`bazel info {key}` exited {returncode} and named no directory, so this "
                f"harness does not know where Bazel put its {key}"
                + (f": {reason}" if reason else ""))
    return Path(found[-1])


def _info(bazel: list[str], key: str, repo: Path, home: Path, scratch: Path,
          timeout_seconds: float) -> Path | str:
    """Ask Bazel for one of its own paths.

    TWO KEYS SO FAR AND ONE FUNCTION, because the second one was about to be a copy of the
    first. `output_path` is where the combined coverage report lands and `bazel-testlogs` is
    where each test target's log lands, and both are moved by a repository that sets
    `--symlink_prefix`, which JetBrains/intellij-community does. Asking Bazel is right
    whatever the prefix is, and it bounds the search: reading the logs by walking the clone
    for a path pattern ran past 120 seconds over a 3.5 GB checkout on 2026-11-13, which is
    the same unbounded walk the Jupiter probe had to give up an hour earlier.

    The reading is `named_path`'s; this runs the command and hands over what it printed."""
    done = jvm_coverage.run_untrusted(
        [*bazel, "info", key, "--noshow_progress", "--curses=no", "--color=no"],
        cwd=repo, env=_env(home, scratch, None, ()),
        timeout_seconds=min(timeout_seconds, 900))
    return named_path(done.stdout, key, done.returncode, said(done.stdout, done.stderr))

# Bazel's own one-line result per test target, and its summary of the run.
_TARGET_RESULT = re.compile(r"^//(\S+)\s+(PASSED|FAILED|FLAKY|TIMEOUT|NO STATUS)", re.MULTILINE)
_EXECUTED = re.compile(r"Executed (\d+) out of (\d+) tests?")

# Jupiter's orderers, the only lever on the order of a JUnit suite that Bazel will carry, and
# the engine jar whose presence says something will read them.
# The engine whose orderers this harness sets, by the name its jar and its Bazel label
# both carry. Shared with the Ant driver through `jvm_coverage.JUPITER_ENGINE`, because the
# question is the same one and only the way of asking differs.
JUPITER_ENGINE = jvm_coverage.JUPITER_ENGINE

_JUPITER_ORDER = ("-Djunit.jupiter.testclass.order.default="
                  "org.junit.jupiter.api.ClassOrderer$Random",
                  "-Djunit.jupiter.testmethod.order.default="
                  "org.junit.jupiter.api.MethodOrderer$Random")


def recognises(repo: Path) -> bool:
    """Whether this repository's own build is Bazel's, and nobody else's."""
    return (bool(jvm_coverage.present(repo, _BAZEL_ROOTS))
            and not jvm_coverage.present(repo, _SOMEBODY_ELSE))


@boundary
def bazel_program(repo: Path) -> list[str] | str:
    """The command that runs Bazel for this repository, or the reason there is none.

    The repository's own wrapper first and always when it ships one. A wrapper exists so that
    everybody builds with the version the repository pins, and a system Bazel is whatever
    this machine happens to carry: JetBrains/intellij-community pins a JetBrains build of
    Bazel 9.3.1 in `.bazelversion`, and its `bazel.cmd` is what fetches it."""
    for name in _WRAPPERS:
        wrapper = repo / name
        if wrapper.is_file():
            return ["/bin/bash", str(wrapper)]
    found = shutil.which("bazel") or shutil.which("bazelisk")
    if found is None:
        return ("this repository ships no Bazel wrapper and neither bazel nor bazelisk is "
                "on this machine")
    return [found]


@boundary
def _scratch() -> Path:
    """A directory of ours for this run's temporary files, outside the clone."""
    return Path(tempfile.mkdtemp(prefix="slop-audit-bazel-"))


def _env(home: Path, scratch: Path, java_home: str | None,
         extra: tuple[str, ...]) -> dict[str, str]:
    """What a Bazel run gets.

    HOME is named rather than inherited, and it is the whole reason this function exists.
    Bazel keeps its output base under the user's home by default, and
    JetBrains/intellij-community's wrapper keeps its downloaded bazelisk and Bazel under
    `$HOME/.cache/JetBrains` as well. On a machine whose root filesystem reached 92 per cent
    on 2026-11-11 while its data volume had 155 GB free, that is where tens of gigabytes
    would land. Pointed at a directory on the volume the run was told to use, the same rule
    `environment.py` states for every other toolchain's cache."""
    named = {"HOME": str(home), "TMPDIR": str(scratch), "LANG": "C",
             "PATH": os.environ.get("PATH", "")}
    if java_home:
        named["JAVA_HOME"] = java_home
    return named if not extra else {**named, "JAVA_TOOL_OPTIONS": " ".join(extra)}


def _home_for(repo: Path) -> Path:
    """Where Bazel's downloads and output base go for this repository.

    Beside the clone rather than inside it, so a walk of the repository does not meet
    gigabytes of build output, and on the same volume as the clone, so it is not the root
    filesystem.

    Path arithmetic and no directory creation, because the Jupiter probe asks this question
    too and a probe that creates a 6 GB cache's parent as a side effect is a write inside a
    question. `_made` is what creates it, at each place that is about to run Bazel."""
    return repo.parent / f"{repo.name}-bazel-home"


@boundary
def _made(home: Path) -> Path:
    """The Bazel home, created. Called only where a Bazel command is about to run."""
    home.mkdir(parents=True, exist_ok=True)
    return home


# Which pair of LCOV records each counter is written with, so one reader serves both and the
# counter is an argument rather than a second copy of the same function. L1.21.1 named the
# copies the hour they were written, and it was right: the two differed only in their
# regexes.
_LCOV_COUNTERS = {"branch": (_BRANCHES_HIT, _BRANCHES_FOUND),
                  "line": (_LINES_HIT, _LINES_FOUND)}


def lcov_totals(lcov_text: str,
                counter: Literal["branch", "line"]) -> tuple[int, int] | None:
    """(hit, found) summed over every source file in an LCOV report, or None when the report
    carries no record of that counter at all.

    Pure, so the reader can be asserted against a captured report.

    None rather than a pair of zeroes: a report with no BRF record is a coverage run whose
    instrument recorded no branch data, and a report whose every BRF is zero is a scope with
    no branches in it. They send a reader to different places."""
    hit_record, found_record = _LCOV_COUNTERS[counter]
    found = [int(one) for one in found_record.findall(lcov_text)]
    if not found:
        return None
    return sum(int(one) for one in hit_record.findall(lcov_text)), sum(found)


def executed(output: str) -> tuple[int, int]:
    """(tests Bazel ran, test targets it reported) from Bazel's own summary.

    Bazel counts TARGETS, not test cases: "Executed 3 out of 5 tests" means three test
    targets ran and two came from the cache. A target is a whole test class or a whole
    module's suite, so this is not a count of test cases and nothing here calls it one."""
    match = _EXECUTED.search(output)
    return (int(match.group(1)), int(match.group(2))) if match else (0, 0)


def ran_tests(output: str) -> bool:
    """Whether Bazel reported a test target at all.

    A build that failed prints no per-target result and no summary, so the absence of both is
    the difference between a suite that ran and a build that did not."""
    return bool(_TARGET_RESULT.search(output)) or executed(output)[1] > 0


# What a JUnit XML report calls the number of tests in it, which is the only count on this
# path that is a count of TESTS. Bazel's own summary counts TARGETS, and a target is a whole
# module's suite, so lifting that number onto `tests_reported` would say a repository ran two
# tests when it ran thousands.
_XML_TESTS = re.compile(r'\btests="(\d+)"')


def xml_tests(xml_text: str) -> int | None:
    """How many tests a JUnit XML report says it holds, or None when it says nothing.

    Pure. None and never zero, for the reason `L1Result.tests_reported` gives: a zero says
    the suite ran nothing, which is a claim about somebody's repository."""
    found = [int(one) for one in _XML_TESTS.findall(xml_text)]
    return sum(found) if found else None


# A target-level report rather than a per-test one. Bazel writes a `test.xml` for every test
# target, and when the runner inside it produced no JUnit report of its own, Bazel writes a
# stand-in whose single `<testcase>` names the TARGET: for
# `//platform/util:util-tests_test` on 2026-11-13 that read
# `<testsuite name="platform/util/util-tests_test" tests="1" ...><testcase
# name="platform/util/util-tests_test" ...>`. Reading `tests="1"` off that would say the
# repository ran one test, while the same run's log holds thousands of named tests. So a
# report whose testcase is its own suite is not a count of tests, and it says so.
_SUITE_NAME = re.compile(r'<testsuite\s+name="([^"]+)"')
_CASE_NAME = re.compile(r'<testcase\s+name="([^"]+)"')


def a_target_level_report(xml_text: str) -> bool:
    """Whether this report describes a target rather than the tests inside it.

    Pure. True when every testcase in it carries the suite's own name, which is the stand-in
    Bazel writes when the runner produced no JUnit report of its own."""
    suites = _SUITE_NAME.findall(xml_text)
    cases = _CASE_NAME.findall(xml_text)
    return bool(suites) and bool(cases) and set(cases) <= set(suites)


@boundary
def reported_tests(where: Path | str) -> int | None:
    """How many tests the test targets in Bazel's own testlogs report, or None.

    From each target's `test.xml`, which is the JUnit report Bazel's test runner writes, and
    never from Bazel's own "Executed N out of M tests" line: that line counts targets. A
    target-level stand-in is left out for the same reason, because its count is also a count
    of targets wearing a test's name. See `a_target_level_report`."""
    if isinstance(where, str):
        return None
    found = [one for one in where.rglob("test.xml") if one.is_file()]
    real: list[int] = []
    for one in found:
        text = one.read_text(errors="replace")
        counted = None if a_target_level_report(text) else xml_tests(text)
        if counted is not None:
            real.append(counted)
    return sum(real) if real else None


# What Bazel writes when the process running a test target was killed by a signal rather
# than returning a verdict. 137 is SIGKILL and 143 is SIGTERM, each 128 plus the signal.
_SIGNALLED = re.compile(r'exited with error code (1[0-9]{2})')


def killed_by_a_signal(xml_text: str) -> str | None:
    """The exit code in this report when the target was killed by a signal, or None.

    Pure. A killed process is neither a failing test nor a broken build, and Bazel's own
    report says which it was: this one read `failures="0" errors="1"` beside `exited with
    error code 137`."""
    found = _SIGNALLED.search(xml_text)
    return found.group(1) if found else None


@boundary
def host_killed_a_run(where: Path | str) -> str:
    """The sentence for a run the host killed, or nothing when none was.

    WHY THIS OUTRANKS THE TALLY'S ANSWER. Bazel prints `FAILED` for a test target whose
    process was killed, exactly as it does for one whose assertions failed, so the output
    alone cannot tell them apart and the tally scored `0/1` over
    JetBrains/intellij-community on 2026-11-13. What actually happened is in the kernel log:
    `Out of memory: Killed process 1523770 (java) total-vm:40346328kB, anon-rss:9572436kB`,
    on a 92 GB machine four measurement lanes were sharing. That is this host running out of
    memory, not a fact about the project, and a row scoring it as a failed run states our
    limit as their answer."""
    if isinstance(where, str):
        return ""
    for one in sorted(where.rglob("test.xml")):
        code = killed_by_a_signal(one.read_text(errors="replace"))
        if code is not None:
            return (f"a test target's process was killed rather than returning a verdict: "
                    f"Bazel's own report for it reads \"exited with error code {code}\", "
                    f"which is 128 plus a signal, so this is the host and not this project. "
                    f"No determinism reading was taken")
    return ""


def summarise(output: str) -> str:
    """What Bazel said each test target did, which is what turns a count into a reason."""
    results = _TARGET_RESULT.findall(output)
    if not results:
        return "Bazel reported no test target"
    bad = [f"//{name}: {state}" for name, state in results if state != "PASSED"]
    return (f"{len(results)} test target(s), all passed" if not bad
            else f"{len(results)} test target(s); " + "; ".join(bad[:3]))


def failures(output: str) -> bool:
    """Whether a test target failed, as against a build that did."""
    return any(state in ("FAILED", "FLAKY", "TIMEOUT")
               for _name, state in _TARGET_RESULT.findall(output))


# Bazel's own marker on a line that carries a diagnosis, and the lines it ends every failed
# command with. The reason comes FIRST and the summary comes last, which is the opposite of
# Maven and of Ant, so keeping the tail of a Bazel failure keeps "Build did NOT complete
# successfully" and throws the cause away. Measured on JetBrains/intellij-community on
# 2026-11-13: a refusal read "Target //platform/util:custom-javac-options up-to-date ... |
# ERROR: Build did NOT complete successfully", and the analysis error that actually stopped
# the build was 30 lines higher.
_BAZEL_DIAGNOSIS = "ERROR:"
_BAZEL_SUMMARY = ("Build did NOT complete successfully", "Elapsed time:", "INFO: ",
                  "Executed ", "FAILED: Build did NOT")


def said(stdout: str, stderr: str) -> str:
    """What Bazel said that a reader can act on: its first lines marked ERROR, or its last
    lines when it marked none.

    Pure, so the reader can be asserted against a captured failure. First rather than last,
    and `disclosure.tail` is still the fallback, because a command that failed without
    printing an ERROR line has said whatever it said at the end."""
    marked = [line.strip() for line in f"{stdout}\n{stderr}".splitlines()
              if _BAZEL_DIAGNOSIS in line
              and not any(one in line for one in _BAZEL_SUMMARY)]
    return " | ".join(marked[:3]) if marked else disclosure.tail(stdout, stderr)


def _no_result(returncode: int, output: str) -> str:
    """Why a run reported no test target, with Bazel's own last lines behind it."""
    reason = said(output, "")
    return (f"bazel exited {returncode} and reported no test target under {SCOPE}, so the "
            f"build failed or the pattern matched no test"
            + (f": {reason}" if reason else ""))


def _words() -> RunWords:
    """What one determinism attempt is called here. Bazel has no seed; the seed is Jupiter's,
    which is the thing that varies the order, so an attempt is a seed."""
    return {"unit": "seed",
            "timed_out": "a randomized run timed out",
            "no_runs": _order_not_varied(None),
            "describe": f"randomized-order runs of {SCOPE} passed cleanly (JUnit 5 Jupiter "
                        f"class and method orderers, seeded per run and run with "
                        f"--nocache_test_results; Bazel has no test-order seed of its own)",
            "build_failed": "the test targets all passed and bazel still failed, which is a "
                            "broken build rather than a flaky suite"}


def _order_not_varied(engine: str | None) -> str:
    """The sentence for a suite whose order this harness could not vary. OURS, and it names
    the runner, because a reader told only that determinism was not measured will go looking
    in the repository."""
    return ("this harness cannot randomize the order of this suite: Bazel has no test-order "
            f"seed, and no JUnit 5 Jupiter engine was found in the test runtime of {SCOPE}, "
            "so the only orderers it would carry are ignored. No randomized run was made"
            if engine is None else
            f"the Jupiter engine {engine} was found but no randomized run completed")


# HOW MANY CORES BAZEL MAY TAKE, and the night that forced the number. Bazel's default is
# every core on the machine, and it starts a worker JVM per job. On bigvps on 2026-11-13,
# with four measurement lanes already running and an openjdk tier1 suite of this lane's own,
# one `bazel build` of JetBrains/intellij-community took the one-minute load average from 70
# to 523 and ssh stopped answering its banner for four minutes. Nothing of ours crashed and
# four other lanes were measuring through it, which is the whole reason this is a bound and
# not a comment. A quarter of the cores, like the jtreg driver's JOBS beside it.
def _jobs() -> int:
    """How many build and test actions Bazel may run at once on a shared machine."""
    return max(1, (os.cpu_count() or 4) // 4)


def _command(bazel: list[str], verb: str, extra: list[str]) -> list[str]:
    """One Bazel command line: the repository's own wrapper, a verb, our flags, the scope.

    `--noshow_progress`, `--curses=no` and `--color=no` because the output is read by a
    program: Bazel's progress display rewrites its own lines, and the tail of it would be a
    line of carriage returns where the reason should be.

    `--jobs` because the panel measures one repository at a time on a machine other lanes
    share. See `_jobs`."""
    return [*bazel, verb, "--noshow_progress", "--curses=no", "--color=no",
            "--test_output=summary", f"--jobs={_jobs()}", *extra, SCOPE]


# The sibling repository JetBrains/intellij-community's own Bazel module extension reads, and
# the script in the repository that fetches it. `build/jps_model.bzl` walks the JPS model to
# generate Bazel targets, and that model names modules outside the community checkout: a
# `bazel build //platform/util:all` of a plain clone failed on 2026-11-13 with
#
#   ERROR: build/jps_model.bzl:181:31: An error occurred during the fetch of repository
#   '+jps_dynamic_deps_community_extension+jps_dynamic_deps_community':
#   Error in read: java.io.FileNotFoundException:
#   .../android/android-adb/intellij.android.adb.iml (No such file or directory)
#
# `getPlugins.sh` at the repository root is what clones it, so this runs the project's own
# script rather than inventing a URL: a dependency the project declares, fetched the way the
# project declares it.
_PLUGINS_SCRIPT = "getPlugins.sh"
_PLUGIN_SIBLING = "android"


@boundary
def plugins_fetched(repo: Path, scratch: Path, timeout_seconds: float) -> str:
    """Run the repository's own plugin-fetch script when the sibling it fetches is absent,
    and say what happened either way.

    A sentence and not a boolean, because the caller puts it on the row and a reader of a
    failed Bazel analysis needs to know whether this ran. Nothing is run when the sibling is
    already there, so a second measurement of the same clone does not re-clone it."""
    script = repo / _PLUGINS_SCRIPT
    if (repo / _PLUGIN_SIBLING).is_dir():
        return f"{_PLUGIN_SIBLING}/ was already in the checkout"
    if not script.is_file():
        return f"this repository ships no {_PLUGINS_SCRIPT}"
    done = jvm_coverage.run_untrusted(
        ["/bin/sh", str(script), "--shallow"], cwd=repo,
        env={"HOME": str(_made(_home_for(repo))), "TMPDIR": str(scratch),
             "PATH": os.environ.get("PATH", "")},
        timeout_seconds=min(timeout_seconds, 3600))
    if (repo / _PLUGIN_SIBLING).is_dir():
        return f"`sh {_PLUGINS_SCRIPT} --shallow` fetched {_PLUGIN_SIBLING}/"
    return (f"`sh {_PLUGINS_SCRIPT} --shallow` exited {done.returncode} and left no "
            f"{_PLUGIN_SIBLING}/ in the checkout, which this repository's own Bazel module "
            f"extension reads: {said(done.stdout, done.stderr)}")


@boundary
def install(repo: Path, scratch: Path, timeout_seconds: float) -> dict[str, object]:
    """Build the scope's test targets, and prove it by asking Bazel what it built.

    `bazel build` is the install here: a Bazel repository has no dependency-fetch step of its
    own, because fetching is part of building. `verified` is the count of test targets the
    query found and the build's own exit code, not the exit code alone, because a pattern
    that matches nothing also builds cleanly."""
    bazel = bazel_program(repo)
    if isinstance(bazel, str):
        return {"installed": False, "verified": bazel, "by": None, "attempts": [bazel],
                "jdk": None}
    home = _made(_home_for(repo))
    sibling = plugins_fetched(repo, scratch, timeout_seconds)
    found = jvm_coverage.run_untrusted(
        [*bazel, "query", f"tests({SCOPE})", "--noshow_progress", "--curses=no",
         "--color=no"],
        cwd=repo, env=_env(home, scratch, None, ()),
        timeout_seconds=min(timeout_seconds, 1800))
    targets = [line.strip() for line in found.stdout.splitlines() if line.startswith("//")]
    # OUR OWN CLOCK FIRST, for the reason `jvm_coverage.stopped_by_us` gives: a query this
    # harness stopped names no target either, and that is not a fact about the repository.
    ours = jvm_coverage.stopped_by_us(found.returncode, min(timeout_seconds, 1800),
                                      f"`bazel query tests({SCOPE})`")
    if ours is not None:
        return {"installed": False, "verified": ours, "by": "bazel query",
                "attempts": [sibling, "bazel query"], "jdk": None, "ours_ran_out": True}
    if not targets:
        return {"installed": False,
                "verified": f"`bazel query tests({SCOPE})` exited {found.returncode} and "
                            f"named no test target: "
                            f"{said(found.stdout, found.stderr)}",
                "by": "bazel query", "attempts": [sibling, "bazel query"],
                "jdk": None}
    built = jvm_coverage.run_untrusted(
        _command(bazel, "build", []), cwd=repo, env=_env(home, scratch, None, ()),
        timeout_seconds=timeout_seconds)
    stopped = jvm_coverage.stopped_by_us(built.returncode, timeout_seconds,
                                         f"`bazel build {SCOPE}`")
    if stopped is not None:
        return {"installed": False, "verified": stopped, "by": "bazel build",
                "attempts": [sibling, "bazel query", "bazel build"], "jdk": None,
                "ours_ran_out": True}
    if built.returncode != 0:
        return {"installed": False,
                "verified": f"`bazel build {SCOPE}` exited {built.returncode} over the "
                            f"{len(targets)} test target(s) in that scope: "
                            f"{said(built.stdout, built.stderr)}",
                "by": "bazel build",
                "attempts": [sibling, "bazel query", "bazel build"], "jdk": None}
    return {"installed": True,
            "verified": f"`bazel build {SCOPE}` exited 0 and `bazel query tests({SCOPE})` "
                        f"names {len(targets)} test target(s), the first being {targets[0]}; "
                        f"the scope is this harness's bound and not the whole repository",
            "by": f"bazel build {SCOPE} (through the repository's own wrapper, so the Bazel "
                  f"version is the one it pins)",
            "attempts": [sibling, "bazel query", "bazel build"], "jdk": None}


@boundary
def decision_space_coverage(repo: Path, timeout_seconds: float,
                            runtime_override: str | None) -> L1Result:
    """L1.19 for a Bazel repository: `bazel coverage` over the named scope, read from LCOV.

    Bazel's Java coverage runner is JaCoCo, so this is the same instrument as every Maven and
    Ant row in the panel. `--combined_report=lcov` is what makes Bazel merge every target's
    data into one report instead of leaving one per target."""
    bazel = bazel_program(repo)
    if isinstance(bazel, str):
        return jvm_coverage.na(bazel)
    scratch = _scratch()
    home = _made(_home_for(repo))
    done = jvm_coverage.run_untrusted(
        _command(bazel, "coverage", ["--combined_report=lcov"]), cwd=repo,
        env=_env(home, scratch, runtime_override, ()), timeout_seconds=timeout_seconds)
    reason = said(done.stdout, done.stderr)
    # OUR OWN CLOCK FIRST, and with the evidence beside it. The shared verdict returns the
    # timeout sentence and nothing else, and that sentence says what this harness allowed
    # without saying what the suite had done: JetBrains/intellij-community's row read "test
    # suite timed out before coverage could be measured. It was allowed 7200s" on 2026-11-13
    # over a target whose test log held 913 KB of named tests passing. A reader of that row
    # cannot tell a suite that ran for two hours from one that never started, and the
    # difference is the whole of what the row is for.
    if done.returncode == 124:
        return jvm_coverage.na(
            f"this harness stopped `bazel coverage {SCOPE}` at its own bound of "
            f"{timeout_seconds:.0f} seconds, so no coverage report was written. The suite "
            f"was running when it was stopped: "
            f"{_how_far(_info(bazel, 'bazel-testlogs', repo, home, scratch, 900.0))}")
    where = _info(bazel, "output_path", repo, home, scratch, timeout_seconds)
    text, missing = _report_text(where)
    branches = lcov_totals(text, "branch") if text else None
    return coverage_verdict(
        covered=None if branches is None else branches[0],
        total=None if branches is None else branches[1],
        returncode=done.returncode, timeout_seconds=timeout_seconds,
        no_report=(f"`bazel coverage {SCOPE}` exited {done.returncode} and wrote no branch "
                   f"record this reader could find: "
                   + (missing if not text else
                      "the combined LCOV report carries no BRF record, so Bazel's coverage "
                      "runner recorded no branch data")),
        nothing_to_cover=f"the LCOV report for {SCOPE} records zero branches found",
        how=f"JaCoCo BRANCH counters as Bazel's own Java coverage runner records them, read "
            f"from the LCOV BRF and BRH records of the combined report under the directory "
            f"`bazel info output_path` named; `bazel coverage {SCOPE}` through the "
            f"repository's own wrapper",
        toolchain="the JDK Bazel's own java toolchain selected for this repository",
        said=reason, lines=lcov_totals(text, "line") if text else None,
        a_test_ran=ran_tests(done.stdout + done.stderr))


@boundary
def _how_far(where: Path | str) -> str:
    """What the test logs show the suite had done, for a run this harness stopped.

    The size of each log and its last line, which is the runner's own account of where it
    was. Not a count of tests: Bazel's own count arrives in its summary, a run we stopped
    printed none, and counting somebody else's suite by eye is not a measurement.

    `where` is Bazel's own `bazel-testlogs` directory, or the reason it did not say. Handed
    in rather than looked for, because walking the clone for the path ran past 120 seconds
    over a 3.5 GB checkout."""
    if isinstance(where, str):
        return where
    found = sorted(one for one in where.rglob("test.log") if one.is_file())
    if not found:
        return (f"no test log was written under {where}, so the suite had not started a "
                f"test target")
    said = []
    for log in found[:3]:
        lines = log.read_text(errors="replace").splitlines()
        said.append(f"{log.parent.name} wrote {log.stat().st_size} bytes, last line "
                    f"{lines[-1][:120] if lines else '(empty)'}")
    return "; ".join(said)


@boundary
def _report_text(where: Path | str) -> tuple[str, str]:
    """(the combined LCOV report's text, why there is none): the report Bazel wrote.

    Two values rather than one, because an empty string on its own means "no branch data"
    to the caller and would hide both a directory Bazel never named and a report that is
    simply not there. Each of the three cases says which it is."""
    if isinstance(where, str):
        return "", where
    report = where / _COMBINED_TAIL
    if not report.is_file():
        return "", f"the combined LCOV report is not at {report}"
    return report.read_text(), ""


@boundary
def jupiter_engine(bazel: list[str], repo: Path, scratch: Path,
                   timeout_seconds: float) -> str | None:
    """The Jupiter engine this scope's tests run with, by label, or None.

    ASKED OF BAZEL AND NOT OF THE FILESYSTEM, which is the whole reason this exists beside
    `jvm_coverage.jupiter_engine`. The shared one globs for the jar, which is right for an
    Ant project whose libraries sit in a 104 MB `lib` folder. A Bazel project fetches its
    dependencies into an output base that held 5.4 GB for one test target on 2026-11-13, and
    globbing it ran past 120 seconds without answering while another Bazel was writing into
    it; `rglob` also follows Bazel's own symlink chains, so the walk has no bound anybody
    here chose. `bazel query deps` is the dependency graph the target actually builds
    against, which is the question this is asking, and it answers in seconds."""
    done = jvm_coverage.run_untrusted(
        [*bazel, "query", f'filter("{JUPITER_ENGINE}", deps({SCOPE}))',
         "--noshow_progress", "--curses=no", "--color=no"],
        cwd=repo, env=_env(_made(_home_for(repo)), scratch, None, ()),
        timeout_seconds=min(timeout_seconds, 900))
    found = [line.strip() for line in done.stdout.splitlines()
             if JUPITER_ENGINE in line and line.strip().startswith(("@", "//"))]
    return found[0] if found else None


@boundary
def test_determinism(repo: Path, runs: int, timeout_seconds: float,
                     runtime_override: str | None) -> L1Result:
    """L1.20 for a Bazel repository: `runs` runs of the named scope with the order varied.

    `--nocache_test_results` on every run, because Bazel returns a cached result for an
    unchanged target and a cached result is not a run: without it the second through fifth
    attempts would report the first attempt's outcome and the count would be arithmetic
    rather than measurement."""
    bazel = bazel_program(repo)
    if isinstance(bazel, str):
        return jvm_coverage.na(bazel)
    scratch = _scratch()
    home = _made(_home_for(repo))
    engine = jupiter_engine(bazel, repo, scratch, timeout_seconds)
    if engine is None:
        return jvm_coverage.na(_order_not_varied(None))
    outcomes = ((done.returncode, done.stdout + done.stderr) for done in
                (_run(bazel, repo, home, scratch, runtime_override, seed, timeout_seconds)
                 for seed in range(1, runs + 1)))
    verdict = determinism_tally(outcomes, _words(), ran_tests, summarise, _no_result,
                                failures, timeout_seconds=timeout_seconds)
    # Read after the runs rather than counted during them, because both answers are in the
    # XML each test target writes and not in anything Bazel prints to us.
    logs = _info(bazel, "bazel-testlogs", repo, home, scratch, 900.0)
    # A RUN THE HOST KILLED OUTRANKS THE TALLY. See `host_killed_a_run`.
    killed = host_killed_a_run(logs)
    if killed:
        return jvm_coverage.na(killed)
    counted = reported_tests(logs)
    return verdict if counted is None else {**verdict, "tests_reported": counted}


def _run(bazel: list[str], repo: Path, home: Path, scratch: Path, java_home: str | None,
         seed: int, timeout_seconds: float) -> subprocess.CompletedProcess[str]:
    """One randomized run of the scope, with the seed in the test JVM's own options.

    The orderers reach the test JVM through `--test_env`, which is how Bazel passes an
    environment variable into a test action, and JAVA_TOOL_OPTIONS is what a JVM reads at
    startup whatever started it."""
    options = " ".join((*_JUPITER_ORDER,
                        f"-Djunit.jupiter.execution.order.random.seed={seed}"))
    return jvm_coverage.run_untrusted(
        _command(bazel, "test", ["--nocache_test_results",
                                 f"--test_env=JAVA_TOOL_OPTIONS={options}"]),
        cwd=repo, env=_env(home, scratch, java_home, ()),
        timeout_seconds=timeout_seconds)
