"""Run a Java project's own test suite under JaCoCo's agent, and read what the run recorded.

`java_build` decides which build system a repository uses and where its builds sit, and it
executes nothing. This module executes. It writes the Gradle init script outside the
repository, builds the command that runs the project's own test goal or task, hands that build
an agent and a JDK it accepts, holds the clock one repository's builds share, and then reads
the XML the test runner wrote for machines rather than the summary the build printed for
people.

L1.19 and L1.20 both run the suite and differ only in what they do with the run afterwards, so
one owner runs it and both drivers call that owner. A second copy of this would be two places
for one measurement to start disagreeing, which is the shape this package reports in other
people's code.

Split out of `java_trace` on 2026-11-16, when that module crossed the god-file line a second
time.
"""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import TypedDict

from l1_analyzer import incomplete
from l1_analyzer.boundary import boundary
from l1_analyzer.jacoco import JACOCO_VERSION, agent_env, exec_files
from l1_analyzer.java_build import (
    JavaBuild,
    _measured_variants,
    _production_classes,
    _read_if_written,
    _tests_switched_off_note,
)
from l1_analyzer.java_host import build_said, run_under_a_jdk_it_accepts

# Surefire's per-run summary, e.g. "Tests run: 12, Failures: 0, Errors: 0, Skipped: 0".
_SUREFIRE = re.compile(r"(Tests run: \d+[^\n]*)")
# The two counts in that line that mean a test failed. Skipped is not a failure and Tests run
# is the denominator.
_FAILED = re.compile(r"(?:Failures|Errors): (\d+)")

# How the agent reaches the JVM that runs the tests, which is a different question in each
# build system and the reason this file carries two mechanisms rather than one.
#
# Maven forks its test JVMs from Surefire, and JAVA_TOOL_OPTIONS reaches them: the JVM reads
# that variable at startup and no pom can override it. Naming the plugin goals on the command
# line does NOT work, because `prepare-agent` only sets the `argLine` property and a pom that
# writes `<argLine>` in its Surefire configuration overrides the property. google/guice does
# exactly that and was recorded as having no coverage while all its tests passed.
#
# Gradle does not pass JAVA_TOOL_OPTIONS down to its test workers. Measured on 2026-11-07
# against mockito: the agent variable produced a 45-byte exec file and 10 of 3439 branches,
# where the init script below produced 2772 of 3393. So Gradle gets the agent the way Gradle
# delivers JVM arguments to workers, through its own jacoco plugin, applied from an init script
# outside the project. The plugin sets the agent on every Test task, which is the only path
# into a Gradle worker.
#
# Neither mechanism edits the project's build files, which is the point they share: waiting for
# a target to ship a coverage plugin measures which teams configure coverage, not which
# decisions their tests reach.
#
# The script waits for `java-base` rather than for Gradle's `java` plugin. An Android module
# applies `com.android.library` or `com.android.application`, which bring in `java-base` and
# never `java`, so the condition that used to guard these lines was false on every Android
# module in the panel and the agent reached none of their unit tests. bumptech/glide,
# realm/realm-java, yuliskov/SmartTube, LawnchairLauncher/lawnchair and
# nostra13/Android-Universal-Image-Loader all reported "the suite executed none of this
# project's compiled classes" for that reason. Gradle's `java` plugin applies `java-base` too,
# and so does the Kotlin JVM plugin, so one condition reaches all three.
#
# It still WAITS. The first attempt applied jacoco to every project unconditionally, which
# runs while the project is being created and before its own build script has been read, and
# apple/pkl stopped building: "Failed to apply plugin 'org.jetbrains.kotlin.jvm' >
# Gradle#projectsEvaluated(Action) on build ':' cannot be executed in the current context".
# Measured on 2026-11-11, against a repository whose coverage this harness had already read.
# `plugins.withId` runs our lines in the middle of the project applying its own plugins,
# which is where the old script ran them and where nothing of the project's is disturbed.
#
# The attachment goes on through `configureEach`, Gradle's lazy form, falling back to the
# eager one on a wrapper too old to have it. The first version used the eager form everywhere
# and apple/pkl stopped building: "Failed to apply plugin 'org.jetbrains.kotlin.jvm' >
# Gradle#projectsEvaluated(Action) on build ':' cannot be executed in the current context".
# Bisected against pkl on 2026-11-11: the jacoco lines alone build it fine, and adding the
# eager `withType(Test) { ... }` beside them fails. The eager form realizes every Test task
# the moment it is called and every task registered after it, and our line is called while the
# project is still applying its own plugins, so the Kotlin plugin was left registering a
# lifecycle callback after the lifecycle had moved on. `configureEach` configures each task
# when Gradle realizes it, which is also what the record wants: a task nobody realized is a
# task that did not run.
# The plugins whose arrival this harness waits for before attaching anything, as Gradle spells
# their ids. Gradle's own `java` plugin applies `java-base`, and so does the Kotlin JVM
# plugin, so one id covers both. The Android Gradle plugin does not: bumptech/glide's
# `:library:testDebugUnitTest` ran its tests under the `java-base` condition alone and
# recorded no coverage at all, measured on 2026-11-11, because nothing of ours had been
# attached to it. Each Android plugin is named instead.
#
# The list is walked and the first arrival wins. A project applying two of these would
# otherwise attach twice, which writes every test task into the record twice and reads as a
# project with twice the test tasks it has.
_WAITING_FOR = ("['java-base', 'com.android.application', 'com.android.library', "
                "'com.android.dynamic-feature', 'com.android.test']")
# One line per Test task that STARTED: its path, the class of its `options`, which is how
# Gradle spells which runner will drive it, and the Jupiter engine jar on its test classpath
# or a word saying there is none. Written outside the repository, beside the init script, for
# the same reason the script is.
#
# Written from `doFirst` rather than while the task is configured, for the classpath: reading
# that at configuration time forces dependency resolution before the build has asked for it,
# and the answer is only true at execution anyway. The side effect is the better record. A
# task that was configured and never ran now leaves no line, so the file says what ran.
_PROBE = "test-tasks.txt"
_NO_JUPITER = "no-jupiter-engine"
# The two kinds of line in that record, each written at a different moment of the build.
#
# `RAN` is written when a Test task starts, and it is what a reading is taken from.
# `_DECLARED` is written when the task graph is ready, and it is every Test task THIS
# INVOCATION ASKED FOR, which is the only way to tell a complete record from a partial one.
#
# The graph and not the build. It was every Test task the build has, read at
# `projectsEvaluated`, and that is a different and much larger set: `gradle test` runs the
# `test` lifecycle task and nothing else, while a project may register Test tasks that
# `test` never depends on. apple/pkl has 212 of them and `test` asks for 59, so 153 "never
# ran" because they were never asked, and both of pkl's bands were withheld over it on
# 2026-11-12 after it had read 73.8 per cent and a clean 0 of 5. A rule of ours suppressing
# a reading is the same defect as a rule of ours publishing one.
#
# The difference decides a refusal. `_order_not_randomized` read the ran lines alone and said
# "no Gradle test task in this project runs on JUnit Jupiter" whenever none of them showed
# Jupiter, so a build that stopped before its Jupiter task started reported the engine of
# whichever tasks happened to run as if it were the project's. LMAX-Exchange/disruptor was
# refused that way on 2026-11-11 and read 5 of 5 on 2026-11-12 with the orderers reaching
# every task it has; the older reading was taken while this harness handed Gradle an init
# script it had to compile afresh every run, which is a defect since removed, and the newer
# one with that gone. A partial record is this harness failing to measure and a complete one
# is a fact about their build, and the two now say so in different words.
RAN = "ran"
_DECLARED = "declared"


def _gradle_init(probe: Path, randomize: bool) -> str:
    """The init script's text: JaCoCo on every project, a record of every Test task that
    runs, and Jupiter's two order properties when `randomize` asks for them.

    BOTH VALUES ARE IN THE TEXT, and that is the only mechanism that works. They were moved
    onto the command line for a cache saving, as `-P` and then as `-D`, and measurement on
    2026-11-12 says neither is dependable. An init script is applied to every build in the
    tree, and a `buildSrc` directory and an included build are each their own build whose
    `startParameter.projectProperties` is empty, so `-P` raised on skylot/jadx, which has a
    buildSrc with its own settings file. `-D` read through `System.getProperty` is null on
    Gradle 6.9.2 and present on 9.x, measured against GoogleContainerTools/jib under JDK 11
    and a bare project under JDK 21, so it broke every Gradle 6 repository in the lane the
    moment it shipped. `startParameter.systemPropertiesArgs` carried it on both versions and
    still says nothing about a buildSrc.

    The text is the text. It reaches every build in the tree on every Gradle version without
    asking Gradle to carry anything, and the cost is the one the original paid: a script
    Gradle has not compiled before, once per run, in a compiled-script cache it shares. That
    cost was measured and is not what broke jib or dex2jar; read `_init_script`.

    One script for both indicators, with `randomize` the only difference between them. Two
    hand-written scripts would be two places for the agent to be attached from."""
    asked = "true" if randomize else "false"
    return f"""
def randomize = {asked}
def probe = new File('{probe.as_posix()}')
allprojects {{ project ->
  def done = false
  def carry = {{
    if (done) {{ return }}
    done = true
    project.apply plugin: 'jacoco'
    project.jacoco {{ toolVersion = '{JACOCO_VERSION}' }}
    def attach = {{ task ->
        if (randomize) {{
            task.systemProperty('junit.jupiter.testclass.order.default',
                                'org.junit.jupiter.api.ClassOrderer$Random')
            task.systemProperty('junit.jupiter.testmethod.order.default',
                                'org.junit.jupiter.api.MethodOrderer$Random')
        }}
        task.doFirst {{ started ->
            def engine = started.classpath.find {{ it.name.contains('junit-jupiter-engine') }}
            probe.append('{RAN}\\t' + started.path + '\\t'
                         + started.options.getClass().getSimpleName() + '\\t'
                         + (engine == null ? '{_NO_JUPITER}' : engine.name) + '\\n')
        }}
    }}
    def tests = project.tasks.withType(Test)
    try {{
        tests.configureEach(attach)
    }} catch (MissingMethodException ignored) {{
        tests.all(attach)
    }}
  }}
  {_WAITING_FOR}.each {{ id -> project.plugins.withId(id, {{ carry() }}) }}
}}
gradle.taskGraph.whenReady {{ graph ->
  graph.allTasks.each {{ t ->
    if (t instanceof org.gradle.api.tasks.testing.Test) {{
      probe.append('{_DECLARED}\\t' + t.path + '\\n')
    }}
  }}
}}
"""


@boundary
def _init_script(holder: Path, randomize: bool) -> Path:
    """The Gradle init script, written outside the repository, once per run.

    Outside, because writing it into the clone would edit the code under audit, and the claim
    this harness makes is that it measures the project as published.

    Per run, because the run's own probe path is in its text; see `_gradle_init` for why that
    is the only place it can be. A stable path was tried, on the belief that a fresh
    compiled-script cache entry per run was what failed GoogleContainerTools/jib and
    pxb1988/dex2jar with "Could not open init generic class cache". It was not: underneath
    that message both said "Unsupported class file major version 61", which is a Gradle
    version that cannot compile ANY new script under the JDK it was handed, and both now
    measure once the install refuses such a JDK.

    The randomized and unrandomized scripts are different files, so a run cannot read the
    other indicator's text."""
    path = holder / ("inject-jacoco-random.gradle" if randomize else "inject-jacoco.gradle")
    path.write_text(_gradle_init(holder / _PROBE, randomize))
    return path


def recorded(holder: Path, kind: str) -> list[str]:
    """The lines of one kind the init script wrote, with the kind stripped off the front.

    One reader for both kinds, because they are one file written at two moments of the build
    and two readers would be two places to forget which prefix belongs to which.

    `RAN` gives every Gradle Test task that started during the run. `_DECLARED` gives every
    Test task THIS INVOCATION ASKED FOR, by path, off the task graph, which is not every Test
    task the build has: that is a larger set a reading must not be judged against. Both are
    empty for a Maven build, which gets no init script, and `_DECLARED` is empty for a Gradle
    build that never got as far as a ready task graph."""
    text = _read_if_written(holder / _PROBE) or ""
    return sorted({line.split("\t", 1)[1] for line in text.splitlines()
                   if "\t" in line and line.split("\t", 1)[0] == kind})


@boundary
def _module_has_tests(root: Path, task: str) -> bool:
    """Whether the module a Test task belongs to compiled any test classes.

    A Gradle Test task with no tests in its module is reported NO-SOURCE and never executed,
    so it writes no line and looks exactly like one that could not run. pxb1988/dex2jar is
    nine test tasks of which two, `:d2j-base-cmd:test` and `:dex-reader-api:test`, belong to
    modules with no tests at all; its suite PASSED and L1.20 was still withheld as an
    incomplete measurement, measured 2026-11-12. A module with nothing to test is a fact
    about their build and not a hole in ours.

    Read off the compiled classes rather than asked of Gradle, because the question is only
    answerable after compilation and every Gradle hook that reports a task's outcome has been
    deprecated or removed across the five major versions this panel's wrappers span.

    The task path names the module: `:a:b:test` is the module at `a/b`, and the root project's
    own `:test` is the build root."""
    parts = [part for part in task.split(":") if part]
    module = root.joinpath(*parts[:-1]) if len(parts) > 1 else root
    for pattern in _COMPILED_TEST_CLASSES:
        for directory in module.glob(pattern):
            if directory.is_dir() and next(directory.rglob("*.class"), None) is not None:
                return True
    return False


# Where a Gradle module's compiled TEST classes land, by build and by plugin. Gradle's java
# plugin writes build/classes/<language>/test and the Android plugin writes a per-variant name.
_COMPILED_TEST_CLASSES = ("build/classes/*/test",
                          "build/intermediates/javac/*UnitTest/*/classes",
                          "build/intermediates/javac/*UnitTest/classes",
                          "build/tmp/kotlin-classes/*UnitTest")


def test_tasks_missing(holder: Path, ran: list[str], root: Path) -> str:
    """Which of this build's Test tasks could not run, named, or the empty string when none
    was in that position.

    A task is counted only when its module compiled test classes and the task still never
    started. A module with no tests is left out: see `_module_has_tests`.

    Silent when nothing was declared, because a build that did not reach `projectsEvaluated`
    has told us nothing to compare against, and reading that silence as "every task ran" is
    the reading this exists to stop."""
    declared = recorded(holder, _DECLARED)
    if not declared:
        return ""
    started = {line.split("\t", 1)[0] for line in ran}
    absent = sorted(path for path in declared
                    if path not in started and _module_has_tests(root, path))
    if not absent:
        return ""
    shown = "; ".join(absent[:3])
    if len(absent) > 3:
        shown += f" and {len(absent) - 3} more"
    return f"{len(absent)} of {len(declared)} never ran: {shown}"


def _no_test_task_note(build: JavaBuild, holder: Path) -> str:
    """What to add to a refusal when no task of type Test ran in the project's Gradle build.
    Empty for Maven, which writes no record, and empty when one did.

    A Gradle project whose build has no test task and one whose tests ran and covered nothing
    both reach `nothing_recorded`, and they send a reader to two different places."""
    if not build["how"]["init_script"] or recorded(holder, RAN):
        return ""
    return "; no task of type Test ran in this project's Gradle build"

def test_command(build: JavaBuild, holder: Path, randomize: bool) -> list[str]:
    """The command that runs the project's own suite under the agent, plus whatever the caller
    adds: nothing for L1.19, the randomization flags for L1.20.

    No coverage goal or task is named on it. Whether this build needs an init script to carry
    JaCoCo, and what else goes on the line, comes from the row rather than from a branch on the
    system's name.

    `extra` exists so there is one command line and not two. L1.20 used to build its own
    (`[command, "-q", *randomized, "test"]`), which left out every argument this row carries.
    When the properties that make a skipped suite run were added to the row on 2026-11-11,
    coverage got them and determinism did not, and the same repository would have reported a
    coverage number beside "the suite did not run"."""
    script = (["--init-script", str(_init_script(holder, randomize))]
              if build["how"]["init_script"] else [])
    extra = build["how"]["randomized"] if randomize else ()
    return [build["command"], *build["how"]["arguments"], *script, *extra, "test"]


# What `_run_untrusted` returns for a run it had to end at the deadline.
TIMED_OUT = 124


def timed_out_builds(ran: list[Ran], timeout_seconds: float) -> str:
    """Which of this repository's builds the clock stopped, named, with the bound they were
    each given. Empty when none did.

    Named because the bound is PER BUILD and a repository can ship many, so "the suite timed
    out" says nothing about which suite. ityouknow/spring-boot-examples ships sixteen separate
    builds, one of which is a Spring Boot aggregator over about thirty modules, and the row
    said only "test suite timed out before coverage could be measured. It was allowed 3600s"
    about a repository where fifteen builds had finished. Measured 2026-11-12."""
    late = [one["root"].name for one in ran if one["returncode"] == TIMED_OUT]
    if not late:
        return ""
    shown = ", ".join(late[:3]) + (f" and {len(late) - 3} more" if len(late) > 3 else "")
    return (f"{len(late)} of this repository's {len(ran)} builds was stopped by the clock, "
            f"each allowed {timeout_seconds:.0f}s of its own: {shown}")


def one_code(codes: list[int]) -> int:
    """The exit code a reader would act on, out of one per build the repository ships.

    A timeout wins over an ordinary failure and an ordinary failure over success. One build
    that could not finish in the time allowed means the repository was not measured, and a
    repository whose last build passes still has the earlier one's failure. A single build
    returns its own code, which is every repository but the collections."""
    if TIMED_OUT in codes:
        return TIMED_OUT
    return next((code for code in codes if code != 0), 0)


class Ran(TypedDict):
    """What one build's suite run left behind: where it ran, the execution data it wrote, the
    compiled classes that data should be reported over, what the build said, its exit code,
    and whether a test actually executed.

    One record per build, because a repository can ship several and each writes its own
    execution data into its own tree. Both facts a verdict needs are read here, once, from the
    build that produced them: an earlier version asked `surefire_ran_tests` twice, once against the
    build's own folder and once against the repository root, and a project built a folder
    below the root could answer the two differently."""
    root: Path
    produced: list[Path]
    classes: list[Path]
    said: str
    returncode: int
    a_test_ran: bool
    tests_failed: bool
    stepped: str


def run_the_suite(build: JavaBuild, holder: Path, agent: Path, env: dict[str, str],
                   timeout_seconds: float) -> Ran:
    """Run one build's own test suite under JaCoCo's agent and say what it left behind.

    `holder` is this build's own scratch folder and not a shared one. The init script and the
    record of which Test tasks ran both live in it, so two builds sharing a holder would have
    the second read the first's test tasks and report them as its own."""
    root = build["root"]
    data = holder / "jacoco.exec"
    run, _under, stepped = run_under_a_jdk_it_accepts(
        test_command(build, holder, randomize=False), root, env,
        agent_env(build, agent, data), timeout_seconds)
    produced = [] if run.returncode == TIMED_OUT else exec_files(build, root, data)
    evidence = test_evidence(root, build)
    return {"root": root, "produced": produced,
            "classes": _production_classes(root, _measured_variants(produced)),
            "said": build_said(run.stdout, run.stderr) + _no_test_task_note(build, holder),
            "returncode": run.returncode,
            "a_test_ran": surefire_ran_tests(evidence),
            "tests_failed": failing_tests(evidence),
            "stepped": stepped}


@boundary
def scratch_for(base: Path, index: int) -> Path:
    """One build's own scratch folder below the run's, made on the way out."""
    holder = base / str(index)
    holder.mkdir(parents=True, exist_ok=True)
    return holder


def partly_silent(ran: list[Ran]) -> str:
    """What to add when some of a repository's builds ran no tests and others did. Empty for
    the single-build case, and empty when every build ran something.

    A repository whose sixteen example projects include four that compile nothing is measured
    over the twelve that do, and the share it reports is then a share of twelve projects'
    decisions. The row says how many were silent rather than leaving the reader to assume the
    denominator covered everything."""
    silent = [one for one in ran if not one["a_test_ran"]]
    if len(ran) == 1 or not silent:
        return ""
    return f"; {len(silent)} of this repository's {len(ran)} builds ran no tests"


# What one REPOSITORY is allowed across all of its builds, as a wall clock in seconds.
#
# The per-build bound is the honest bound on one suite and this is not a substitute for it.
# What it stops is multiplication: sixty-four of anything turns a reasonable number into an
# unreasonable one and nothing else notices. wuyouzhuguli/SpringAll ships 64 separate builds,
# so at the published five seeds one row of 300 is 384 build executions.
#
# 28800, eight hours, chosen from measurement rather than roundness. Three repositories set
# it, all on 2026-11-12. ityouknow/spring-boot-examples had measured 11 of its 16 builds in
# 3 hours 54 minutes, about 1,280 seconds a build. wuyouzhuguli/SpringAll had measured 14 of
# its 64 in 1 hour 14 minutes, about 317 seconds a build. Both project to roughly eleven hours
# for one row at one seed, and five times that at the published five. And
# NationalSecurityAgency/ghidra, the largest single-project suite in the lane, was still
# running after four hours against a six-hour per-suite bound.
#
# Eight hours is above anything a single-project repository can reach, which is what makes it
# safe: at the published five seeds such a repository makes six suite runs, each bounded by
# the per-build hour, so six hours is its ceiling and this never bites one. For a collection
# it buys every build a coverage pass and most of them a determinism pass, which is a
# substantial partial reading instead of a row that costs days or disappears.
#
# PANEL_JAVA_REPOSITORY_BUDGET raises or lowers it for one run, and a value that is not a
# number of seconds is refused rather than ignored, because a bound nobody asked for is a
# bound nobody can read off the row.
_BUDGET_VARIABLE = "PANEL_JAVA_REPOSITORY_BUDGET"


def repository_budget() -> float:
    """The wall clock one repository's builds share. See `_BUDGET_VARIABLE`."""
    asked = os.environ.get(_BUDGET_VARIABLE)
    if asked is None:
        return 28800.0
    try:
        value = float(asked)
    except ValueError:
        value = 0.0
    if value <= 0:
        raise incomplete.refuse(
            "L1.19 decision-space coverage",
            f"{_BUDGET_VARIABLE} was set to {asked!r}, which is not a number of seconds")
    return value


def over_budget(measured: int, skipped: list[str], budget: float) -> str:
    """What to say when the repository's budget stopped the rest of its builds. Empty when it
    did not, which is every repository that ships one build and most that ship several."""
    if not skipped:
        return ""
    shown = ", ".join(skipped[:3]) + (f" and {len(skipped) - 3} more" if len(skipped) > 3
                                      else "")
    return (f"{measured} of this repository's {measured + len(skipped)} builds were measured "
            f"before its {budget:.0f}s budget ran out, and these were not: {shown}")


def failing_tests(evidence: str) -> bool:
    """Whether the evidence shows a test that failed, as against a build that did.

    Read from the counts Surefire wrote rather than from the build's exit code. A
    multi-module build whose tested module passes and whose next module fails to compile
    exits non-zero with every test green, and alibaba/arthas read 0/5 that way on
    2026-11-07: 31 tests in every seed, no failures, no errors, one later module broken."""
    return any(int(count) > 0 for count in _FAILED.findall(evidence))


def surefire_ran_tests(evidence: str) -> bool:
    """True when Surefire actually ran tests, false when nothing ran - a compilation error,
    or a module with no tests. This is the difference between a real determinism data point
    and the suite never executing."""
    return "Tests run:" in evidence


def surefire_summary(evidence: str) -> str:
    """The Surefire count line (e.g. `Tests run: 12, Failures: 2, Errors: 0, Skipped: 0`), or
    a generic note. This is what turns a bare 0/5 into a reason a reader can act on."""
    matches = _SUREFIRE.findall(evidence)
    return matches[-1].strip() if matches else "no test summary line"


# Neither sentence names Surefire. Gradle's Test task writes the same JUnit XML to its own
# place, and realm/realm-java's row read "the suite did not run (seed 1: Surefire wrote no
# test report)" about a repository that ships seven Gradle builds and no pom at all, measured
# 2026-11-12. A reader following that word goes looking for a Maven build that does not exist.
# The place looked in is added at each use, from the build's own row, which is the fact a
# reader needs and names the writer by implication.
_NO_REPORTS = "no test report was written"
_UNREADABLE_REPORT = "a test report was unreadable"

# Surefire's own totals, the attributes it writes on every <testsuite> element.
_COUNTED = ("tests", "failures", "errors", "skipped")


@boundary
def tests_that_failed(repo: Path, build: JavaBuild) -> frozenset[str]:
    """Which tests failed in the run that just finished, by class and method.

    Read so that a 0 of 5 can say which kind of 0 it is. A bare "0 of 5 randomized-order runs
    passed cleanly" reads as a suite in chaos, and apple/pkl's is the opposite: 5204 tests in
    every seed with the same single failure each time, which is one broken test and a suite
    that does not vary. The counts alone cannot tell those apart, because one failure per run
    could be a different test each run; the names can.

    Empty when no report names a failure, and empty for a report this cannot parse, because a
    name list is a disclosure and not a measurement: the counts above decide the verdict."""
    failed: set[str] = set()
    for report in _reports(repo, build):
        try:
            suite = ET.fromstring(report.read_text())
        except (OSError, ET.ParseError):
            continue
        for case in suite.iter("testcase"):
            # `is not None` and never a truth test. An Element's truth value is its CHILD
            # COUNT, so a `<failure>boom</failure>` with no children of its own is falsy and
            # `any(case.iter("failure"))` was False for every failing test in the fixture.
            if case.find("failure") is not None or case.find("error") is not None:
                failed.add(f"{case.get('classname', '?')}.{case.get('name', '?')}")
    return frozenset(failed)


@boundary
def _reports(repo: Path, build: JavaBuild) -> list[Path]:
    """Every per-test-class result file the build wrote, read from where that build system
    writes them. Globbed across the whole tree so a multi-module build counts all its modules
    and not just the root."""
    return sorted({p for pattern in build["how"]["test_reports"] for p in repo.glob(pattern)})


@boundary
def clear_reports(repo: Path, build: JavaBuild) -> None:
    """Delete the previous run's test results before starting the next one.

    The build leaves them on disk. Without this, a seed that fails to compile inherits the
    reports the seed before it wrote, and the harness reads a suite that never ran this time
    as a suite that ran and passed."""
    for report in _reports(repo, build):
        report.unlink(missing_ok=True)


@boundary
def test_evidence(repo: Path, build: JavaBuild) -> str:
    """What the test runner recorded about the run that just finished, as the `Tests run:`
    line the readers above expect, or a sentence saying why there is no count.

    Named for the evidence rather than for Surefire, because it reads Gradle's reports as
    well now and a name that said Surefire would be false on half the Java corpus. Both
    systems write the same four attributes per test class, so one parse serves both.

    Not Maven's console log. `-q` is on every command this module runs for the same reason
    it is on the coverage command: to keep an untrusted project's build chatter out of the
    result. But `-q` suppresses INFO, and Surefire's `Tests run:` summary
    is an INFO line. So the console said nothing, `surefire_ran_tests` read nothing as no tests, and
    EVERY Maven project on earth got "the suite did not run" from this harness. The fixture
    at hand ran one test, passed, and was reported as having executed none.

    One fact with two owners: the console log and the XML reports both claimed to say
    whether tests ran, and the quiet flag silently retired one of them. The XML is what
    Surefire writes for machines and `-q` does not touch it, so read that and let the console
    go back to being chatter. Coverage already worked this way, reading jacoco.xml rather
    than the log, which is why coverage kept measuring while determinism refused.

    No report at all carries whatever the project's own poms say about that, so a seed that
    produced no count says why it produced none. `_UNREADABLE_REPORT` does not: a report we
    cannot parse is a broken measurement, and a note about their build would point a reader
    away from it."""
    reports = _reports(repo, build)
    looked = f" under {' or '.join(build['how']['test_reports'])}"
    if not reports:
        return _NO_REPORTS + looked + _tests_switched_off_note(repo)
    totals = dict.fromkeys(_COUNTED, 0)
    for report in reports:
        try:
            suite = ET.fromstring(report.read_text())
        except (OSError, ET.ParseError):
            return _UNREADABLE_REPORT
        for name in _COUNTED:
            totals[name] += int(suite.get(name) or 0)
    if totals["tests"] == 0:
        return _NO_REPORTS + looked + _tests_switched_off_note(repo)
    return (f"Tests run: {totals['tests']}, Failures: {totals['failures']}, "
            f"Errors: {totals['errors']}, Skipped: {totals['skipped']}")
