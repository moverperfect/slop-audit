"""JaCoCo: the version this harness pins, the jars it fetches, the variable that attaches its
agent, the command that runs its reporter, and the arithmetic over the XML the reporter writes.

Nothing here starts a build or reads a repository. Every function knows about one coverage tool
and about nothing else, which is why four drivers need them: Maven and Gradle through
`java_trace`, and Ant, jtreg and Bazel through `jvm_coverage`. That second module imported six
of these out of `java_trace` under their private names and wrote down the price in its own
docstring, because a rename in the Maven and Gradle lane would have broken the other three
build systems at once and stopped every language's audit. They are public here, so the import
is an ordinary one and the price is paid.

Split out of `java_trace` on 2026-11-16, when that module crossed the god-file line a second
time, nine days after `java_build` was split out of it for crossing the line the first time.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Literal

from l1_analyzer import incomplete, supplied
from l1_analyzer.boundary import boundary
from l1_analyzer.harness import L1Result, coverage_verdict
from l1_analyzer.java_build import JavaBuild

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
JACOCO_VERSION = "0.8.16"
_CENTRAL = "https://repo1.maven.org/maven2/org/jacoco/"
# Read from Maven Central's own .sha1 sidecars on 2026-11-07. Pinned here rather than fetched
# beside the jar, because a digest from the same server proves only that the server agrees
# with itself. See l1_analyzer.supplied for why all three pins exist.
_JACOCO_JARS = {
    "agent": (f"org.jacoco.agent/{JACOCO_VERSION}/org.jacoco.agent-{JACOCO_VERSION}-runtime.jar",
              "4325ec32eef129534b61041814d25ec88e3023ce"),
    "cli": (f"org.jacoco.cli/{JACOCO_VERSION}/org.jacoco.cli-{JACOCO_VERSION}-nodeps.jar",
            "00718402b9bf534b3c8dceb66408b3c568907e64"),
}


def jacoco_jar(kind: Literal["agent", "cli"]) -> Path | str:
    """The path to one of JaCoCo's two jars, fetched once onto this machine, or the reason
    there is none. The caller must handle the reason: a missing jar means no coverage for any
    Java repository, and reporting that as a project's own failure would blame 75 projects for
    one machine's missing download."""
    tail, digest = _JACOCO_JARS[kind]
    into = supplied.cache_dir("jacoco", JACOCO_VERSION) / Path(tail).name
    return supplied.fetched(_CENTRAL + tail, into, digest, "sha1")



def line_totals(xml_text: str) -> tuple[int, int] | None:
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

def summed(reports: list[str]) -> tuple[tuple[int, int], tuple[int, int] | None]:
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
        covered, missed = branch_totals(report)
        branches = [branches[0] + covered, branches[1] + missed]
        pair = line_totals(report)
        if pair is not None:
            counted_lines = True
            lines = [lines[0] + pair[0], lines[1] + pair[1]]
    return ((branches[0], branches[1]),
            (lines[0], lines[0] + lines[1]) if counted_lines else None)


def branch_totals(xml_text: str) -> tuple[int, int]:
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


def jacoco_verdict(branches: tuple[int, int] | None, returncode: int, jdk: str,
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
                  f"JaCoCo {JACOCO_VERSION} agent, so it did not compile or ran no tests",
        nothing_to_cover="no enumerable decision branches found "
                         "(JaCoCo reported zero BRANCH counters)",
        how=f"JaCoCo {JACOCO_VERSION} BRANCH counters, agent attached by this harness",
        toolchain=jdk, said=said, lines=lines, a_test_ran=a_test_ran)


def nothing_recorded(returncode: int, jdk: str, timeout_seconds: float, said: str) -> L1Result:
    """L1.19 when the agent recorded no execution data at all: the suite never ran a line of
    this project's code. The build's own diagnosis goes out with it.

    One function, for the one case, because it used to be two calls on `jacoco_verdict`.
    When that verdict grew its `lines` argument on 2026-11-10, one call was updated and the
    other was not. The stale one raised TypeError, the panel driver caught it and wrote the
    exception where the reason goes, and seven Java rows - glide, langchain4j, ghidra,
    grpc-java, neo4j, metersphere and Android-Universal-Image-Loader - said coverage was not
    measured and said nothing else. The second call site is gone: a report tool that read
    full execution data and wrote nothing is a different event and `_no_report_written` says
    so in its own words.

    There are no line counts to pass, because there is no report to read them from. That is
    this case, not an omission: a caller that HAS a report calls the verdict directly."""
    return jacoco_verdict(None, returncode, jdk, timeout_seconds, said, None, None)


def agent_env(build: JavaBuild, agent: Path, data: Path) -> dict[str, str]:
    """What the build process gets beyond the pinned JDK.

    Only Maven, and the row says so. Maven forks its test JVMs from Surefire and they read
    JAVA_TOOL_OPTIONS at startup, which no pom can override. Setting it for a Gradle build
    attaches the agent to Gradle's own launcher and not to the workers that run the tests,
    which reported 0.3 percent on a project whose real coverage is 83.9."""
    if not build["how"]["agent_from_environment"]:
        return {}
    # append=true because Surefire forks one JVM per module and all of them write here.
    return {"JAVA_TOOL_OPTIONS":
            f"-javaagent:{agent.as_posix()}=destfile={data.as_posix()},append=true"}


@boundary
def exec_files(build: JavaBuild, repo: Path, data: Path) -> list[Path]:
    """Every execution-data file the run produced, empty ones left out.

    Where they land comes from the row. Maven writes the one file the agent was pointed at,
    and Gradle's plugin writes one per Test task inside the project."""
    patterns = build["how"]["exec_glob"]
    if patterns is None:
        return [data] if data.exists() and data.stat().st_size > 0 else []
    return sorted({p for pattern in patterns for p in repo.rglob(pattern)
                   if p.stat().st_size > 0})


def report_command(java: str, cli: Path, data: list[Path], classes: list[Path],
                    out: Path) -> list[str]:
    """JaCoCo's own command-line tool, rather than either build system's report task, so the
    arithmetic behind every published number is the same code for every repository. It needs
    the execution data and the compiled classes and nothing else.

    `java` is named by the caller, from `java_program`, so the report runs under the JDK that
    ran the suite. A JVM cannot read a class file newer than itself, so a report run under an
    older java than the build used reports "unsupported class file major version" and nothing
    else, about a project that compiled and tested cleanly."""
    command = [java, "-jar", str(cli), "report"] + [str(p) for p in data] + ["--xml", str(out)]
    for directory in classes:
        command += ["--classfiles", str(directory)]
    return command
