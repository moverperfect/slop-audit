"""Runtime harness for L1.19 / L1.20 on Java repositories, Maven and Gradle both - the
counterpart to pytest_trace, rust_trace and go_trace. It actually executes the target
project's own test suite (untrusted code, in a new process group with a hard timeout, exactly
like the other paths) rather than reporting n/a.

Which build runs a repository, where that build sits, and what its own build files say lives
next door in `java_build`, which this module reads and never writes.

- **L1.19 decision-space coverage**: branch coverage from JaCoCo, which this harness supplies
  rather than requiring the target to ship it. The project's own `test` goal or task runs with
  JaCoCo's agent attached from outside the build, and the report is produced afterwards by
  JaCoCo's own command-line tool over the compiled classes: one report per compiled-class
  directory, because the tool refuses to put two classes with the same name in one report and
  writes nothing at all when it meets them. The report-level `<counter type="BRANCH">` gives
  each directory's covered and missed branches, their sums are the project totals, and
  `covered / (covered + missed)` is the decision-space fraction. JaCoCo measures real
  branches, so this is the direct analogue of coverage.py's branch totals, and the details
  string says so and names the JaCoCo version.
- **L1.20 test determinism**: the project's own test task run five times in a randomized
  order, counting the runs where the whole suite passes. Maven gets its order from Surefire's
  `runOrder=random`, which shuffles the classes for any provider. Gradle has no equivalent, so
  its order comes from JUnit Jupiter's class and method orderers, set on every Test task from
  the init script; a Gradle project whose test tasks run on another engine is refused rather
  than reported, because five runs of one order are not five randomized orders. Whether a run
  executed any tests, and how many failed, is read from the XML the build writes for machines,
  never from the console, because `-q` suppresses the console summary.

Directory-insensitive by construction: Maven is invoked with `cwd=repo`, and the project's
own wrapper `./mvnw` (which pins the Maven version) is preferred over a system `mvn`, so the
project's build selects the toolchain whatever launched the analyzer. The JDK the build will
actually use ($JAVA_HOME/bin/java when that is set, since both mvn and gradlew prefer it, and
the PATH java otherwise) is named in every measured result. Following the shared discipline, each
path returns an explicit *not measured* reason rather than a guessed number, and runs the
project's (untrusted) tests in a new process group with a hard timeout.

`runtime_override` is accepted for a uniform harness signature and ignored: the project's own
build selects the runtime.

What this harness overrides, and what it leaves alone. It supplies JaCoCo, it turns off a
JaCoCo the project ships so two agents do not fight over one JVM, and it passes Maven's three
test-skip properties as false so a build that switches its own suite off still runs it. All of
that is command line and init script. Nothing writes to the repository, no dependency is added,
no failing test is skipped, and every failure the suite has is read from the reports and
published. A project whose own plugin configuration skips its tests cannot be measured without
editing it, so it is refused with that named as the reason.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from pathlib import Path
from typing import Literal, TypedDict

from l1_analyzer import disclosure, incomplete, supplied, toolchain
from l1_analyzer.boundary import boundary

# Re-exported, in the `as` spelling that says so. The build table and the command that drives
# it moved to `java_build` when this file crossed the god-file line, and callers that read
# them off this module still read them off this module.
from l1_analyzer.java_build import _SYSTEMS as _SYSTEMS
from l1_analyzer.java_build import (
    JavaBuild,
    JavaBuilds,
    _builds,
    _footnotes,
    _measured_variants,
    _production_classes,
    _read_if_written,
    _tests_switched_off_note,
)
from l1_analyzer.java_build import _build_at as _build_at
from l1_analyzer.java_build import _command as _command
from l1_analyzer.pytest_trace import (
    L1Result,
    _na,
    _run_untrusted,
    coverage_verdict,
    determinism_tally,
    panel_seeds,
    resolve_via_shim,
)

# Surefire's per-run summary, e.g. "Tests run: 12, Failures: 0, Errors: 0, Skipped: 0".
_SUREFIRE = re.compile(r"(Tests run: \d+[^\n]*)")
# The two counts in that line that mean a test failed. Skipped is not a failure and Tests run
# is the denominator.
_FAILED = re.compile(r"(?:Failures|Errors): (\d+)")


@boundary
def _pin_jdk(repo: Path, timeout_seconds: float) -> tuple[dict[str, str], str]:
    """(env, provenance): pin the JDK via a version manager (jenv/asdf/mise which java) when
    one resolves it for this repo, setting JAVA_HOME so Maven uses it rather than letting a
    homebrew java ahead of the shim on PATH silently win. Empty env and no provenance suffix
    when none resolves (the ambient java is used)."""
    java_path, note = resolve_via_shim(repo, "java", timeout_seconds)
    if java_path is None:
        return {}, ""
    bindir = Path(java_path).parent
    return {"JAVA_HOME": str(bindir.parent),
            "PATH": str(bindir) + os.pathsep + os.environ.get("PATH", "")}, f", {note}"


# Where Gradle keeps what it downloads, as the launching environment named it.
#
# `l1_analyzer.environment` hands a child GOCACHE, GOMODCACHE, CARGO_HOME, NUGET_PACKAGES,
# GEM_HOME and MAVEN_OPTS for exactly this reason, and has no entry for Gradle's. So a Gradle
# build this harness starts ignored GRADLE_USER_HOME and wrote to $HOME/.gradle instead. On
# the research host on 2026-11-11 that was 17 GB on a root filesystem at 92 per cent, while
# the volume the run had been told to use had 155 GB free; a full root filesystem stops the
# machine and not just the run. Maven's downloads landed where they were told because
# MAVEN_OPTS is on the list.
#
# Handed over here as the caller's deliberate word, which is what `child_environment` says
# `extra` is for, until the name sits on the allowlist beside the five above. The value is
# read from this process's environment and never invented: a harness that wrote a cache path
# of its own would move another project's downloads.
_CACHES = ("GRADLE_USER_HOME",)


def _caches() -> dict[str, str]:
    """The cache locations this machine named, or nothing when it named none."""
    return {name: os.environ[name] for name in _CACHES if name in os.environ}


def _java_program(env: dict[str, str]) -> str:
    """The `java` the BUILD will run under, which is not always the one on PATH.

    Both `mvn` and `gradlew` prefer $JAVA_HOME/bin/java and fall back to PATH, so a caller
    that sets JAVA_HOME for one repository and leaves PATH alone gets a build on one JDK and,
    until 2026-11-11, a result naming another. Measured that day on alibaba/Sentinel with
    JAVA_HOME pointing at 17 and java 21 first on PATH: Maven built under 17 and the details
    line said "ran under openjdk version 21.0.13". The panel driver pins a JDK per repository
    exactly that way, so every Java row it produced could name the wrong runtime.

    The variable is read from the environment handed to the run, then from this process's own,
    because `child_environment` passes JAVA_HOME through to the child and the child therefore
    sees ours when the caller named none."""
    home = env.get("JAVA_HOME") or os.environ.get("JAVA_HOME")
    return str(Path(home) / "bin" / "java") if home else "java"


def _jdk(repo: Path, timeout_seconds: float, env: dict) -> str:
    """The JDK that runs the build, named so every measured result says which runtime measured
    it. `java -version` prints to stderr, so read it from there."""
    probe = _run_untrusted([_java_program(env), "-version"], cwd=repo, env=env,
                           timeout_seconds=min(timeout_seconds, 30))
    return toolchain.named(probe.stderr, probe.returncode, unknown="an unknown JDK")


# JaCoCo, supplied by this harness rather than asked of the target.
#
# The first attempt named the plugin goals on the Maven command line
# (`org.jacoco:jacoco-maven-plugin:VERSION:prepare-agent test`), which works on a project that
# leaves Surefire's `argLine` alone and silently measures nothing on a project that does not.
# `prepare-agent` only sets the `argLine` PROPERTY, and a pom that writes `<argLine>` in its
# Surefire configuration overrides the property, so the agent never attaches and no exec file
# is written. google/guice does exactly that, and the run reported "no coverage" about a
# project whose tests all passed. Proved on 2026-11-07 against a Maven project that sets
# argLine the same way: plugin goals wrote no exec file, the agent below wrote one.
#
# So the agent is attached through JAVA_TOOL_OPTIONS, which every JVM reads at startup and no
# build file can override, and the report is produced afterwards by JaCoCo's own command-line
# tool against the compiled classes. Neither step asks the project's build to cooperate, which
# is the whole point: waiting for a target to ship a coverage plugin measures which teams
# configure coverage, not which decisions their tests reach.
#
# The version is pinned because an instrument whose version moves between repositories is not
# one instrument. 0.8.16 is the release Maven Central listed on 2026-11-07, and every measured
# result names it.
_JACOCO_VERSION = "0.8.16"
_CENTRAL = "https://repo1.maven.org/maven2/org/jacoco/"
# Read from Maven Central's own .sha1 sidecars on 2026-11-07. Pinned here rather than fetched
# beside the jar, because a digest from the same server proves only that the server agrees
# with itself. See l1_analyzer.supplied for why all three pins exist.
_JACOCO_JARS = {
    "agent": (f"org.jacoco.agent/{_JACOCO_VERSION}/org.jacoco.agent-{_JACOCO_VERSION}-runtime.jar",
              "4325ec32eef129534b61041814d25ec88e3023ce"),
    "cli": (f"org.jacoco.cli/{_JACOCO_VERSION}/org.jacoco.cli-{_JACOCO_VERSION}-nodeps.jar",
            "00718402b9bf534b3c8dceb66408b3c568907e64"),
}


def _jacoco_jar(kind: Literal["agent", "cli"]) -> Path | str:
    """The path to one of JaCoCo's two jars, fetched once onto this machine, or the reason
    there is none. The caller must handle the reason: a missing jar means no coverage for any
    Java repository, and reporting that as a project's own failure would blame 75 projects for
    one machine's missing download."""
    tail, digest = _JACOCO_JARS[kind]
    into = supplied.cache_dir("jacoco", _JACOCO_VERSION) / Path(tail).name
    return supplied.fetched(_CENTRAL + tail, into, digest, "sha1")



def _line_totals(xml_text: str) -> tuple[int, int] | None:
    """(covered, missed) LINES from JaCoCo's report-level LINE counter, or None when absent.

    The same read as the BRANCH counter below, against the other counter type. Criterion 6
    compares decision-space coverage with line coverage, so the run carries both rather than
    needing a second pass over 300 repositories to add one number.
    """
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    for counter in root.findall("counter"):
        if counter.get("type") == "LINE":
            covered, missed = counter.get("covered"), counter.get("missed")
            if covered is None or missed is None:
                return None
            return int(covered), int(missed)
    return None

def _summed(reports: list[str]) -> tuple[tuple[int, int], tuple[int, int] | None]:
    """((covered, missed) branches, (covered, total) lines) added up over one report per
    compiled-class directory. The line pair is None when no report carried a LINE counter.

    Added up because the reports are per directory, and they are per directory because
    JaCoCo's report tool refuses to put two classes with the same name in one report. It dies
    with "Can't add different class with same name" and writes nothing at all, so a project
    that ships one class from two modules gets no number for any of its code.
    baomidou/mybatis-plus does exactly that: its jsqlparser-4.9 and jsqlparser-5.0 modules each
    compile their own `DataChangeRecorderInnerInterceptor$OperationResult`, and on 2026-11-11
    its suite passed, 19 execution data files were written, and the report tool exited 1.

    The sum is the same number one report would have given, because each class sits in exactly
    one directory and JaCoCo's counters are counts. A class compiled twice is counted twice,
    which is what a project that ships it twice has."""
    branches = [0, 0]
    lines = [0, 0]
    counted_lines = False
    for report in reports:
        covered, missed = _branch_totals(report)
        branches = [branches[0] + covered, branches[1] + missed]
        pair = _line_totals(report)
        if pair is not None:
            counted_lines = True
            lines = [lines[0] + pair[0], lines[1] + pair[1]]
    return ((branches[0], branches[1]),
            (lines[0], lines[0] + lines[1]) if counted_lines else None)


def _branch_totals(xml_text: str) -> tuple[int, int]:
    """(covered, missed) branches from JaCoCo's report-level BRANCH counter - the grand total
    across every package, so there is no per-level double counting. (0, 0) when the report
    carries no BRANCH counter (a project with no branches to cover)."""
    root = ET.fromstring(xml_text)
    for counter in root.findall("counter"):
        if counter.get("type") == "BRANCH":
            covered, missed = counter.get("covered"), counter.get("missed")
            if covered is None or missed is None:
                # Both are required attributes of a JaCoCo counter element. One missing is a
                # malformed report, and defaulting it to zero would grade the project 0%
                # covered rather than saying the report could not be read.
                raise incomplete.refuse(
                    "L1.19 decision-space coverage",
                    "the JaCoCo BRANCH counter is missing its covered or missed attribute")
            return int(covered), int(missed)
    return 0, 0


def _coverage_verdict(branches: tuple[int, int] | None, returncode: int, jdk: str,
                      timeout_seconds: float, said: str,
                      lines: tuple[int, int] | None, a_test_ran: bool | None) -> L1Result:
    """L1.19 from a finished build and what the coverage report carried. No I/O, so it can be
    asserted as a value.

    `branches` is JaCoCo's (covered, missed) pair, or None when nothing was recorded at all.
    Absence is a case here rather than a pair of zeroes because the two say different things:
    nothing recorded means the suite never ran a line of the project's code, while a report of
    (0, 0) means the agent ran and found nothing with a branch in it. Both are n/a, and each
    names its own reason.

    The decision itself lives in pytest_trace, written once for every language whose tool
    hands back a covered-and-total pair. What stays here is Java's arithmetic, JaCoCo counts
    covered and MISSED so the total is their sum, and Java's sentences."""
    covered, total = (None, None) if branches is None else (branches[0], sum(branches))
    return coverage_verdict(
        covered=covered, total=total, returncode=returncode,
        timeout_seconds=timeout_seconds,
        no_report=f"the suite executed none of this project's compiled classes under the "
                  f"JaCoCo {_JACOCO_VERSION} agent, so it did not compile or ran no tests",
        nothing_to_cover="no enumerable decision branches found "
                         "(JaCoCo reported zero BRANCH counters)",
        how=f"JaCoCo {_JACOCO_VERSION} BRANCH counters, agent attached by this harness",
        toolchain=jdk, said=said, lines=lines, a_test_ran=a_test_ran)


def _nothing_recorded(returncode: int, jdk: str, timeout_seconds: float, said: str) -> L1Result:
    """L1.19 when the agent recorded no execution data at all: the suite never ran a line of
    this project's code. The build's own diagnosis goes out with it.

    One function, for the one case, because it used to be two calls on `_coverage_verdict`.
    When that verdict grew its `lines` argument on 2026-11-10, one call was updated and the
    other was not. The stale one raised TypeError, the panel driver caught it and wrote the
    exception where the reason goes, and seven Java rows - glide, langchain4j, ghidra,
    grpc-java, neo4j, metersphere and Android-Universal-Image-Loader - said coverage was not
    measured and said nothing else. The second call site is gone: a report tool that read
    full execution data and wrote nothing is a different event and `_no_report_written` says
    so in its own words.

    There are no line counts to pass, because there is no report to read them from. That is
    this case, not an omission: a caller that HAS a report calls the verdict directly."""
    return _coverage_verdict(None, returncode, jdk, timeout_seconds, said, None, None)


class JavaTools(TypedDict):
    """A resolved Java toolchain: the builds to run, the environment that pins the JDK,
    and the JDK's name with its provenance for the details line.

    The builds are plural because a repository is not always one project; see
    `java_build._builds`. The JDK is one, resolved at the first build's folder, because a
    version manager answers per directory and a repository's own projects sit side by side
    under one answer."""
    found: JavaBuilds
    env: dict[str, str]
    jdk: str


class Refused(TypedDict):
    """No toolchain, and the result the indicator returns instead."""
    ok: Literal[False]
    refusal: L1Result


class Resolved(TypedDict):
    """A toolchain, and nothing to refuse."""
    ok: Literal[True]
    tools: JavaTools


def _toolchain(repo: Path, timeout_seconds: float) -> Refused | Resolved:
    """Either a refusal or a usable toolchain, never a half-resolved one.

    It returned the pair `(refusal, tools)` with this docstring promising exactly one of
    them was None. The type permitted (None, None) and (a refusal, a toolchain) equally, and
    nothing enforced the promise. Both indicators then indexed `tools` on the line after the
    refusal check, so the promise was the only thing between them and a stack trace.

    Tagged instead. `ok` says which case it is, the other half is absent rather than None,
    and reading it is a KeyError at the line that read it.

    Both L1.19 and L1.20 carried these six lines. Two copies is two sets of preconditions
    that can drift: one indicator could learn a new one and the other keep running without
    it, and the panel would then report n/a for coverage and a number for determinism on a
    repo where neither could be measured."""
    found = _builds(repo)
    if isinstance(found, str):
        return {"ok": False, "refusal": _na(found)}
    # Asked where the build runs rather than at the repository root, because a version
    # manager answers per directory and the file it answers from sits beside the build.
    first = found["builds"][0]["root"]
    env, prov = _pin_jdk(first, timeout_seconds)
    return {"ok": True,
            "tools": {"found": found, "env": {**_caches(), **env},
                      "jdk": _jdk(first, timeout_seconds, env) + prov}}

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
# `_RAN` is written when a Test task starts, and it is what a reading is taken from.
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
_RAN = "ran"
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
def probe = new File('{probe}')
allprojects {{ project ->
  def done = false
  def carry = {{
    if (done) {{ return }}
    done = true
    project.apply plugin: 'jacoco'
    project.jacoco {{ toolVersion = '{_JACOCO_VERSION}' }}
    def attach = {{ task ->
        if (randomize) {{
            task.systemProperty('junit.jupiter.testclass.order.default',
                                'org.junit.jupiter.api.ClassOrderer$Random')
            task.systemProperty('junit.jupiter.testmethod.order.default',
                                'org.junit.jupiter.api.MethodOrderer$Random')
        }}
        task.doFirst {{ started ->
            def engine = started.classpath.find {{ it.name.contains('junit-jupiter-engine') }}
            probe.append('{_RAN}\\t' + started.path + '\\t'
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


def _recorded(holder: Path, kind: str) -> list[str]:
    """The lines of one kind the init script wrote, with the kind stripped off the front.

    One reader for both kinds, because they are one file written at two moments of the build
    and two readers would be two places to forget which prefix belongs to which."""
    text = _read_if_written(holder / _PROBE) or ""
    return sorted({line.split("\t", 1)[1] for line in text.splitlines()
                   if "\t" in line and line.split("\t", 1)[0] == kind})


def _test_tasks_that_ran(holder: Path) -> list[str]:
    """Every Gradle Test task that started during the run, one line each, as the init script
    recorded it. Empty for a Maven build, which gets no init script, and for a Gradle build
    where no test task ran."""
    return _recorded(holder, _RAN)


def _test_tasks_declared(holder: Path) -> list[str]:
    """Every Gradle Test task THIS INVOCATION ASKED FOR, by path, read off the task graph.

    Not every Test task the build has, which is a larger set a reading must not be judged
    against; see `_DECLARED`. Empty for a Maven build and for a Gradle build that never got
    as far as a ready task graph."""
    return _recorded(holder, _DECLARED)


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


def _test_tasks_missing(holder: Path, ran: list[str], root: Path) -> str:
    """Which of this build's Test tasks could not run, named, or the empty string when none
    was in that position.

    A task is counted only when its module compiled test classes and the task still never
    started. A module with no tests is left out: see `_module_has_tests`.

    Silent when nothing was declared, because a build that did not reach `projectsEvaluated`
    has told us nothing to compare against, and reading that silence as "every task ran" is
    the reading this exists to stop."""
    declared = _test_tasks_declared(holder)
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


def _order_not_randomized(build: JavaBuild, holder: Path) -> str:
    """Why this run's test order was NOT randomized, or the empty string when it was.

    Asked after the first run rather than before it, because the answer comes from what the
    build did and there is no way to read that without starting the build.

    Empty whenever the row names nothing a task must show, which is Maven: Surefire shuffles
    the classes before it hands them to a provider, so the order is random whatever engine
    runs them. Empty too when no test task ran at all, because a suite that did not run is a
    different refusal and the tally already writes it."""
    required = build["how"]["engine_required"]
    ran = _test_tasks_that_ran(holder)
    if required is None or not ran:
        return ""
    if any(all(word in line for word in required) for line in ran):
        return ""
    shown = "; ".join(line.replace("\t", " ") for line in ran[:3])
    if len(ran) > 3:
        shown += f" and {len(ran) - 3} more"
    # A record with tasks missing from it is this harness failing to measure, and it is told
    # apart from their build before anything is said about their engine. Read `_RAN` and
    # `_DECLARED` for the reading that went out the other way round.
    missing = _test_tasks_missing(holder, ran, build["root"])
    if missing:
        return ("this build has test tasks that never started, so which engine the project "
                "runs on could not be read and five randomized runs could not be compared; "
                f"this is a measurement this harness did not complete ({missing}; of the "
                f"ones that did run: {shown})")
    return ("no Gradle test task in this project runs on JUnit Jupiter, and Jupiter's class "
            "and method orderers are the only test order this harness can randomize under "
            "Gradle, so five runs would be five runs of one order; randomizing theirs would "
            f"mean editing their build ({shown})")


def _randomized_share(build: JavaBuild, holder: Path) -> str:
    """How many of this build's test tasks the randomization actually reached, when that is
    fewer than all of them. Empty for Maven, and empty when it reached every one.

    One test task on Jupiter is enough for the reading to be a reading, and it is not enough
    for the row to say the whole suite was shuffled. A project part way through a migration
    runs its Jupiter tests in a random order and its JUnit 4 tests in the order Gradle's
    class scan gave, and a reader comparing it with a wholly-Jupiter project has to be able
    to see that."""
    required = build["how"]["engine_required"]
    ran = _test_tasks_that_ran(holder)
    if required is None or not ran:
        return ""
    reached = [line for line in ran if all(word in line for word in required)]
    if len(reached) == len(ran):
        return ""
    return f", which reached {len(reached)} of this build's {len(ran)} test tasks"


def _no_test_task_note(build: JavaBuild, holder: Path) -> str:
    """What to add to a refusal when no task of type Test ran in the project's Gradle build.
    Empty for Maven, which writes no record, and empty when one did.

    A Gradle project whose build has no test task and one whose tests ran and covered nothing
    both reach `_nothing_recorded`, and they send a reader to two different places."""
    if not build["how"]["init_script"] or _test_tasks_that_ran(holder):
        return ""
    return "; no task of type Test ran in this project's Gradle build"

def _test_command(build: JavaBuild, holder: Path, randomize: bool) -> list[str]:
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


def _agent_env(build: JavaBuild, agent: Path, data: Path) -> dict[str, str]:
    """What the build process gets beyond the pinned JDK.

    Only Maven, and the row says so. Maven forks its test JVMs from Surefire and they read
    JAVA_TOOL_OPTIONS at startup, which no pom can override. Setting it for a Gradle build
    attaches the agent to Gradle's own launcher and not to the workers that run the tests,
    which reported 0.3 percent on a project whose real coverage is 83.9."""
    if not build["how"]["agent_from_environment"]:
        return {}
    # append=true because Surefire forks one JVM per module and all of them write here.
    return {"JAVA_TOOL_OPTIONS": f"-javaagent:{agent}=destfile={data},append=true"}


@boundary
def _exec_files(build: JavaBuild, repo: Path, data: Path) -> list[Path]:
    """Every execution-data file the run produced, empty ones left out.

    Where they land comes from the row. Maven writes the one file the agent was pointed at,
    and Gradle's plugin writes one per Test task inside the project."""
    patterns = build["how"]["exec_glob"]
    if patterns is None:
        return [data] if data.exists() and data.stat().st_size > 0 else []
    return sorted({p for pattern in patterns for p in repo.rglob(pattern)
                   if p.stat().st_size > 0})


def _report_command(java: str, cli: Path, data: list[Path], classes: list[Path],
                    out: Path) -> list[str]:
    """JaCoCo's own command-line tool, rather than either build system's report task, so the
    arithmetic behind every published number is the same code for every repository. It needs
    the execution data and the compiled classes and nothing else.

    `java` is named by the caller, from `_java_program`, so the report runs under the JDK that
    ran the suite. A JVM cannot read a class file newer than itself, so a report run under an
    older java than the build used reports "unsupported class file major version" and nothing
    else, about a project that compiled and tested cleanly."""
    command = [java, "-jar", str(cli), "report"] + [str(p) for p in data] + ["--xml", str(out)]
    for directory in classes:
        command += ["--classfiles", str(directory)]
    return command


# What a Java build prints after it has already said what went wrong. Maven ends every failed
# build with four lines of advice and a resume hint, and Gradle with a scan advertisement and a
# timing, so the last lines of either are the lines that carry no information. They were the
# lines every refusal quoted: xuxueli/xxl-job's read "[ERROR] After correcting the problems,
# you can resume the build with the command | [ERROR] mvn <args> -rf :xxl-job-core", where the
# cause, eight lines higher, was a JUnit 6.0.3/6.1.3 version conflict that stops Surefire
# forking at all.
_ADVICE = ("After correcting the problems", "resume the build with the command", "-rf :",
           "[Help 1]", "To see the full stack trace", "Re-run Maven using",
           "For more information about the errors", "Run with --scan", "Get more help at",
           "BUILD FAILED in", "BUILD SUCCESSFUL in", "Deprecated Gradle features",
           "https://docs.gradle.org")
# What a line looks like when it does carry the diagnosis.
_DIAGNOSIS = ("ERROR", "error:", "What went wrong", "Caused by", "FAILURE", "FAILED",
              "Exception", "Cannot", "cannot find")
# Maven prints bare `[ERROR]` lines as spacing around the real ones. They match the words
# above and say nothing, so a line also has to carry a word of its own.
_A_WORD = re.compile(r"[A-Za-z]{3}")
# A line from the project's OWN logging rather than from the build tool. alibaba/canal's suite
# prints Spring's DEBUG log, and one of those lines carries `testException = [null]`, which
# matches the word `Exception` above. So the refusal for a project whose tests wrote no report
# quoted a Spring context dump as the reason, measured 2026-11-11. A log line at DEBUG or
# TRACE is never a build tool's diagnosis.
_CHATTER = ("DEBUG", "TRACE")
# Gradle's own heading over the cause, which is where Gradle puts it.
_WENT_WRONG = "What went wrong"


def _said(stdout: str, stderr: str) -> str:
    """What the build said that a reader can act on: its first three lines of diagnosis, or
    its last lines when it printed no diagnosis this reader recognises.

    First rather than last, which is the opposite of the shared reader and the reason this one
    exists. Maven and Gradle both print the cause and then bury it under advice, so the tail of
    a failed Java build is always the same sentences about resuming it.

    Gradle is read by position and Maven by content, because that is how each one writes. A
    Gradle failure puts its cause under a `* What went wrong:` heading and nothing else there,
    and the cause itself can be a sentence with no error word in it at all: bumptech/glide's
    is "SDK location not found. Define a valid SDK location with an ANDROID_HOME environment
    variable", which no keyword would have caught. Maven labels every line it means `[ERROR]`
    and has no heading.

    Every line goes through `disclosure.tail` rather than being cleaned here, so the colour
    codes come off and the length is capped in the one place that owns those rules."""
    for text in (stdout, stderr):
        lines = [disclosure.tail(line, "") for line in (text or "").splitlines()]
        chosen = _under_the_heading(lines) or _labelled(lines)
        if chosen:
            return disclosure.tail("\n".join(chosen), "")
    return disclosure.tail(stdout, stderr)


def _under_the_heading(lines: list[str]) -> list[str]:
    """The lines Gradle writes under `* What went wrong:`, up to three, stopping at the blank
    line or the next `*` heading that ends the section. Empty when there is no such heading."""
    for index, line in enumerate(lines):
        if _WENT_WRONG not in line:
            continue
        said = []
        for following in lines[index + 1:]:
            if not following or following.startswith("* "):
                break
            said.append(following)
            if len(said) == 3:
                break
        return said
    return []


def _labelled(lines: list[str]) -> list[str]:
    """The first three lines Maven labelled as an error and that carry a word of their own."""
    said = []
    for line in lines:
        if not any(word in line for word in _DIAGNOSIS):
            continue
        if any(word in line for word in _ADVICE + _CHATTER):
            continue
        if not _A_WORD.search(line.replace("ERROR", "")):
            continue
        said.append(line)
        if len(said) == 3:
            break
    return said


def _no_report_written(data: list[Path], classes: list[Path],
                       reported: subprocess.CompletedProcess[str], suite: int) -> str:
    """Why there is no number when the suite ran and JaCoCo's report tool still wrote nothing.

    Our tool and not their project, and the sentence says so. It used to carry the same words
    as an empty exec file - "the suite executed none of this project's compiled classes" - so
    two causes that send a reader to two different places read identically on the row, and
    alibaba/Sentinel and baomidou/mybatis-plus could not be told apart in the Paper A panel
    without re-running both. The counts are here because they are what a reader would ask for
    first, and `reported` is the first directory that refused."""
    said = _said(reported.stdout, reported.stderr)
    return (f"JaCoCo's report tool wrote no report for any of the {len(classes)} "
            f"compiled-class directory(ies) from {len(data)} execution data file(s); it "
            f"exited {reported.returncode} on the first and the suite exited {suite}"
            + (f": {said}" if said else ""))


# What `_run_untrusted` returns for a run it had to end at the deadline.
_TIMED_OUT = 124


def _reached_nothing(ran: list[Ran], branches: tuple[int, int]) -> str:
    """Why a share of zero is not a verdict, when every test that ran also failed. Empty
    otherwise, including for a suite that passes and genuinely covers nothing.

    Zero covered branches out of thousands, from a suite whose tests all failed, is a suite
    that never reached the code: the figure measures whatever stopped the tests, and what
    stopped them is often ours. nostra13/Android-Universal-Image-Loader proved it on
    2026-11-12. It pins org.robolectric:robolectric:3.0-rc3, a 2015 release candidate, and
    under the JDK 11 this harness chose all 7 of its tests died in
    `ExceptionInInitializerError` at `android.os.Build$VERSION`, giving 0 of 2628 branches and
    a published band of Slop. Under JDK 8 the same 7 tests pass. The install had accepted
    JDK 11 because the test sources COMPILE under it, and compiling is not running.

    So there is no figure, only this reason. The row used to keep the 0.0 and withhold its
    band, and that left `run_panel.ratio` holding a number it had to decide about with nothing
    but the withheld band to go on. A value means a publishable number; this is not one.

    Detecting this is not the same as preventing it: the install would have to run tests to
    choose a JDK by whether they pass, which is the measurement's own job."""
    covered, total = branches[0], sum(branches)
    if covered or not total:
        return ""
    failed = [one for one in ran if one["a_test_ran"] and one["tests_failed"]]
    if not failed or len(failed) != len([one for one in ran if one["a_test_ran"]]):
        return ""
    return (f"every test that ran also failed, and they reached none of the {total} branches, "
            "so this is a suite that did not execute the code rather than tests that cover "
            "nothing")


def _nothing_was_watching(ran: list[Ran], branches: tuple[int, int],
                          lines: tuple[int, int] | None) -> str:
    """Why a zero from a suite that PASSED is not a reading about the project. Empty otherwise.

    nostra13/Android-Universal-Image-Loader, measured 2026-11-12: under JDK 8 its tests run
    and pass, and JaCoCo recorded 0 of 2628 branches and 0 of 6850 lines. A suite that passes
    cannot have executed no line of the project it tests, so the zero belongs to the agent and
    not to their tests. That project pins org.robolectric:robolectric:3.0-rc3, which loads the
    classes under test through its own instrumenting classloader, and the report then counts
    the classes that ran as classes that never ran.

    Kept apart from `_reached_nothing`, which is the case where every test that ran also
    failed. Both refuse, and they differ in what to do next: that one is worth another JDK,
    and this one is not, because the tests already pass. Either way 0.0 per cent would read as
    a project whose tests reach none of their own code, and the harness measured nothing.

    A report with no LINE counter at all cannot carry this argument, so it is left alone and
    its figure goes out. `_summed` says that is a report JaCoCo wrote without line data, and
    this harness has not met one."""
    if lines is None:
        return ""
    if branches[0] or lines[0] or not sum(branches):
        return ""
    ran_tests = [one for one in ran if one["a_test_ran"]]
    if not ran_tests or any(one["tests_failed"] for one in ran_tests):
        return ""
    return (f"the suite passed and the agent recorded none of the {sum(branches)} branches "
            f"and none of the {lines[1]} lines, so nothing was watching the tests that "
            "ran: a passing suite cannot execute no line of the code it tests, and a "
            "classloader of the project's own (Robolectric is the case this harness has met) "
            "redefines the classes the report was built from")


def _timed_out_builds(ran: list[Ran], timeout_seconds: float) -> str:
    """Which of this repository's builds the clock stopped, named, with the bound they were
    each given. Empty when none did.

    Named because the bound is PER BUILD and a repository can ship many, so "the suite timed
    out" says nothing about which suite. ityouknow/spring-boot-examples ships sixteen separate
    builds, one of which is a Spring Boot aggregator over about thirty modules, and the row
    said only "test suite timed out before coverage could be measured. It was allowed 3600s"
    about a repository where fifteen builds had finished. Measured 2026-11-12."""
    late = [one["root"].name for one in ran if one["returncode"] == _TIMED_OUT]
    if not late:
        return ""
    shown = ", ".join(late[:3]) + (f" and {len(late) - 3} more" if len(late) > 3 else "")
    return (f"{len(late)} of this repository's {len(ran)} builds was stopped by the clock, "
            f"each allowed {timeout_seconds:.0f}s of its own: {shown}")


def _one_code(codes: list[int]) -> int:
    """The exit code a reader would act on, out of one per build the repository ships.

    A timeout wins over an ordinary failure and an ordinary failure over success. One build
    that could not finish in the time allowed means the repository was not measured, and a
    repository whose last build passes still has the earlier one's failure. A single build
    returns its own code, which is every repository but the collections."""
    if _TIMED_OUT in codes:
        return _TIMED_OUT
    return next((code for code in codes if code != 0), 0)


class Ran(TypedDict):
    """What one build's suite run left behind: where it ran, the execution data it wrote, the
    compiled classes that data should be reported over, what the build said, its exit code,
    and whether a test actually executed.

    One record per build, because a repository can ship several and each writes its own
    execution data into its own tree. Both facts a verdict needs are read here, once, from the
    build that produced them: an earlier version asked `_ran_tests` twice, once against the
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


# What a build tool says when it cannot read the class files of the JDK it was handed. Gradle
# compiles our init script with its own bundled Groovy, and a Groovy older than the JDK answers
# this and then runs no test at all.
_TOO_NEW = "Unsupported class file major version"


def _with_jdk(env: dict[str, str], home: str) -> dict[str, str]:
    """The same environment pointed at another JDK, its bin first so a wrapper finds it."""
    return {**env, "JAVA_HOME": home,
            "PATH": f"{home}/bin" + os.pathsep + env.get("PATH", os.environ.get("PATH", ""))}


def _refused_this_jdk(said: str) -> str:
    """Why a build could not run under the JDK it was handed, or empty for any other outcome.

    realm/realm-java, measured 2026-11-12: five of its seven separate Gradle builds answered
    "Could not open init generic class cache ... Unsupported class file major version 65" under
    JDK 21 and ran no test at all, while two of them compiled and ran under that same 21. The
    JDK belongs to the build and this harness was choosing one for the repository."""
    return (f"its build tool cannot read the class files of that JDK ({_TOO_NEW})"
            if _TOO_NEW in said else "")


def _stepped_down(root: Path, major: int, refused: str) -> str:
    """The row's sentence for a build measured under an older JDK than the rest."""
    return (f"{root.name} was measured under JDK {major}, because under the JDK this "
            f"repository was given {refused}")


def _run_under_a_jdk_it_accepts(command: list[str], root: Path, env: dict[str, str],
                                extra: dict[str, str], timeout_seconds: float
                                ) -> tuple[subprocess.CompletedProcess[str],
                                           dict[str, str], str]:
    """One build's command, under the newest JDK whose class files its build tool can read.

    Hands back the process, the environment that produced it, and a note for the row that is
    empty when the first JDK worked.

    PER BUILD AND NOT PER REPOSITORY, which is the whole of it. realm/realm-java's two builds
    that run under JDK 21 keep it while the five that cannot step back, and a repository-wide
    retry would have moved all seven: it would have fixed the five and could have broken the
    two. The install already finds a working JDK for each build and keeps one of them.

    Reactive rather than a probe, for the reason the dex2jar probe teaches: learning this needs
    the build tool run, which is what the measurement does anyway, and it costs nothing on a
    build whose first JDK works."""
    run = _run_untrusted(command, cwd=root, env={**env, **extra},
                         timeout_seconds=timeout_seconds)
    refused = _refused_this_jdk(_said(run.stdout, run.stderr))
    if not refused:
        return run, env, ""
    for major, home in _older_jdks(env):
        under = _with_jdk(env, home)
        again = _run_untrusted(command, cwd=root, env={**under, **extra},
                               timeout_seconds=timeout_seconds)
        if not _refused_this_jdk(_said(again.stdout, again.stderr)):
            return again, under, _stepped_down(root, major, refused)
    return run, env, ""


def _run_the_suite(build: JavaBuild, holder: Path, agent: Path, env: dict[str, str],
                   timeout_seconds: float) -> Ran:
    """Run one build's own test suite under JaCoCo's agent and say what it left behind.

    `holder` is this build's own scratch folder and not a shared one. The init script and the
    record of which Test tasks ran both live in it, so two builds sharing a holder would have
    the second read the first's test tasks and report them as its own."""
    root = build["root"]
    data = holder / "jacoco.exec"
    run, _under, stepped = _run_under_a_jdk_it_accepts(
        _test_command(build, holder, randomize=False), root, env,
        _agent_env(build, agent, data), timeout_seconds)
    produced = [] if run.returncode == _TIMED_OUT else _exec_files(build, root, data)
    evidence = _test_evidence(root, build)
    return {"root": root, "produced": produced,
            "classes": _production_classes(root, _measured_variants(produced)),
            "said": _said(run.stdout, run.stderr) + _no_test_task_note(build, holder),
            "returncode": run.returncode,
            "a_test_ran": _ran_tests(evidence),
            "tests_failed": _failing_tests(evidence),
            "stepped": stepped}


@boundary
def _scratch_for(base: Path, index: int) -> Path:
    """One build's own scratch folder below the run's, made on the way out."""
    holder = base / str(index)
    holder.mkdir(parents=True, exist_ok=True)
    return holder


def _partly_silent(ran: list[Ran]) -> str:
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


def _repository_budget() -> float:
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


def _over_budget(measured: int, skipped: list[str], budget: float) -> str:
    """What to say when the repository's budget stopped the rest of its builds. Empty when it
    did not, which is every repository that ships one build and most that ship several."""
    if not skipped:
        return ""
    shown = ", ".join(skipped[:3]) + (f" and {len(skipped) - 3} more" if len(skipped) > 3
                                      else "")
    return (f"{measured} of this repository's {measured + len(skipped)} builds were measured "
            f"before its {budget:.0f}s budget ran out, and these were not: {shown}")


class Measured(TypedDict):
    """One coverage attempt: what it would publish, and whether it hit the one case worth
    trying another JDK for.

    `reached_nothing` is a field and not a phrase in `result["details"]`, because the caller
    has to act on it and reading a decision back out of prose is how four separate defects
    went unnoticed today."""
    result: L1Result
    reached_nothing: bool


# Every other JDK this machine carries, by the name the driver exports for it.
# `run_panel.other_jdk_homes` sets JAVA_8_HOME, JAVA_17_HOME and the rest from the JDKs it
# found, and `environment.PASSED_THROUGH` carries those names into this process, so the list
# is already here and nothing has to glob for it a second time.
_OTHER_JDK = re.compile(r"^JAVA_(\d+)_HOME$")


def _older_jdks(env: dict[str, str]) -> list[tuple[int, str]]:
    """The JDKs on this machine older than the one in use, newest first.

    OLDER and not merely other. The driver tries the newest runtime a project's declared
    release permits and stops at the first that COMPILES, so a suite that then fails to
    execute wants something older rather than newer. nostra13/Android-Universal-Image-Loader
    compiled under 11 and its tests only run under 8.

    Read from this process's environment rather than from a glob, so the list of JDKs has one
    owner. Empty when the environment names none, which is every machine that has not been
    told about more than one."""
    home = env.get("JAVA_HOME") or os.environ.get("JAVA_HOME") or ""
    using = next((int(part) for part in re.findall(r"(\d+)", Path(home).name)
                  if 6 <= int(part) <= 30), None)
    found: list[tuple[int, str]] = []
    for name, where in os.environ.items():
        match = _OTHER_JDK.match(name)
        if match and Path(where, "bin", "java").is_file():
            major = int(match.group(1))
            if using is None or major < using:
                found.append((major, where))
    return sorted(found, reverse=True)


def decision_space_coverage(repo: Path, timeout_seconds: float, runtime_override: str | None) -> L1Result:
    """L1.19 for Java: branch coverage from JaCoCo, which this harness attaches itself rather
    than requiring the project to ship it, and reports with JaCoCo's own command-line tool,
    one report per compiled-class directory, added up. Works on Maven and on Gradle, over one
    build or over every build a repository ships. Bands match the spec: >90% Healthy, 60-90%
    Not Healthy, <60% Slop. `runtime_override` is accepted for a uniform harness signature and
    ignored: the project's build selects the runtime.

    MEASURED AGAIN UNDER AN OLDER JDK when the first attempt reached nothing. The trigger is
    the one pathological case `_reached_nothing` names: every test that ran also failed and
    not one branch was covered, which is a suite that never got to the code.

    This exists because a verdict is worse than a missing row, and that is what the weaker
    criterion produced here. nostra13/Android-Universal-Image-Loader pins
    org.robolectric:robolectric:3.0-rc3, a 2015 release candidate. Under the JDK 11 the
    install chose, all 7 of its tests died in `ExceptionInInitializerError` at
    `android.os.Build$VERSION`; the row published 0.0 per cent and a band of Slop, which is a
    false claim about somebody's code rather than a gap in ours. Under JDK 8 the same 7 tests
    pass. The install had accepted 11 because the test sources COMPILE under it, and compiling
    is not running.

    The retry is here and not in the install for the reason the dex2jar probe teaches: an
    install check earns its place only when it asks cheaply exactly what the measurement needs,
    and nothing but running the tests proves the tests run. So the only place that can react is
    the place that runs them. It costs nothing on a repository whose first JDK works, because
    the trigger never fires, and it is bounded by the JDKs this machine has."""
    answer = _toolchain(repo, timeout_seconds)
    if answer["ok"] is False:
        return answer["refusal"]
    tools = answer["tools"]
    agent, cli = _jacoco_jar("agent"), _jacoco_jar("cli")
    if isinstance(agent, str):
        return _na(agent)
    if isinstance(cli, str):
        return _na(cli)
    first = _measure_coverage(repo, tools["found"], tools["jdk"], tools["env"],
                              agent, cli, timeout_seconds)
    if not first["reached_nothing"]:
        return first["result"]
    older = _older_jdks(tools["env"])
    # A RETRY THAT CANNOT SEE ANOTHER JDK SAYS SO ON THE ROW. `_older_jdks` reads
    # JAVA_<major>_HOME from this process's environment, so on a machine where the driver
    # exported none it is empty and the retry quietly does not happen. The row then carries a
    # refusal that an older JDK might have answered, with nothing to say that the harness had
    # nowhere to go. A limit of ours never becomes a project's answer, and a silent absence is
    # the easiest kind to publish by accident.
    if not older:
        first["result"]["details"] += (
            "; no other JDK was offered to this process, so the measurement could not be "
            "tried under an older one")
    for major, home in older:
        env = _with_jdk(tools["env"], home)
        again = _measure_coverage(repo, tools["found"],
                                  _jdk(tools["found"]["builds"][0]["root"], timeout_seconds,
                                       env),
                                  env, agent, cli, timeout_seconds)
        if not again["reached_nothing"]:
            again["result"]["details"] += (
                f"; measured again under JDK {major}, because under {tools['jdk']} every test "
                "that ran also failed and reached no branch at all")
            return again["result"]
    return first["result"]


def _settled(result: L1Result) -> Measured:
    """A coverage attempt that answered, whatever it answered. Only the one pathological case
    `_reached_nothing` names is worth another JDK, and a refusal is not it: a suite that never
    ran, a build that wrote no classes, a report nobody could read are all the same under every
    runtime."""
    return {"result": result, "reached_nothing": False}


def _measure_coverage(repo: Path, found: JavaBuilds, jdk: str, env: dict[str, str],
                      agent: Path, cli: Path, timeout_seconds: float) -> Measured:
    """One coverage attempt under one JDK. See `decision_space_coverage` for why there can be
    more than one."""
    builds = found["builds"]
    with tempfile.TemporaryDirectory() as name:
        base = Path(name)
        holders = [_scratch_for(base, index) for index, _build in enumerate(builds)]
        # In the order `java_build._builds_below` returns, which is sorted by path. A
        # repository cut off by the budget has to be cut off at a reproducible place: a
        # partial reading that measures a different subset on every run is not a reading
        # anyone can compare. The first build always runs, whatever the clock says, because a
        # budget that measures nothing is a refusal wearing a reading's clothes.
        budget, started = _repository_budget(), time.monotonic()
        ran: list[Ran] = []
        skipped: list[str] = []
        for build, holder in zip(builds, holders, strict=True):
            if ran and time.monotonic() - started > budget:
                skipped.append(build["root"].name)
                continue
            ran.append(_run_the_suite(build, holder, agent, env, timeout_seconds))
        spent = _over_budget(len(ran), skipped, budget)
        # Read inside this block, because the record it reads lives in the scratch folders and
        # the block deletes them on the way out.
        absent = "; ".join(filter(None, (
            _test_tasks_missing(holder, _test_tasks_that_ran(holder), build["root"])
            for build, holder in zip(builds[:len(ran)], holders[:len(ran)], strict=True))))
        said = "; ".join(one["said"] for one in ran if one["said"])
        # The exit code a reader would act on: a timeout first, then the first ordinary
        # failure, then zero. A repository whose last build passes still has the earlier
        # one's failure, and one build that could not finish in the time allowed means the
        # repository was not measured, which is the same rule `_one_seed` applies to a seed.
        returncode = _one_code([one["returncode"] for one in ran])
        if not any(one["produced"] for one in ran):
            return _settled(_nothing_recorded(returncode, jdk, timeout_seconds, said))
        # A repository with SOME builds stopped by the clock still measured the rest, and the
        # shared verdict refuses outright on a timeout, which is right for a language whose
        # suite is one run. Here it would throw away fifteen builds' coverage because the
        # sixteenth was slow. The code handed over is the one a reader acts on among the
        # builds that FINISHED, and the clock is reported below with the bands withheld.
        late = _timed_out_builds(ran, timeout_seconds)
        if late:
            returncode = _one_code([one["returncode"] for one in ran
                                    if one["returncode"] != _TIMED_OUT])
        if not any(one["a_test_ran"] for one in ran):
            # The defect this catches, found on 2026-11-07 against elunez/eladmin: the agent
            # recorded 3493 branches off the compiled classes and nothing covered, and the
            # verdict published 0.0 per cent with "suite passed". L1.20 said in the same row
            # that the suite had run no tests at all. A zero reads as a project whose tests
            # reach nothing, and the truth was that no test ran, which is a fact about the
            # build rather than about their tests. The evidence is the one L1.20 already
            # reads: the per-test result files the build writes.
            return _settled(_na("the suite ran no tests, so the share it exercises is not a number "
                       f"(no test results under "
                       f"{' or '.join(builds[0]['how']['test_reports'])})"
                       f"{_tests_switched_off_note(repo)}"
                       f"{f': {said}' if said else ''}"))
        # Each directory is reported against its OWN build's execution data. Handing every
        # build's data to every directory would put two repositories' identically named
        # classes into one report, which is the failure `_summed` exists to avoid.
        over = [(one, directory) for one in ran for directory in one["classes"]]
        if not over:
            return _settled(_na("the build produced no compiled classes to report coverage over"))
        reports: list[str] = []
        refused: list[subprocess.CompletedProcess[str]] = []
        for index, (one, directory) in enumerate(over):
            out = base / f"jacoco-{index}.xml"
            attempt = _run_untrusted(
                _report_command(_java_program(env), cli, one["produced"],
                                [directory], out),
                cwd=one["root"], env=env, timeout_seconds=timeout_seconds)
            written = _read_if_written(out)
            if written is None:
                refused.append(attempt)
            else:
                reports.append(written)
    if not reports:
        return _settled(_na(_no_report_written(
            [p for one in ran for p in one["produced"]],
            [directory for _one, directory in over], refused[0], returncode)))
    try:
        branches, lines = _summed(reports)
    except ET.ParseError:
        return _settled(_na("JaCoCo report was unreadable"))
    # Before the verdict is built, because there is no number here to band. The footnotes go
    # with it: which builds were measured is as much a part of a refusal as of a reading.
    blind = _nothing_was_watching(ran, branches, lines)
    if blind:
        return _settled(_na(blind + _footnotes(repo, found)))
    verdict = _coverage_verdict(branches, returncode, jdk, timeout_seconds, said, lines,
                                any(one["a_test_ran"] for one in ran))
    verdict["details"] += _footnotes(repo, found)
    # Which builds ran under a different JDK from the rest, named, because a share added up
    # over builds measured under two runtimes has to say so.
    for one in ran:
        if one["stepped"]:
            verdict["details"] += f"; {one['stepped']}"
    # What the build said, on a row that HAS a number. The shared verdict appends the tool's
    # words to its two refusals and not to a measured reading, which is right for a language
    # whose suite either runs or does not. A Gradle build runs with --continue, so it exits
    # non-zero while skipping every task downstream of the failure, and the share it reports
    # is a share over the part that ran. bumptech/glide published 7.3 per cent with "suite
    # exit 1" and nothing else, while 21 of its 32 test tasks never started, measured
    # 2026-11-12: the exit code was the reason for the number and the row did not carry it.
    if returncode != 0 and said:
        verdict["details"] += f"; the build exited {returncode} saying: {said}"
    # A band over part of a suite is withheld here for the reason L1.20 withholds one: a
    # coverage figure taken while some test tasks never started is a LOWER BOUND on what the
    # project's tests reach, and banding it reads as a verdict on their tests.
    # nostra13/Android-Universal-Image-Loader measured 0 of 2628 branches on 2026-11-12 with
    # two of its four test tasks never started, and that banded Slop: a number that says the
    # tests reach nothing, about a suite half of which was never asked to run. The figure
    # still goes out, because it is the share that was reached and a repair pass needs it.
    # A repository some of whose builds ran no tests is the same case one level up, and it
    # reached a published band without this. realm/realm-java ships seven separate Gradle
    # builds; six of them ran no tests on 2026-11-12 and the seventh covered 0 of 54
    # branches, and the row banded that Slop: a verdict on a project measured over about one
    # per cent of itself. `_partly_silent` said so in prose beside the band, which is the
    # shape a reader scanning a column of bands never sees.
    silent = _partly_silent(ran)
    nothing = _reached_nothing(ran, branches)
    # A VALUE MEANS A PUBLISHABLE NUMBER, and a suite that never reached the code has none.
    # This used to keep the 0.0 and withhold the band, which left the driver's column holding
    # a figure it then had to decide about: `run_panel.ratio` dropped every figure whose band
    # was withheld, including the ones that stood, because a withheld band was the only signal
    # it had. The two cases differ in whether the number means anything, which is this file's
    # knowledge and not a column's, so they are told apart here. A share over part of a
    # repository keeps its figure and loses its band below; a share from a suite that did not
    # execute returns no figure at all. realm/realm-java published 0.0 of 54 branches on
    # 2026-11-12 with every test it ran also failing, which is the second case in the first
    # case's clothes.
    #
    # The retry flag stays true, because the older-JDK retry is what can still rescue this,
    # and a refusal here is the answer only when every JDK on the machine gives the same one.
    if nothing:
        return {"result": _na(nothing + _footnotes(repo, found)), "reached_nothing": True}
    if spent:
        # The bound was ours, so the row says so and keeps the figure over what was measured.
        verdict["details"] += f"; {spent}"
        if verdict["band"] != "n/a":
            verdict["band"] = "n/a"
            verdict["details"] += ("; no band: this share is a lower bound and not a verdict, "
                                   "because a bound of ours stopped the rest of the builds")
    if late and verdict["band"] != "n/a":
        verdict["band"] = "n/a"
        verdict["details"] += (f"; no band: this share is a lower bound and not a verdict, "
                               f"because {late}")
    if (absent or silent) and verdict["band"] != "n/a":
        verdict["band"] = "n/a"
        verdict["details"] += (
            "; no band: this share is a lower bound and not a verdict, because "
            + (f"this build has test tasks that never started ({absent})" if absent
               else f"part of this repository ran no tests ({silent.lstrip('; ')})"))
    if refused:
        # A number over some of the directories is not a number over the project, and the row
        # has to say which it is. JaCoCo refuses a whole report over a class it cannot read,
        # so one module can cost its own code and no other.
        verdict["details"] += (f"; {len(refused)} of {len(over)} compiled-class "
                               "directory(ies) could not be analysed and are left out")
    return {"result": verdict, "reached_nothing": bool(nothing)}


def _failing_tests(evidence: str) -> bool:
    """Whether the evidence shows a test that failed, as against a build that did.

    Read from the counts Surefire wrote rather than from the build's exit code. A
    multi-module build whose tested module passes and whose next module fails to compile
    exits non-zero with every test green, and alibaba/arthas read 0/5 that way on
    2026-11-07: 31 tests in every seed, no failures, no errors, one later module broken."""
    return any(int(count) > 0 for count in _FAILED.findall(evidence))


def _ran_tests(evidence: str) -> bool:
    """True when Surefire actually ran tests, false when nothing ran - a compilation error,
    or a module with no tests. This is the difference between a real determinism data point
    and the suite never executing."""
    return "Tests run:" in evidence


def _surefire_summary(evidence: str) -> str:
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
def _tests_that_failed(repo: Path, build: JavaBuild) -> frozenset[str]:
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


def _same_tests_every_run(seen: list[frozenset[str]]) -> str:
    """What to add when every run that failed failed on the same tests. Empty otherwise.

    Two or more runs, because one run agreeing with itself is not a pattern."""
    failing = [names for names in seen if names]
    if len(failing) < 2 or len(set(failing)) != 1:
        return ""
    names = sorted(failing[0])
    shown = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
    return (f"; the same {len(names)} test(s) failed in every run that failed, so the suite "
            f"did not vary with the order: {shown}")


@boundary
def _reports(repo: Path, build: JavaBuild) -> list[Path]:
    """Every per-test-class result file the build wrote, read from where that build system
    writes them. Globbed across the whole tree so a multi-module build counts all its modules
    and not just the root."""
    return sorted({p for pattern in build["how"]["test_reports"] for p in repo.glob(pattern)})


@boundary
def _clear_reports(repo: Path, build: JavaBuild) -> None:
    """Delete the previous run's test results before starting the next one.

    The build leaves them on disk. Without this, a seed that fails to compile inherits the
    reports the seed before it wrote, and the harness reads a suite that never ran this time
    as a suite that ran and passed."""
    for report in _reports(repo, build):
        report.unlink(missing_ok=True)


@boundary
def _test_evidence(repo: Path, build: JavaBuild) -> str:
    """What the test runner recorded about the run that just finished, as the `Tests run:`
    line the readers above expect, or a sentence saying why there is no count.

    Named for the evidence rather than for Surefire, because it reads Gradle's reports as
    well now and a name that said Surefire would be false on half the Java corpus. Both
    systems write the same four attributes per test class, so one parse serves both.

    Not Maven's console log. `-q` is on every command this module runs for the same reason
    it is on the coverage command: to keep an untrusted project's build chatter out of the
    result. But `-q` suppresses INFO, and Surefire's `Tests run:` summary
    is an INFO line. So the console said nothing, `_ran_tests` read nothing as no tests, and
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


# The four totals `_test_evidence` writes, read back so several builds' lines can be added.
_COUNTS = re.compile(r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)")


def _one_seed(outcome: list[tuple[int, str]]) -> tuple[int, str]:
    """One seed's result for the whole repository, out of one result per build it ships.

    A repository holding sixteen separate projects has sixteen suites, and L1.20 counts runs
    rather than suites: a run is clean when every one of them passed. So the exit codes are
    reduced to the one a reader would act on and the counts are added into the line the tally
    already knows how to read.

    A timeout wins over an ordinary failure, because the tally stops the remaining seeds on a
    timeout and a repository with one build that cannot finish in the time allowed has not
    been measured. A single build is returned untouched, which is every repository but two."""
    if len(outcome) == 1:
        return outcome[0]
    code = _one_code([code for code, _evidence in outcome])
    totals = [0, 0, 0, 0]
    counted = 0
    for _code, evidence in outcome:
        hit = _COUNTS.search(evidence)
        if hit is None:
            continue
        counted += 1
        totals = [was + int(now) for was, now in zip(totals, hit.groups(), strict=True)]
    if not counted:
        # No build wrote a count, so the reasons are what there is to say. Deduplicated,
        # because sixty-four copies of one sentence is a row nobody reads to the end.
        return code, "; ".join(sorted({evidence for _code, evidence in outcome}))
    silent = (f", and {len(outcome) - counted} of this repository's {len(outcome)} builds "
              "ran no tests" if counted < len(outcome) else "")
    return code, (f"Tests run: {totals[0]}, Failures: {totals[1]}, "
                  f"Errors: {totals[2]}, Skipped: {totals[3]}{silent}")


def _determinism_verdict(outcomes: Iterable[tuple[int, str]], jdk: str,
                         timeout_seconds: float) -> L1Result:
    """L1.20 for Java from finished randomized-order Maven runs. See
    pytest_trace.determinism_tally for the rules; only the words are here. Surefire takes a
    seed, so the position in the sequence IS the seed and is named as one.

    Three arguments, the same three C# passes, and that is a constraint rather than a
    coincidence: `test_one_determinism_tally` calls both languages' verdicts with one
    signature to hold them to one tally. Why a seed produced no count travels in the evidence
    `_test_evidence` returns, which is where this reads it from anyway."""
    return determinism_tally(
        outcomes,
        {"unit": "seed",
         "timed_out": "a seed timed out",
         "no_runs": "no randomized-order runs were made; determinism not measured",
         "describe": f"randomized-order runs passed cleanly (under {jdk})",
         "build_failed": f"the tests all passed and the build did not, under {jdk}"},
        _ran_tests,
        _surefire_summary,
        # Two ways to have no count, and they are different news. No report at all means
        # Maven never got as far as running the suite. An unreadable one means it did and we
        # cannot tell what happened, which is a broken measurement and not a broken project.
        lambda _returncode, evidence: f"{evidence} under {jdk}",
        _failing_tests,
        timeout_seconds=timeout_seconds,
    )

def test_determinism(repo: Path, runs: int, timeout_seconds: float, runtime_override: str | None) -> L1Result:
    """L1.20 for Java: the project's own test task run `runs` times in a randomized order,
    counting the runs where the whole suite passes. Value is "passing/runs". Bands: 5/5
    Healthy, 4/5 Not Healthy, <4/5 Slop. A run that does not build or runs no tests is not a
    determinism result, so return n/a with the reason rather than a misleading 0/5. When the
    suite runs but some tests fail, the failing seeds' counts are surfaced in `details`.

    Maven's order comes from Surefire and Gradle's from JUnit Jupiter, and the row says which
    for each. The first run is made on its own because only a build that has run can say
    which engine its test tasks use, and on Gradle that decides whether the four runs after
    it would measure anything."""
    answer = _toolchain(repo, timeout_seconds)
    if answer["ok"] is False:
        return answer["refusal"]
    tools = answer["tools"]
    found, env, jdk = tools["found"], tools["env"], tools["jdk"]
    builds = found["builds"]
    # HOW MANY SEEDS THIS PASS MAKES. `runs` is what the registration asks for and
    # `panel_seeds` is what this pass is allowed to ask; the smaller wins, which is how the
    # TypeScript lane does it. Until 2026-11-12 this lane ignored PANEL_SEEDS, so a repair
    # pass that asked for one seed ran all five: every Java row taken that day is a five-seed
    # reading at five times the cost, langchain4j/langchain4j reading 5 of 5 among them. Below
    # five, `determinism_tally` withholds the band, so a cheap pass cannot read as a
    # measurement.
    asked = min(runs, panel_seeds())

    with tempfile.TemporaryDirectory() as name:
        base = Path(name)
        holders = [_scratch_for(base, index) for index, _build in enumerate(builds)]

        # Which tests failed, per run, so a 0 of 5 can say whether it was the same ones every
        # time. See `_tests_that_failed`.
        failed_each_run: list[frozenset[str]] = []

        # One clock for the whole repository, across every build and every seed. See
        # `_BUDGET_VARIABLE`: the per-build bound is the honest bound on one suite and this is
        # what stops sixty-four of them multiplying it. The builds run in the order
        # `java_build._builds_below` gives, so a repository the budget cuts off is cut off at
        # the same place on every run.
        budget, started = _repository_budget(), time.monotonic()
        skipped: set[str] = set()

        # One JDK per build, not one per repository. Every build starts with the repository's
        # and keeps whatever it ended up running under, so the four seeds after the first do
        # not pay the step-down again and every seed of one build runs under one runtime.
        # See `_run_under_a_jdk_it_accepts`.
        under = {build["root"]: env for build in builds}
        stepped: dict[Path, str] = {}

        def one() -> tuple[int, str]:
            # Every build the repository ships, in one seed. A repository holding sixteen
            # example projects has sixteen suites, and a seed is a randomized order of all of
            # them: pairing them this way is what lets a run be called clean or not.
            outcome: list[tuple[int, str]] = []
            failed: set[str] = set()
            for build, holder in zip(builds, holders, strict=True):
                if outcome and time.monotonic() - started > budget:
                    skipped.add(build["root"].name)
                    continue
                _clear_reports(build["root"], build)
                run, chosen, note = _run_under_a_jdk_it_accepts(
                    _test_command(build, holder, randomize=True), build["root"],
                    under[build["root"]], {}, timeout_seconds)
                under[build["root"]] = chosen
                if note:
                    stepped[build["root"]] = note
                outcome.append((run.returncode, _test_evidence(build["root"], build)))
                failed |= _tests_that_failed(build["root"], build)
            failed_each_run.append(frozenset(failed))
            return _one_seed(outcome)

        first = one()
        inert = "; ".join(filter(None, (_order_not_randomized(build, holder)
                                        for build, holder in zip(builds, holders,
                                                                 strict=True))))
        if inert:
            return _na(inert)

        def outcomes() -> Iterable[tuple[int, str]]:
            # Lazy, so the verdict's return on a timed-out or never-run seed stops the rest.
            yield first
            for _ in range(asked - 1):
                yield one()

        verdict = _determinism_verdict(outcomes(), jdk, timeout_seconds)
        # A band over part of a suite is withheld rather than qualified. Five clean runs of
        # the test tasks that started says nothing about the ones that did not, and a caveat
        # beside a clean band is read as a clean band by anyone scanning a column of them.
        # The count still goes out, because a repair pass needs to know the suite executed.
        absent = "; ".join(filter(None, (
            _test_tasks_missing(holder, _test_tasks_that_ran(holder), build["root"])
            for build, holder in zip(builds, holders, strict=True))))
        if verdict["band"] != "n/a" and absent:
            verdict["band"] = "n/a"
            verdict["details"] += (f"; no band: this build has test tasks that never started, "
                                   f"so these runs are over part of the suite ({absent})")
        elif verdict["band"] != "n/a":
            # Which randomization a reading came from is part of the reading, and the two
            # systems randomize in two different places. The tally writes the sentence and
            # takes three arguments, held to three by the test that calls it for C# and Java
            # at once, so the source is added here rather than passed in as a fourth.
            #
            # Inside the holder's own block, because the record this reads lives in it and
            # the block deletes it on the way out.
            verdict["details"] += (
                f"; order randomized by {builds[0]['how']['order_source']}"
                + "".join(_randomized_share(build, holder)
                          for build, holder in zip(builds, holders, strict=True))
                + _same_tests_every_run(failed_each_run))
    if skipped:
        spent = _over_budget(len(builds) - len(skipped), sorted(skipped), budget)
        verdict["details"] += f"; {spent}"
        if verdict["band"] != "n/a":
            verdict["band"] = "n/a"
            verdict["details"] += ("; no band: these runs are over part of the repository, "
                                   "because a bound of ours stopped the rest of the builds")
    for note in sorted(stepped.values()):
        verdict["details"] += f"; {note}"
    verdict["details"] += _footnotes(repo, found)
    return verdict
