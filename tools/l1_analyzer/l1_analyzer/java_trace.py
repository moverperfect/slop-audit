"""Runtime harness for L1.19 / L1.20 on Java repositories - the Maven counterpart to
pytest_trace, rust_trace and go_trace. It actually executes the target project's own test
suite (untrusted code, in a new process group with a hard timeout, exactly like the other
paths) rather than reporting n/a.

- **L1.19 decision-space coverage**: branch coverage from JaCoCo, which this harness supplies
  rather than requiring the target to ship it. `./mvnw -q
  org.jacoco:jacoco-maven-plugin:VERSION:prepare-agent test
  org.jacoco:jacoco-maven-plugin:VERSION:report` names the plugin by full coordinates, so it
  runs on a project whose pom.xml never declares JaCoCo. `prepare-agent` sets `argLine` for
  Surefire and must precede `test`; `report` must follow it. Each module writes
  `target/site/jacoco/jacoco.xml`, the report-level `<counter type="BRANCH">` gives that
  module's covered and missed branches, and summing the modules gives the project totals, so
  `covered / (covered + missed)` is the decision-space fraction. JaCoCo measures real
  branches, so this is the direct analogue of coverage.py's branch totals, and the details
  string says so and names the JaCoCo version.
- **L1.20 test determinism**: `./mvnw -q -Dsurefire.runOrder=random test` run five times,
  counting the runs where the whole suite passes. Surefire re-randomizes execution order per
  run, so that is the randomization source and no external plugin is needed. Whether a run
  executed any tests, and how many failed, is read from the XML files Surefire writes under
  `target/surefire-reports/`, never from the console, because `-q` suppresses the console
  summary.

Directory-insensitive by construction: Maven is invoked with `cwd=repo`, and the project's
own wrapper `./mvnw` (which pins the Maven version) is preferred over a system `mvn`, so the
project's build selects the toolchain whatever launched the analyzer. The resolved JDK
(`java -version`) is named in every measured result. Following the shared discipline, each
path returns an explicit *not measured* reason rather than a guessed number, and runs the
project's (untrusted) tests in a new process group with a hard timeout.

Maven only: a Gradle project (build.gradle, no pom.xml) reports n/a. `runtime_override` is
accepted for a uniform harness signature and ignored: the project's own build selects the
runtime.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from pathlib import Path
from typing import Literal, TypedDict, cast

from l1_analyzer import incomplete, supplied, toolchain
from l1_analyzer.boundary import boundary
from l1_analyzer.pytest_trace import (
    L1Result,
    _na,
    _run_untrusted,
    coverage_verdict,
    determinism_tally,
    resolve_via_shim,
)

# Surefire's per-run summary, e.g. "Tests run: 12, Failures: 0, Errors: 0, Skipped: 0".
_SUREFIRE = re.compile(r"(Tests run: \d+[^\n]*)")
# The two counts in that line that mean a test failed. Skipped is not a failure and Tests run
# is the denominator.
_FAILED = re.compile(r"(?:Failures|Errors): (\d+)")


class BuildSystem(TypedDict):
    """Everything that differs between Maven and Gradle, as data.

    The two used to be a pair of near-identical functions and a run of `== "gradle"` checks.
    The analyzer called both: two functions that leave one shape behind once the words are
    erased, and a bound declared in `JavaBuild` and then written out again at four call sites,
    where the two can drift and only one is enforced. Each row carries the words a branch would
    otherwise have pasted in.

    `build_files` identifies the system, `wrapper` is the version the project pinned for
    itself, `tool` is the machine's own copy, and `missing` is what to say when neither exists.
    `arguments` go on the test command. `init_script` and `agent_from_environment` say how
    JaCoCo's agent reaches the test JVM, which is the one thing about these two that is not
    cosmetic. `exec_glob` is where the execution data lands, relative to the repository, or
    None when the harness chose the path itself. `randomized` is what makes the suite run in a
    random order for L1.20, or None where this harness has no way to ask for one."""
    build_files: tuple[str, ...]
    wrapper: str
    tool: str
    missing: str
    arguments: tuple[str, ...]
    init_script: bool
    agent_from_environment: bool
    exec_glob: str | None
    randomized: tuple[str, ...] | None
    test_reports: str


# Maven is read first: a project carrying both builds its releases with Maven and keeps Gradle
# for something else, so the pom decides.
_SYSTEMS: dict[str, BuildSystem] = {
    "maven": {
        "build_files": ("pom.xml",),
        "wrapper": "mvnw",
        "tool": "mvn",
        "missing": "needs Maven (mvn) on PATH or a ./mvnw wrapper in the repo",
        # jacoco.skip stops a project that ships the plugin from attaching a SECOND agent to
        # the same JVM, which kills the test process: one agent per JVM, and it is ours, at the
        # version this instrument names. Found on 2026-11-07 when the fixture project, which
        # declares jacoco-maven-plugin itself, started reporting 0 of 4 branches and exit 1.
        "arguments": ("-q", "-Djacoco.skip=true"),
        "init_script": False,
        "agent_from_environment": True,
        "exec_glob": None,
        # Surefire re-randomizes execution order per run, so no external plugin is needed.
        "randomized": ("-Dsurefire.runOrder=random",),
        "test_reports": "**/target/surefire-reports/TEST-*.xml",
    },
    "gradle": {
        "build_files": ("build.gradle", "build.gradle.kts"),
        "wrapper": "gradlew",
        "tool": "gradle",
        "missing": "needs Gradle (gradle) on PATH or a ./gradlew wrapper in the repo",
        # --continue so one failing module does not stop the rest, and --no-daemon because a
        # daemon left running by an earlier repository was started without the init script
        # below and its forked test workers would inherit that build, not this one.
        #
        # The Kotlin property is about what survives the run. --no-daemon does not reach the
        # Kotlin compile daemon, which the Kotlin Gradle plugin starts as a detached process
        # holding a 2 GB heap and idling for 7200 seconds. Nine such JVMs were still alive on
        # the research host on 2026-11-07, twenty minutes after their clones were deleted, and
        # a process-group kill never reaches them because they detach on purpose. Compiling
        # in-process keeps the compiler inside the build this harness started and therefore
        # inside the group it can kill. A project with no Kotlin ignores the property.
        "arguments": ("--no-daemon", "--continue", "-q",
                      "-Pkotlin.compiler.execution.strategy=in-process"),
        "init_script": True,
        "agent_from_environment": False,
        # Gradle 7 removed the `append` setting, so two Test tasks pointed at one path truncate
        # each other. Every per-task file is collected instead.
        "exec_glob": "build/jacoco/*.exec",
        # L1.19 learned Gradle and L1.20 did not. Its randomization source is Surefire's own
        # runOrder and its evidence is the XML Surefire writes, and Gradle produces neither.
        "randomized": None,
        "test_reports": "**/build/test-results/test/TEST-*.xml",
    },
}

_NO_BUILD = ("needs a Maven or Gradle build (no "
             + ", ".join(name for row in _SYSTEMS.values() for name in row["build_files"])
             + " found)")


class JavaBuild(TypedDict):
    """Which build system runs this project, the command that drives it, and how that system
    behaves. The row is carried rather than looked up again, so nothing downstream has to know
    the system's name to act on it."""
    system: Literal["maven", "gradle"]
    command: str
    how: BuildSystem


@boundary
def _command(repo: Path, row: BuildSystem) -> str | None:
    """The command that drives this build: the project's own wrapper when it ships one, else
    the machine's copy. None when neither exists.

    The wrapper wins because it pins the version the project was written against, which is what
    makes the audit directory-insensitive. It matters more for Gradle than for Maven: a build
    script written for Gradle 6 does not evaluate under Gradle 8."""
    wrapper = repo / row["wrapper"]
    if wrapper.exists():
        return str(wrapper)
    return shutil.which(row["tool"])


@boundary
def _build(repo: Path) -> JavaBuild | str:
    """The build this project uses, or the reason there is none to run.

    Gradle is in this table at all because it used to be refused: fifteen of the thirty-seven
    Java repositories that reported no coverage on 2026-11-05 were refused for being Gradle,
    which measured our harness and not their tests.

    One filesystem read, judged here. Returning the command and the reason as a pair let a
    caller index a command that was None, and two separate reads of the filesystem are two
    answers that can disagree."""
    for system, row in _SYSTEMS.items():
        if not any((repo / name).exists() for name in row["build_files"]):
            continue
        command = _command(repo, row)
        if command is None:
            return row["missing"]
        # The literal is annotated because the table's keys are plain strings to the type
        # checker, and `system` read out of it widens to str. The cast says what the table's
        # own keys already are, and the test that walks every row holds it.
        found: JavaBuild = {"system": cast('Literal["maven", "gradle"]', system),
                            "command": command, "how": row}
        return found
    return _NO_BUILD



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


def _jdk(repo: Path, timeout_seconds: float, env: dict) -> str:
    """The JDK that runs the build, named so every measured result says which runtime measured
    it. `java -version` prints to stderr, so read it from there."""
    probe = _run_untrusted(["java", "-version"], cwd=repo, env=env, timeout_seconds=min(timeout_seconds, 30))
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


@boundary
def _production_classes(repo: Path) -> list[Path]:
    """The directories holding the project's own compiled production classes, which is what
    the report is computed over.

    Each build system writes its own layout and both write one per module, so a fixed path
    finds a fraction of a multi-module project. Maven compiles to `target/classes` and Gradle
    to `build/classes/<language>/main`. Test classes are left out on purpose: a report that
    counted the test code would credit the tests for covering themselves."""
    maven = [p for p in repo.rglob("target/classes") if p.is_dir()]
    gradle = [p for p in repo.rglob("build/classes/*/main") if p.is_dir()]
    return sorted(set(maven) | set(gradle))


def _coverage_verdict(branches: tuple[int, int] | None, returncode: int, jdk: str,
                      timeout_seconds: float) -> L1Result:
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
        toolchain=jdk)


class JavaTools(TypedDict):
    """A resolved Java toolchain: the build to run, the environment that pins the JDK,
    and the JDK's name with its provenance for the details line."""
    build: JavaBuild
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
    build = _build(repo)
    if isinstance(build, str):
        return {"ok": False, "refusal": _na(build)}
    env, prov = _pin_jdk(repo, timeout_seconds)
    return {"ok": True,
            "tools": {"build": build, "env": env,
                      "jdk": _jdk(repo, timeout_seconds, env) + prov}}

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
_GRADLE_INIT = f"""
allprojects {{ project ->
    project.plugins.withId('java') {{
        project.apply plugin: 'jacoco'
        project.jacoco {{ toolVersion = '{_JACOCO_VERSION}' }}
    }}
}}
"""


@boundary
def _read_if_written(path: Path) -> str | None:
    """A file's text, or None when it is not there.

    The absence is the answer, not an error: JaCoCo writes no report when the execution data
    names no class it can find, and a reader of the result needs that told apart from a report
    that said zero."""
    try:
        return path.read_text()
    except OSError:
        return None


@boundary
def _init_script(holder: Path) -> Path:
    """The Gradle init script, written outside the repository.

    Outside, because writing it into the clone would edit the code under audit, and the claim
    this harness makes is that it measures the project as published."""
    path = holder / "inject-jacoco.gradle"
    path.write_text(_GRADLE_INIT)
    return path

def _test_command(build: JavaBuild, holder: Path) -> list[str]:
    """The command that runs the project's own suite under the agent.

    No coverage goal or task is named on it. Whether this build needs an init script to carry
    JaCoCo, and what else goes on the line, comes from the row rather than from a branch on the
    system's name."""
    script = ["--init-script", str(_init_script(holder))] if build["how"]["init_script"] else []
    return [build["command"], *build["how"]["arguments"], *script, "test"]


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
    pattern = build["how"]["exec_glob"]
    if pattern is None:
        return [data] if data.exists() and data.stat().st_size > 0 else []
    return sorted(p for p in repo.rglob(pattern) if p.stat().st_size > 0)


def _report_command(cli: Path, data: list[Path], classes: list[Path], out: Path) -> list[str]:
    """JaCoCo's own command-line tool, rather than either build system's report task, so the
    arithmetic behind every published number is the same code for every repository. It needs
    the execution data and the compiled classes and nothing else.

    Plain `java`, because the environment this runs under is the one `_pin_jdk` built: it puts
    the resolved JDK's bin directory at the front of PATH, so this is the same JDK that ran the
    suite rather than whichever java the analyzer's own shell would find."""
    command = ["java", "-jar", str(cli), "report"] + [str(p) for p in data] + ["--xml", str(out)]
    for directory in classes:
        command += ["--classfiles", str(directory)]
    return command


def decision_space_coverage(repo: Path, timeout_seconds: float, runtime_override: str | None) -> L1Result:
    """L1.19 for Java: branch coverage from JaCoCo, which this harness attaches itself rather
    than requiring the project to ship it, and reports with JaCoCo's own command-line tool.
    Works on Maven and on Gradle. Bands match the spec: >90% Healthy, 60-90% Not Healthy, <60%
    Slop. `runtime_override` is accepted for a uniform harness signature and ignored: the
    project's build selects the runtime."""
    answer = _toolchain(repo, timeout_seconds)
    if answer["ok"] is False:
        return answer["refusal"]
    tools = answer["tools"]
    build, jdk = tools["build"], tools["jdk"]
    agent, cli = _jacoco_jar("agent"), _jacoco_jar("cli")
    if isinstance(agent, str):
        return _na(agent)
    if isinstance(cli, str):
        return _na(cli)
    with tempfile.TemporaryDirectory() as name:
        holder = Path(name)
        data = holder / "jacoco.exec"
        run = _run_untrusted(_test_command(build, holder), cwd=repo,
                             env={**tools["env"], **_agent_env(build, agent, data)},
                             timeout_seconds=timeout_seconds)
        produced = [] if run.returncode == 124 else _exec_files(build, repo, data)
        if not produced:
            return _coverage_verdict(None, run.returncode, jdk, timeout_seconds)
        if not _ran_tests(_test_evidence(repo, build)):
            # The defect this catches, found on 2026-11-07 against elunez/eladmin: the agent
            # recorded 3493 branches off the compiled classes and nothing covered, and the
            # verdict published 0.0 per cent with "suite passed". L1.20 said in the same row
            # that the suite had run no tests at all. A zero reads as a project whose tests
            # reach nothing, and the truth was that no test ran, which is a fact about the
            # build rather than about their tests. The evidence is the one L1.20 already
            # reads: the per-test result files the build writes.
            return _na("the suite ran no tests, so the share it exercises is not a number "
                       f"(no test results under {build['how']['test_reports']})")
        classes = _production_classes(repo)
        if not classes:
            return _na("the build produced no compiled classes to report coverage over")
        report = holder / "jacoco.xml"
        _run_untrusted(_report_command(cli, produced, classes, report), cwd=repo,
                       env=tools["env"], timeout_seconds=timeout_seconds)
        xml_text = _read_if_written(report)
    if xml_text is None:
        return _coverage_verdict(None, run.returncode, jdk, timeout_seconds)
    try:
        branches = _branch_totals(xml_text)
    except ET.ParseError:
        return _na("JaCoCo report was unreadable")
    return _coverage_verdict(branches, run.returncode, jdk, timeout_seconds)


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


_NO_REPORTS = "Surefire wrote no test report"
_UNREADABLE_REPORT = "a Surefire test report was unreadable"

# Surefire's own totals, the attributes it writes on every <testsuite> element.
_COUNTED = ("tests", "failures", "errors", "skipped")


@boundary
def _reports(repo: Path, build: JavaBuild) -> list[Path]:
    """Every per-test-class result file the build wrote, read from where that build system
    writes them. Globbed across the whole tree so a multi-module build counts all its modules
    and not just the root."""
    return sorted(repo.glob(build["how"]["test_reports"]))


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
    than the log, which is why coverage kept measuring while determinism refused."""
    reports = _reports(repo, build)
    if not reports:
        return _NO_REPORTS
    totals = dict.fromkeys(_COUNTED, 0)
    for report in reports:
        try:
            suite = ET.fromstring(report.read_text())
        except (OSError, ET.ParseError):
            return _UNREADABLE_REPORT
        for name in _COUNTED:
            totals[name] += int(suite.get(name) or 0)
    if totals["tests"] == 0:
        return _NO_REPORTS
    return (f"Tests run: {totals['tests']}, Failures: {totals['failures']}, "
            f"Errors: {totals['errors']}, Skipped: {totals['skipped']}")


def _determinism_verdict(outcomes: Iterable[tuple[int, str]], jdk: str,
                         timeout_seconds: float) -> L1Result:
    """L1.20 for Java from finished randomized-order Maven runs. See
    pytest_trace.determinism_tally for the rules; only the words are here. Surefire takes a
    seed, so the position in the sequence IS the seed and is named as one."""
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
    """L1.20 for Java: `mvn -Dsurefire.runOrder=random test` run `runs` times, counting the
    runs where the whole suite passes. Value is "passing/runs". Bands: 5/5 Healthy, 4/5 Not
    Healthy, <4/5 Slop. A run that does not build or runs no tests is not a determinism result,
    so return n/a with the reason rather than a misleading 0/5. When the suite runs but some
    tests fail, the failing seeds' Surefire counts are surfaced in `details`."""
    answer = _toolchain(repo, timeout_seconds)
    if answer["ok"] is False:
        return answer["refusal"]
    tools = answer["tools"]
    build, env, jdk = tools["build"], tools["env"], tools["jdk"]
    randomized = build["how"]["randomized"]
    if randomized is None:
        # Left to fall through, this would run the suite five times with the flag ignored,
        # find no Surefire reports, and report "no tests ran" about a project whose tests ran
        # five times. It says which part is missing instead.
        return _na(f"test-order randomization is not implemented for {build['system']} in "
                   "this harness (L1.20 reads Surefire's runOrder and the XML it writes)")

    def outcomes() -> Iterable[tuple[int, str]]:
        # Lazy, so the verdict's return on a timed-out or never-run seed stops the rest.
        for _ in range(runs):
            _clear_reports(repo, build)
            run = _run_untrusted(
                [build["command"], "-q", *randomized, "test"],
                cwd=repo, env=env, timeout_seconds=timeout_seconds,
            )
            yield run.returncode, _test_evidence(repo, build)

    return _determinism_verdict(outcomes(), jdk, timeout_seconds)
