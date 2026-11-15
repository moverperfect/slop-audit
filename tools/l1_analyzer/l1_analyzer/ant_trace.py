"""Runtime harness for L1.19 and L1.20 on a repository built by Apache Ant.

WHAT FORCED IT. projectlombok/lombok ships a `build.xml` and no pom and no Gradle build, so
every one of the panel driver's seven Java install commands refused it and `java_trace`,
which knows Maven and Gradle, had nothing to run. The repository is one of 300 in the Paper
A panel and a repository whose suite does not run is a hole in the data, so this exists.

THE ONE HARD PART, and what it cost. Ant's `<junit>` task writes a machine-readable report
only when the build file asks for one, and lombok's asks for the opposite:
`<formatter classname="lombok.ant.SimpleTestFormatter" usefile="false" .../>`. So the
results go to the console in a shape only lombok's own formatter knows, no XML is written
anywhere, and we may not edit their build file to change that.

What Ant takes from outside is a build listener: `-listener <class>` with `-lib <dir>` naming
where the class lives. A listener sees every task a moment before it runs, which is early
enough to turn on `printsummary`, an attribute of their own task that their build file leaves
at its default. With it on, Ant adds its own SummaryJUnitResultFormatter and the build prints

    Tests run: 922, Failures: 0, Errors: 0, Skipped: 60, Time elapsed: 110.613 sec

which is the same line Maven's Surefire prints and the line this harness already reads for
every Maven repository in the panel. Measured on projectlombok/lombok on 2026-11-13: `ant
test.javacCurrent` printed that line and nothing of theirs was changed. The listener is
`AntJUnitSummary.java`, beside this file, and what it does and does not reach is written
there.

WHAT IS MEASURED AND WHAT IS NOT.

- **L1.19 branch coverage** is JaCoCo's, with the agent handed to every JVM the build starts
  through JAVA_TOOL_OPTIONS. JaCoCo does not care which build system started the JVM, so this
  is the cheapest of the four readings and the one Ant costs nothing extra for.

- **L1.20 execution-order determinism** is measurable only for a suite on JUnit 5. Ant's
  `<junit>` task has no seed and no shuffle: it runs the `<test>` and `<batchtest>` elements
  in the order the build file writes them. JUnit 5's Jupiter engine does take an order from a
  system property, and a system property reaches a forked test JVM through the same
  JAVA_TOOL_OPTIONS the agent arrives in, so a Jupiter suite can be reordered by seed. JUnit
  4 has no such switch anywhere: its Suite runner takes the order of a `@SuiteClasses`
  annotation and its method sorter is fixed at compile time. lombok's whole suite is JUnit
  4.13.2 under a `@RunWith(Suite.class)` class, so this returns n/a naming the runner rather
  than running one order five times and reporting 5/5. Five runs of one order measure the
  clock, not the suite.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterable, Iterator
from pathlib import Path

from l1_analyzer import disclosure, jvm_coverage
from l1_analyzer.boundary import boundary
from l1_analyzer.pytest_trace import (
    L1Result,
    RunWords,
    coverage_verdict,
    determinism_tally,
)

# The build file Ant reads when it is given no `-f`, and the one this looks for.
BUILD_FILE = "build.xml"

# What says the repository's own build is Maven's or Gradle's rather than Ant's. A tree with
# both is the Maven and Gradle lane's, because `java_trace` already measures it and two
# harnesses measuring one repository is how a panel comes to hold two figures for one row.
_SOMEBODY_ELSE = ("pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle",
                  "settings.gradle.kts")

# The targets that run a suite, in the order a reader of a build file would try them. Ant has
# no required target names at all, so this is convention and nothing stronger: `ant -p` is
# asked what the project actually declares and only a name on this list is run.
_TEST_TARGETS = ("test", "tests", "junit", "test-all", "testall", "runtests", "run-tests",
                 "check")
# The targets that COMPILE a suite without running it, for the install step. `test-compile`
# before `test.compile` because both spellings are common and Ant imposes neither; lombok
# uses the dot.
_COMPILE_TARGETS = ("test-compile", "test.compile", "compile-tests", "compile-test",
                    "tests-compile", "testCompile")

# THE TARGET THAT BUILDS WHAT THE SUITE RUNS AGAINST, and why the install runs it first.
#
# An Ant build graph is whatever the project wrote, and a test target that needs a built
# artifact does not have to declare that it does. projectlombok/lombok is such a build:
# `ant test` runs `test.javacCurrent` and `test.eclipse-202503`, and the eclipse half starts
# its JVM with `-javaagent:dist/lombok.jar`, which only the `dist` target produces and which
# `test.eclipse-202503` does not depend on. Measured on a clean clone on 2026-11-13: without
# `dist` the suite ran 923 tests, the eclipse half errored before its first test, and the
# branch share read 32.7 per cent; with `dist` run first it ran 1,366 tests in two tasks with
# no failures and read 55.3 per cent. Two readings of the same commit, 22 points apart, and
# the lower one is an artefact of the order this harness chose.
#
# These are Ant's conventional names for "build the artifacts" and nothing of the project is
# changed by running one: it is the project's own target, run before the project's own test
# target, which is the order a developer of that project uses.
_ARTIFACT_TARGETS = ("dist", "jar", "package")

# Jupiter's own orderers, which are the only way to vary the order of an Ant-run suite. The
# seed is Jupiter's documented property for its Random orderers, so run three really is a
# different order and not the same order timed again.
_JUPITER_ORDER = ("-Djunit.jupiter.testclass.order.default="
                  "org.junit.jupiter.api.ClassOrderer$Random",
                  "-Djunit.jupiter.testmethod.order.default="
                  "org.junit.jupiter.api.MethodOrderer$Random")
# Whether a Jupiter suite is there to reorder is `jvm_coverage.jupiter_engine`'s question,
# shared with the Bazel driver, which asks it of two directories rather than one.

# The two counts in Ant's summary line that mean a test failed. Skipped is not a failure and
# Tests run is the denominator. The same line Maven's Surefire writes, which is why this
# reader is word for word the one `java_trace` uses on Maven output. One rule with two owners
# is a defect and it is filed as one: neither lane may edit the other's file today, and the
# repair is a single reader both import.
_FAILED = re.compile(r"(?:Failures|Errors): (\d+)")

# How many compiled-class directories a JaCoCo report may be asked to walk. Ant has no
# convention for where classes land, so the search is a walk of the whole tree. 200 is above
# what any Ant project in this panel produces rather than a number one of them would hit:
# projectlombok/lombok offers 38 directories and 29 of them are its own code, measured
# 2026-11-13. This is OUR bound and the sentence that reports it says so.
_CLASS_DIRECTORY_LIMIT = 200


def recognises(repo: Path) -> bool:
    """Whether this repository's own build is Ant's.

    A `build.xml` at the root and no Maven or Gradle build beside it. The second half is what
    keeps this out of the Maven and Gradle lane's way: JetBrains/intellij-community also
    ships a root `build.xml`, whose two targets print "Using ant is OBSOLETE" and shell out
    to Bazel, so the registry in `build_systems` asks the Bazel driver before this one."""
    return (bool(jvm_coverage.present(repo, (BUILD_FILE,)))
            and not jvm_coverage.present(repo, _SOMEBODY_ELSE))


@boundary
def _jdk_homes(env: dict[str, str]) -> list[str]:
    """Every JDK this machine has named, the pinned one first.

    Read from the environment, which is where the panel driver puts them: JAVA_HOME for the
    JDK it chose for this repository and JAVA_8_HOME, JAVA_17_HOME and the rest for the others
    it found. `environment.PASSED_THROUGH` carries all of those names, which is what gets them
    this far.

    Needed because the Ant launcher is the thing with an opinion. Debian's `ant` script adds
    `-Djava.security.manager=allow` to the JVM it starts, and a JDK of 25 or newer refuses to
    start at all with "A command line option has attempted to allow or enable the Security
    Manager". Measured on bigvps on 2026-11-13 with Ant 1.10.13: 21 and 17 ran, 25 and 26
    both died before reading the build file. A repository is not unmeasurable because this
    machine's Ant and this machine's newest JDK disagree, so the run steps down the list."""
    named = [env.get("JAVA_HOME") or os.environ.get("JAVA_HOME") or ""]
    others = sorted(
        ((int(match.group(1)), where) for name, where in os.environ.items()
         for match in [re.fullmatch(r"JAVA_(\d+)_HOME", name)] if match),
        reverse=True)
    named += [where for _major, where in others]
    return [one for one in dict.fromkeys(named) if one and Path(one, "bin", "java").is_file()]


@boundary
def _scratch() -> Path:
    """A directory of ours for this run's execution data, report and compiled listener.

    OUTSIDE the repository, which is not a preference. `jvm_coverage.class_directories` walks
    the tree looking for compiled classes of the code under test, and Ant names no output
    directory, so a scratch folder inside the clone would hand our own listener's class files
    to JaCoCo as though they were the project's and add their branches to the denominator.

    `tempfile` reads TMPDIR, which the panel driver sets per repository, so this lands on the
    volume the run was told to use rather than on the root filesystem."""
    return Path(tempfile.mkdtemp(prefix="slop-audit-ant-"))


def _env_for(java_home: str, scratch: Path, extra: tuple[str, ...]) -> dict[str, str]:
    """The environment one Ant run gets: the JDK it must use, a temporary directory of ours,
    and whatever JVM options the caller is handing to every JVM the build starts.

    ANT_OPTS carries java.io.tmpdir because the JVM reads that and not TMPDIR, which is how a
    build the analyzer starts comes to write into the root filesystem of a machine whose data
    volume it was told to use. The panel driver states the same rule for Maven and Gradle."""
    named = {"JAVA_HOME": java_home,
             "PATH": str(Path(java_home, "bin")) + os.pathsep + os.environ.get("PATH", ""),
             "TMPDIR": str(scratch),
             "ANT_OPTS": f"-Djava.io.tmpdir={scratch}"}
    # Only when there is something to say. An empty JAVA_TOOL_OPTIONS still makes every JVM
    # print "Picked up JAVA_TOOL_OPTIONS:" on stderr, and `disclosure.tail` keeps the END of
    # a tool's output, so a refusal would quote our own banner instead of Ant's reason.
    return named if not extra else {**named, "JAVA_TOOL_OPTIONS": " ".join(extra)}


@boundary
def _ant_lib() -> Path | str:
    """Where this machine keeps Ant's own jars, or the reason they were not found.

    ANT_HOME when the machine names it, and otherwise the `lib` directory beside the `ant`
    program, which is where both Debian's package and Apache's own archive put them. Needed
    only to compile the listener: `ant.jar` carries BuildListener and `ant-junit.jar` carries
    the task the listener configures."""
    named = os.environ.get("ANT_HOME")
    if named and Path(named, "lib", "ant.jar").is_file():
        return Path(named, "lib")
    program = shutil.which("ant")
    if program is None:
        return "ant is not installed on this machine"
    for candidate in (Path(program).resolve().parent.parent / "share" / "ant" / "lib",
                      Path("/usr/share/ant/lib"), Path("/opt/homebrew/share/ant/lib")):
        if (candidate / "ant.jar").is_file():
            return candidate
    return f"ant is at {program} and its ant.jar was not found beside it"


@boundary
def _listener_directory(java_home: str, scratch: Path,
                        timeout_seconds: float) -> Path | str:
    """The directory holding the compiled listener, or the reason there is none.

    Compiled into this run's own scratch rather than into a shared cache, because the source
    sits in this package and a cache keyed on a version would hand back yesterday's class
    after the source changed. It is one file and javac takes under a second on it."""
    source = Path(__file__).with_name("AntJUnitSummary.java")
    if not source.is_file():
        return f"the Ant listener's source is not beside this module at {source}"
    lib = _ant_lib()
    if isinstance(lib, str):
        return lib
    into = scratch / "ant-listener"
    classpath = os.pathsep.join([str(lib / "ant.jar"), str(lib / "ant-junit.jar")])
    done = jvm_coverage.run_untrusted(
        [str(Path(java_home, "bin", "javac")), "-cp", classpath, "-d", str(into),
         str(source)],
        cwd=scratch, env={"JAVA_HOME": java_home}, timeout_seconds=min(timeout_seconds, 120))
    if done.returncode != 0:
        return (f"the Ant listener would not compile against {lib}: "
                f"{disclosure.tail(done.stdout, done.stderr)}")
    return into


# A target name as `ant -p` prints it: one space, the name, then padding and the description.
# A description too long for the terminal is wrapped onto a line indented to the description
# column, which is why the leading space is counted rather than merely required.
_TARGET_LINE = re.compile(r"^ {1,2}(\S+)")


def target_names(printed: str) -> list[str]:
    """The target names in what `ant -p` printed.

    Pure, so the parser can be asserted against a captured listing rather than against a
    project somebody has to clone first."""
    return [match.group(1) for line in printed.splitlines()
            for match in [_TARGET_LINE.match(line)] if match]


def targets(repo: Path, java_home: str, scratch: Path,
            timeout_seconds: float) -> tuple[list[str], str]:
    """(the target names this build declares, what Ant said): asked of Ant rather than parsed.

    `ant -p` is Ant reading its own file, its own imports and its own macros, and a build file
    that imports eleven others is lombok's actual shape. A reader of our own would have to
    reimplement `<import>`, property substitution and `basedir`, and would be wrong about a
    project whose targets are declared somewhere it did not look.

    TWICE, because `ant -p` prints only the targets the project gave a `description` to.
    lombok describes all of its, so the plain listing finds `test` and `test.compile` there;
    a project that describes none of its targets prints an empty Main targets section, and
    its undescribed ones appear under "Other targets" only when Ant is also in verbose mode.
    The second run is made only when the first found nothing, so a described project pays
    nothing for it and an undescribed one is measured rather than refused."""
    done = jvm_coverage.run_untrusted(
        ["ant", "-p", "-f", str(repo / BUILD_FILE)], cwd=repo,
        env=_env_for(java_home, scratch, ()), timeout_seconds=min(timeout_seconds, 300))
    found = target_names(done.stdout)
    if found:
        return found, disclosure.tail(done.stdout, done.stderr)
    verbose = jvm_coverage.run_untrusted(
        ["ant", "-p", "-verbose", "-f", str(repo / BUILD_FILE)], cwd=repo,
        env=_env_for(java_home, scratch, ()), timeout_seconds=min(timeout_seconds, 300))
    return target_names(verbose.stdout), disclosure.tail(verbose.stdout, verbose.stderr)


def chosen(available: list[str], wanted: tuple[str, ...]) -> str | None:
    """The first of `wanted` this build declares, or None when it declares none of them.

    Pure, so the choice can be asserted against a list of target names rather than against a
    project somebody has to clone. None rather than a guess: a build whose test target is
    called something nobody has seen is a thing to report, not to invent a name for."""
    return next((one for one in wanted if one in available), None)


def ran_tests(output: str) -> bool:
    """Whether Ant's own summary says a test executed.

    The line is there only when the summary formatter ran, which is only when our listener
    reached the task, so its absence is two facts at once and the callers say both."""
    return "Tests run:" in output


# The counts inside one of Ant's summary lines, so several tasks' lines can be added up.
_COUNTS = re.compile(r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)")


def summarise(output: str) -> str:
    """Every count Ant printed, added up, and how many of its test tasks reported.

    SUMMED AND NOT THE LAST ONE. An Ant target can depend on several `<junit>` tasks and
    each prints its own summary: lombok's `test` runs `test.javacCurrent` and then
    `test.eclipse-202503`, which reported 922 tests and 444 tests on 2026-11-13. Keeping the
    last line said 444 about a suite that had run 1,366, which is the shape of mistake a
    reader cannot see from the row."""
    found = _COUNTS.findall(output)
    if not found:
        return "no test summary line"
    run, failures, errors, skipped = (sum(int(row[index]) for row in found)
                                      for index in range(4))
    return (f"Tests run: {run}, Failures: {failures}, Errors: {errors}, "
            f"Skipped: {skipped}, over {len(found)} test task(s)")


def tests_counted(output: str) -> int | None:
    """How many tests Ant's own summary says ran, added up over its test tasks, or None.

    NONE AND NEVER ZERO where no summary line was printed. A zero would say the suite ran
    nothing, which is a claim about somebody's repository, and `L1Result.tests_reported`
    declares the field absent for exactly that reason. The absence of the line means our
    listener did not reach a `<junit>` task, which is a fact about this harness."""
    found = _COUNTS.findall(output)
    return sum(int(row[0]) for row in found) if found else None


def _counting(outcomes: Iterable[tuple[int, str]],
              into: list[int]) -> Iterator[tuple[int, str]]:
    """Pass each outcome through, keeping any test count it reported.

    A GENERATOR AND NOT A LOOP IN THE CALLER, so `determinism_tally` stays in charge of when
    to stop reading: it returns on the first terminal outcome, and a loop of ours would have
    run every attempt before the tally saw any of them. `into` is how the count comes back,
    because a generator has no other way to hand a value to the code that consumed it."""
    for returncode, output in outcomes:
        found = tests_counted(output)
        if found is not None:
            into.append(found)
        yield returncode, output


def _with_count(result: L1Result, counts: list[int]) -> L1Result:
    """The reading, carrying the test count a runner reported, when one did.

    THE LARGEST, because a run this harness stopped part way reports fewer tests than one
    that finished, and the field is asking how many tests this repository's suite reports
    rather than how far the shortest attempt got. Repeated runs of one suite report the same
    number, so the choice only bites a truncated attempt.

    Pure, and the field is set rather than the sentence changed: the verdict reads the field
    and a person reads the sentence, which is why both carry the number."""
    return result if not counts else {**result, "tests_reported": max(counts)}


def failures(output: str) -> bool:
    """Whether the counts say a test failed, as against a build that did.

    Read from the counts rather than from the exit code, because Ant stops a build at the
    first failing task and a later task that cannot run exits the build non-zero with every
    test green."""
    return any(int(count) > 0 for count in _FAILED.findall(output))


def _no_summary(returncode: int, output: str) -> str:
    """Why a run printed no count, said as two possibilities and not one.

    Our listener turns the summary on, so no count means either the build never reached a
    `<junit>` task, or it reached Ant's other test task, `<junitlauncher>`, which has no
    summary attribute for a listener to set. A refusal that offered only the first would send
    a reader of a `<junitlauncher>` project looking for a build failure that is not there."""
    return (f"ant exited {returncode} and printed no test summary, so either no <junit> task "
            f"ran or the suite runs under <junitlauncher>, which this harness cannot make "
            f"report a count"
            + (f"; {disclosure.tail(output, '')}" if disclosure.tail(output, "") else ""))


def _order_not_varied(engine: str | None) -> str:
    """The sentence for a suite whose order this harness cannot vary.

    OURS and not the project's, and it names the runner, because a reader told only that
    determinism was not measured will go looking in the repository for the cause. Ant's
    `<junit>` task takes no seed and no shuffle, and JUnit 4, which is what an Ant project
    without a Jupiter engine jar is running, fixes its class order in a `@SuiteClasses`
    annotation and its method order at compile time. projectlombok/lombok is exactly that:
    junit 4.13.2 in its ivy.xml and a `lombok.TestJavac` carrying `@RunWith(Suite.class)`."""
    return ("this harness cannot randomize the order of Ant's <junit> task: the task takes "
            "no seed, and no JUnit 5 Jupiter engine jar was found in this repository, so the "
            "suite is JUnit 4, whose runners fix class and method order. No randomized run "
            "was made and no order was varied"
            if engine is None else
            f"the Jupiter engine {engine} was found but no randomized run completed")


def _words() -> RunWords:
    """What one determinism attempt is called here. Ant has no seed of its own; the seed is
    Jupiter's, which is what varies the order, so an attempt is a seed."""
    return {"unit": "seed",
            "timed_out": "a randomized run timed out",
            "no_runs": _order_not_varied(None),
            "describe": "randomized-order runs passed cleanly (JUnit 5 Jupiter class and "
                        "method orderers, seeded per run; Ant's <junit> task has no seed of "
                        "its own)",
            "build_failed": "the tests all passed and ant still failed, which is a broken "
                            "build rather than a flaky suite"}


def _run(repo: Path, java_home: str, scratch: Path, listener: Path, target: str,
         extra: tuple[str, ...], timeout_seconds: float) -> subprocess.CompletedProcess[str]:
    """One Ant run of the project's own test target, with our listener attached.

    `-lib` and `-listener` are Ant's own command line and change nothing in the build file.
    `-k` is deliberately absent: a project that stops its build at a failing test stops it,
    and carrying on past that would measure a suite the project does not run."""
    return jvm_coverage.run_untrusted(
        ["ant", "-lib", str(listener), "-listener", "org.openhonest.slopaudit.AntJUnitSummary",
         "-f", str(repo / BUILD_FILE), target],
        cwd=repo, env=_env_for(java_home, scratch, extra), timeout_seconds=timeout_seconds)


def _ant_accepts(java_home: str, scratch: Path, timeout_seconds: float) -> bool:
    """Whether this machine's Ant will start under this JDK at all.

    Asked before a build is attempted, because the failure is not a build failure: Ant's
    launcher script dies in the JVM before it reads a build file, and the message names a
    security manager rather than anything about the project."""
    done = jvm_coverage.run_untrusted(["ant", "-version"], cwd=scratch,
                                      env=_env_for(java_home, scratch, ()),
                                      timeout_seconds=min(timeout_seconds, 120))
    return done.returncode == 0


@boundary
def usable_jdk(env: dict[str, str], scratch: Path,
               timeout_seconds: float) -> tuple[str, str] | str:
    """(the JDK Ant starts under, what was tried), or the reason none of them works.

    ANT FIRST, AND BEFORE ANY JDK. `run_untrusted` raises FileNotFoundError when the program
    is not on the machine, so asking six JDKs to start an Ant that is not installed raised
    out of the indicator instead of reporting what was missing. Caught by this package's own
    test for the refusal, running on a laptop with no Ant on 2026-11-13: the assertion read
    `FileNotFoundError: [Errno 2] No such file or directory: 'ant'` where it expected a
    sentence. Every other driver here has the same exposure through the same shared runner,
    and each one now asks whether its build tool exists before it asks the tool anything."""
    program = shutil.which("ant")
    if program is None:
        return ("ant is not installed on this machine, so this repository's own build tool "
                "cannot be run here at all")
    homes = _jdk_homes(env)
    if not homes:
        return "no JDK was found: neither JAVA_HOME nor any JAVA_<version>_HOME names one"
    for home in homes:
        if _ant_accepts(home, scratch, timeout_seconds):
            return home, (f"ant runs under {Path(home).name}"
                          + (f", after {len(homes)} JDK(s) were offered"
                             if homes[0] != home else ""))
    return (f"this machine's ant would not start under any of its {len(homes)} JDK(s): "
            f"{', '.join(Path(one).name for one in homes)}")


@boundary
def install(repo: Path, scratch: Path, timeout_seconds: float) -> dict[str, object]:
    """Compile this project's test sources with its own Ant build, and say what proves it.

    `verified` is a count of compiled test classes on disk, not the exit code. An Ant target
    called `test-compile` is a name and nothing more, so a target that exits zero having
    compiled nothing would otherwise read as an install. Measured on projectlombok/lombok on
    2026-11-13: from a clean clone, `ant dist` then `ant test.compile` both exited zero in
    about three minutes under JDK 21 and left 82 compiled test class files on disk, and the
    suite that then ran was 1,366 tests in two of its own test tasks.

    A project declaring no test-compile target is run through its test target instead, which
    compiles the suite on the way to running it. That is slower and it is the project's own
    graph: lombok's `test` depends on `test.compile`, which depends on `deps`.
    """
    jdk = usable_jdk({}, scratch, timeout_seconds)
    if isinstance(jdk, str):
        return {"installed": False, "verified": jdk, "by": None, "attempts": [jdk],
                "jdk": None}
    java_home, how = jdk
    declared, said = targets(repo, java_home, scratch, timeout_seconds)
    if not declared:
        return {"installed": False,
                "verified": f"ant -p named no target in {repo / BUILD_FILE}: {said}",
                "by": None, "attempts": [f"ant -p: {said}"], "jdk": java_home}
    artifact = chosen(declared, _ARTIFACT_TARGETS)
    built = "" if artifact is None else _built(repo, java_home, scratch, artifact,
                                               timeout_seconds)
    wanted = chosen(declared, _COMPILE_TARGETS) or chosen(declared, _TEST_TARGETS)
    if wanted is None:
        return {"installed": False,
                "verified": f"this build declares {len(declared)} targets and none of them "
                            f"is a test or test-compile target by any name this harness "
                            f"knows: {', '.join(declared[:12])}",
                "by": None, "attempts": [], "jdk": java_home}
    done = jvm_coverage.run_untrusted(
        ["ant", "-f", str(repo / BUILD_FILE), wanted], cwd=repo,
        env=_env_for(java_home, scratch, ()), timeout_seconds=timeout_seconds)
    classes = test_classes(repo)
    ours = jvm_coverage.stopped_by_us(done.returncode, timeout_seconds, f"`ant {wanted}`")
    if ours is not None and classes == 0:
        return {"installed": False, "verified": ours, "by": f"ant {wanted}",
                "attempts": [*ran_before(artifact), f"ant {wanted}"], "jdk": java_home,
                "ours_ran_out": True}
    if classes == 0:
        return {"installed": False,
                "verified": f"`ant {wanted}` exited {done.returncode} and left no compiled "
                            f"test class on disk: "
                            f"{disclosure.tail(done.stdout, done.stderr)}",
                "by": f"ant {wanted}", "attempts": [f"ant {wanted}"], "jdk": java_home}
    ran = ran_before(artifact)
    return {"installed": True,
            "verified": f"{classes} compiled test class file(s) are on disk after "
                        f"`ant {wanted}` exited {done.returncode} ({how}){built}",
            "by": "; ".join([*ran, f"ant {wanted}"]),
            "attempts": [*ran, f"ant {wanted}"],
            "jdk": java_home}


def ran_before(artifact: str | None) -> list[str]:
    """The artifact target this install ran before the tests, as a list of none or one.

    Pure, and a function because three returns name it and a list comprehension inline in
    each was the same rule written three times."""
    return [] if artifact is None else [f"ant {artifact}"]


def _built(repo: Path, java_home: str, scratch: Path, artifact: str,
           timeout_seconds: float) -> str:
    """What to say about running the project's own artifact target before its tests.

    Its own function so the install's own sentence stays one expression. See
    `_ARTIFACT_TARGETS` for why the suite needs this run first. The exit code is reported
    rather than acted on: a project whose artifact target fails may still have a suite that
    compiles and runs, and the count of compiled test classes is what decides the install."""
    done = jvm_coverage.run_untrusted(
        ["ant", "-f", str(repo / BUILD_FILE), artifact], cwd=repo,
        env=_env_for(java_home, scratch, ()), timeout_seconds=timeout_seconds)
    return (f"; `ant {artifact}` ran first and exited {done.returncode}, which is what the "
            f"suite runs against")


@boundary
def test_classes(repo: Path) -> int:
    """How many compiled test class files this build left on disk.

    Counted under the directories whose names say they hold tests, which is the only thing
    there is to read: Ant has no convention for where compiled output lands, and lombok puts
    its tests in `build/tests` and `build/teststubs` beside its product in
    `build/lombok-main`."""
    return sum(1 for one in repo.rglob("*.class")
               if jvm_coverage.is_test_output(one.parent.relative_to(repo).as_posix()))


@boundary
def decision_space_coverage(repo: Path, timeout_seconds: float,
                            runtime_override: str | None) -> L1Result:
    """L1.19 for an Ant repository: JaCoCo branch coverage from the project's own test target.

    The agent reaches the forked test JVMs through JAVA_TOOL_OPTIONS, which every JVM reads at
    startup whatever started it, so nothing in the build file has to mention coverage.
    """
    scratch = _scratch()
    env = {"JAVA_HOME": runtime_override} if runtime_override else {}
    jdk = usable_jdk(env, scratch, timeout_seconds)
    if isinstance(jdk, str):
        return jvm_coverage.na(jdk)
    java_home, how = jdk
    agent, cli = jvm_coverage.jacoco_jar("agent"), jvm_coverage.jacoco_jar("cli")
    if isinstance(agent, str) or isinstance(cli, str):
        return jvm_coverage.na(f"JaCoCo {jvm_coverage.JACOCO_VERSION} is not on this machine: "
                               f"{agent if isinstance(agent, str) else cli}")
    listener = _listener_directory(java_home, scratch, timeout_seconds)
    if isinstance(listener, str):
        return jvm_coverage.na(listener)
    declared, printed = targets(repo, java_home, scratch, timeout_seconds)
    target = chosen(declared, _TEST_TARGETS)
    if target is None:
        return jvm_coverage.na(
            f"this Ant build declares {len(declared)} targets and none of them runs a suite "
            f"by any name this harness knows: {', '.join(declared[:12]) or printed}")
    data = scratch / "jacoco.exec"
    data.unlink(missing_ok=True)
    done = _run(repo, java_home, scratch, listener, target,
                (jvm_coverage.agent_option(agent, data),), timeout_seconds)
    said = disclosure.tail(done.stdout, done.stderr)
    executed = jvm_coverage.exec_files(data)
    classes = jvm_coverage.class_directories(repo, _CLASS_DIRECTORY_LIMIT)
    branches, lines, refused = _measured(java_home, cli, executed,
                                         classes["directories"], scratch, timeout_seconds)
    verdict = coverage_verdict(
        covered=None if branches is None else branches[0],
        total=None if branches is None else sum(branches),
        returncode=done.returncode, timeout_seconds=timeout_seconds,
        no_report=f"no branch figure was read from this run of `ant {target}`, which exited "
                  f"{done.returncode}: {refused}",
        nothing_to_cover=f"no enumerable decision branches found in the "
                         f"{len(classes['directories'])} compiled-class directory(ies) "
                         f"handed to JaCoCo",
        how=f"JaCoCo {jvm_coverage.JACOCO_VERSION} BRANCH counters, agent attached by this "
            f"harness through JAVA_TOOL_OPTIONS; `ant {target}`, with this harness's own "
            f"build listener turning on Ant's test summary ({how})",
        toolchain=f"the JDK at {Path(java_home).name}", said=said, lines=lines,
        a_test_ran=ran_tests(done.stdout + done.stderr))
    return _scope(verdict, classes, done.stdout + done.stderr)


def _scope(verdict: L1Result, classes: jvm_coverage.Classes, output: str) -> L1Result:
    """The reading with what it was measured over said out loud, and the band withheld when
    it was measured over part of the tree.

    Pure, which is why it is a function: the decision about what a figure covers is the one
    thing here that a test can assert on plain values.

    A figure over the first 200 of more than 200 directories is a lower bound, so it keeps
    its number and loses its band. A figure that left out somebody else's vendored code is
    not a lower bound, it is the right denominator, so it keeps its band and says what it
    left out."""
    counted = len(classes["directories"])
    said = [f"{counted} compiled-class directory(ies) of this project's own code"]
    if classes["third_party"]:
        said.append(f"{classes['third_party']} directory(ies) left out as code this "
                    f"repository has no source for")
    if classes["duplicates"]:
        said.append(f"{classes['duplicates']} directory(ies) left out because a kept one "
                    f"already carries the same class names, which JaCoCo refuses")
    summary = summarise(output)
    if summary != "no test summary line":
        said.append(f"Ant's own count: {summary}")
    verdict["details"] += f"; measured over {'; '.join(said)}"
    if classes["stopped_at_limit"]:
        verdict["details"] += (f"; no band: this share is a lower bound, because Ant names no "
                               f"output directory and the walk of this tree stopped at the "
                               f"{_CLASS_DIRECTORY_LIMIT} compiled-class directories this "
                               f"harness allows")
        verdict["band"] = "n/a"
    return verdict


@boundary
def _measured(java_home: str, cli: Path, executed: list[Path], classes: list[Path],
              scratch: Path, timeout_seconds: float) -> tuple[tuple[int, int] | None,
                                                              tuple[int, int] | None, str]:
    """(branches, lines, what the reporter said): the figures, or nothing and the reason.

    THE REASON IS RETURNED, not swallowed. This returned a bare pair of Nones for its first
    run and the row then read "the suite executed none of this project's compiled classes
    under the JaCoCo agent", about a run of 922 lombok tests that had left 235 KB of
    execution data on disk. What had actually happened was that JaCoCo refused the report:
    `Can't add different class with same name:
    lombok/eclipse/agent/EclipseLoaderPatcherTransplants`. A failed read reported as an
    empty answer told a reader something false about their own repository, which is the
    defect this harness's register names three separate times.

    Nothing to report on is two further cases and the caller's sentence covers both: no
    execution data, which is a build that started no JVM, and no compiled classes, which is a
    build that compiled nothing."""
    if not executed:
        return None, None, "the JaCoCo agent wrote no execution data"
    if not classes:
        return None, None, ("no compiled-class directory in this tree holds classes whose "
                            "names match a source file in it")
    out = scratch / "jacoco.xml"
    done = jvm_coverage.run_untrusted(
        jvm_coverage.report_command(jvm_coverage.java_program({"JAVA_HOME": java_home}),
                                    cli, executed,
                                    classes, out),
        cwd=scratch, env={"JAVA_HOME": java_home}, timeout_seconds=min(timeout_seconds, 1800))
    if done.returncode != 0:
        return None, None, (f"JaCoCo's reporter exited {done.returncode} over "
                            f"{len(classes)} compiled-class directory(ies): "
                            f"{disclosure.tail(done.stdout, done.stderr)}")
    if not out.is_file():
        return None, None, "JaCoCo's reporter exited 0 and wrote no XML report"
    text = out.read_text()
    # COVERED AND MISSED, TURNED INTO COVERED AND TOTAL. Both JaCoCo readers return the pair
    # JaCoCo writes, which is covered and MISSED, and `coverage_verdict` takes covered and
    # TOTAL. Handing the branch pair over unconverted is why the verdict sums it, and the
    # line pair went over unconverted on 2026-11-13: projectlombok/lombok's row read "lines
    # 18755/11619", a covered count larger than its own denominator, in a field a reader
    # takes for a share. The branch pair is summed by the caller; this is the line pair's
    # matching sum, in the one place that reads the report.
    lines = jvm_coverage.line_totals(text)
    return (jvm_coverage.branch_totals(text),
            None if lines is None else (lines[0], lines[0] + lines[1]), "")


@boundary
def _under_repetition(repo: Path, runs: int, timeout_seconds: float,
                      runtime_override: str | None) -> tuple[str, list[int]]:
    """What `runs` runs of the one fixed order this suite has were worth, as a sentence.

    NOT THE REGISTERED READING, and the sentence says so twice because the number looks
    exactly like one. L1.20 asks whether a suite's result depends on the ORDER its tests run
    in, and a suite nothing can reorder cannot be asked that. What five runs of the one order
    do measure is whether the suite is deterministic under REPETITION on this host, which is
    evidence about the project and cheap to take: projectlombok/lombok's suite is about three
    minutes.

    It goes in the prose and never in the value, so `run_panel.what_this_row_still_owes`
    still counts L1.20 as a reading this row owes. A count in the value would read as the
    registered reading to every consumer of the column, which is the one thing it is not.

    An empty string when no run could be made, because a sentence promising evidence and
    carrying none is worse than silence."""
    scratch = _scratch()
    jdk = usable_jdk({"JAVA_HOME": runtime_override} if runtime_override else {},
                     scratch, timeout_seconds)
    if isinstance(jdk, str):
        return f". No repeated run was made either: {jdk}", []
    java_home, _how = jdk
    listener = _listener_directory(java_home, scratch, timeout_seconds)
    if isinstance(listener, str):
        return f". No repeated run was made either: {listener}", []
    declared, printed = targets(repo, java_home, scratch, timeout_seconds)
    target = chosen(declared, _TEST_TARGETS)
    if target is None:
        return (f". No repeated run was made either: this build declares no test target by "
                f"any name this harness knows: {', '.join(declared[:12]) or printed}"), []
    clean = 0
    made = 0
    counts: list[str] = []
    seen: list[int] = []
    for _attempt in range(runs):
        done = _run(repo, java_home, scratch, listener, target, (), timeout_seconds)
        if done.returncode == 124:
            return (f". {made} of {runs} repeated runs of that one order were made before "
                    f"this harness stopped the next at {timeout_seconds:.0f} seconds"), seen
        made += 1
        output = done.stdout + done.stderr
        if not ran_tests(output):
            return (f". Repetition was not measured either: run {made} ran no test "
                    f"({_no_summary(done.returncode, output)})"), seen
        counts.append(summarise(output))
        found = tests_counted(output)
        if found is not None:
            seen.append(found)
        if done.returncode == 0:
            clean += 1
    return (f". Separately, and NOT as the registered reading: this harness ran that one "
            f"fixed order {made} times and {clean} of {made} runs passed cleanly, which "
            f"measures whether the suite is deterministic under repetition on this host and "
            f"says nothing about whether its result depends on the order. "
            f"{'; '.join(dict.fromkeys(counts))}"), seen


@boundary
def test_determinism(repo: Path, runs: int, timeout_seconds: float,
                     runtime_override: str | None) -> L1Result:
    """L1.20 for an Ant repository: `runs` runs of the project's own test target with the
    order varied, and a count of the ones where the whole suite passed.

    The order is varied only where something will read it. Ant's `<junit>` task has no seed,
    so the only lever is JUnit 5's own class and method orderers, which arrive as system
    properties in JAVA_TOOL_OPTIONS. A repository with no Jupiter engine jar is running JUnit
    4, which ignores both properties, and this returns n/a naming the runner rather than
    timing one fixed order five times."""
    scratch = _scratch()
    engine = jvm_coverage.jupiter_engine((repo,))
    if engine is None:
        said, counted = _under_repetition(repo, runs, timeout_seconds, runtime_override)
        return _with_count(jvm_coverage.na(_order_not_varied(None) + said), counted)
    env = {"JAVA_HOME": runtime_override} if runtime_override else {}
    jdk = usable_jdk(env, scratch, timeout_seconds)
    if isinstance(jdk, str):
        return jvm_coverage.na(jdk)
    java_home, _how = jdk
    listener = _listener_directory(java_home, scratch, timeout_seconds)
    if isinstance(listener, str):
        return jvm_coverage.na(listener)
    declared, printed = targets(repo, java_home, scratch, timeout_seconds)
    target = chosen(declared, _TEST_TARGETS)
    if target is None:
        return jvm_coverage.na(
            f"this Ant build declares {len(declared)} targets and none of them runs a suite "
            f"by any name this harness knows: {', '.join(declared[:12]) or printed}")
    outcomes = ((done.returncode, done.stdout + done.stderr) for done in
                (_run(repo, java_home, scratch, listener, target,
                      _JUPITER_ORDER + (f"-Djunit.jupiter.execution.order.random.seed={seed}",),
                      timeout_seconds)
                 for seed in range(1, runs + 1)))
    counts: list[int] = []
    return _with_count(
        determinism_tally(_counting(outcomes, counts), _words(), ran_tests, summarise,
                          _no_summary, failures, timeout_seconds=timeout_seconds),
        counts)
