"""Which build runs a Java repository, where that build sits, and what its own build files
say about running its own tests.

Split out of `java_trace` when that module crossed the god-file line, at the seam the file
already had: one half decides which build system this repository uses, reads what its poms
say, and names the folder the build runs in; the other half runs the suite and does JaCoCo's
arithmetic. Nothing here executes anything.

`_SYSTEMS` is the table everything else reads. Maven and Gradle differ in about a dozen ways
and every one of them is a row entry rather than a branch on the system's name, so a caller
can act on a build it has not been told the name of.
"""

from __future__ import annotations

import shutil
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path
from typing import Literal, TypedDict, cast

from l1_analyzer import disclosure
from l1_analyzer.boundary import boundary


@boundary
def _read_if_written(path: Path) -> str | None:
    """A file's text, or None when it is not there.

    The absence is the answer, not an error: JaCoCo writes no report when the execution data
    names no class it can find, and a reader of the result needs that told apart from a report
    that said zero."""
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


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
    random order for L1.20, `order_source` is what a published row calls that, and
    `engine_required` is what a test task's record must show before the order properties have
    reached it, or None where the randomization works whatever engine the project uses."""
    build_files: tuple[str, ...]
    wrapper: str
    tool: str
    missing: str
    arguments: tuple[str, ...]
    init_script: bool
    agent_from_environment: bool
    exec_glob: tuple[str, ...] | None
    randomized: tuple[str, ...]
    order_source: str
    engine_required: tuple[str, ...] | None
    test_reports: tuple[str, ...]


# WE DO NOT OVERRIDE A PROJECT'S OWN TEST SKIP. Adam ruled it on 2026-11-14 and the three
# properties this module used to pass as user properties, -Dmaven.test.skip=false,
# -DskipTests=false and -Dmaven.test.skip.exec=false, were removed on 2026-12-02.
#
# What the override did. Maven reads those three to decide whether to run the suite at all, a
# user property on the command line beats a pom <properties> entry, so passing them as false
# made the suite run in a project that ships with it switched off. xuxueli/xxl-job sets
# maven.test.skip in its root pom, and the override took its row from no number at all to 2
# tests with 1 failing.
#
# Why it had to go, in his words: a non-running test being unacceptable covers our failures,
# not a team's own decision to turn its suite off. The override also made our two rows
# incomparable. Sa-Token writes the skip as a property, so we defeated it and published 92.9
# per cent; elunez/eladmin writes it inside Surefire's own <configuration>, where no command
# line reaches, so we published a refusal. The difference between those rows was ours and not
# the projects'.
#
# What a row says now. A project that switches its own tests off gets the note
# `_tests_switched_off_note` writes and no number, in either of the two ways a pom can do it,
# and nothing here edits a pom. Every Maven reading taken between 2026-11-14 and 2026-12-02
# over a project that skips by property came from the override and has to be retaken.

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
        #
        # -fae (--fail-at-end) is Maven's answer to Gradle's --continue, which the row below
        # has carried all along. Maven stops at the first module that fails, so one module
        # whose tests need a server that is not there ends the build and every module after it
        # is never tested. The Paper A panel's alibaba/Sentinel run stopped at
        # sentinel-datasource-consul, whose tests want a Consul server, and reported no
        # coverage for any of Sentinel's code. Measured on 2026-11-11: the same checkout
        # without this flag reports 1831 of 3607 branches, over only the modules that compiled
        # before Maven gave up, and with it reports 2880 of 17634, over the project. A later
        # module's failure is still a failure, and the result still says "suite exit 1".
        "arguments": ("-q", "-Djacoco.skip=true", "-fae"),
        "init_script": False,
        "agent_from_environment": True,
        "exec_glob": None,
        # Surefire re-randomizes execution order per run, so no external plugin is needed.
        "randomized": ("-Dsurefire.runOrder=random",),
        "order_source": "Surefire's own runOrder=random",
        # Surefire shuffles the classes it is about to hand to a provider, so the order is
        # randomized whether that provider is JUnit 4, the JUnit Platform or TestNG. Nothing
        # about the engine has to be true for a Maven row to mean what it says.
        "engine_required": None,
        "test_reports": ("**/target/surefire-reports/TEST-*.xml",),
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
        #
        # The configuration cache is turned off because the init script below adds a task
        # action, and the cache has to serialize every task action it stores. A Groovy closure
        # written in an init script carries the script object with it, which the cache cannot
        # serialize, and a configuration-cache problem FAILS a Gradle build by default. So a
        # project that switched the cache on in its own gradle.properties would stop building
        # the moment this harness attached anything to its test tasks. Turning it off changes
        # what the build reuses between runs and nothing about what the tests do. It is passed
        # as a system property rather than as --no-configuration-cache because the flag
        # arrived in Gradle 7.6 and the panel holds wrappers older than that, which refuse an
        # option they do not know and ignore a property they do not read.
        "arguments": ("--no-daemon", "--continue", "-q",
                      "-Dorg.gradle.configuration-cache=false",
                      "-Pkotlin.compiler.execution.strategy=in-process"),
        "init_script": True,
        "agent_from_environment": False,
        # Gradle 7 removed the `append` setting, so two Test tasks pointed at one path truncate
        # each other. Every per-task file is collected instead.
        #
        # Two patterns, because the Android Gradle plugin moves the file. Gradle's own jacoco
        # extension writes build/jacoco/<task>.exec, and AGP repoints its unit-test tasks at
        # build/outputs/unit_test_code_coverage/<variant>/<task>.exec. bumptech/glide wrote 13
        # of the second kind on 2026-11-11, with the agent attached and the tests run, and
        # this harness reported "the suite executed none of this project's compiled classes"
        # because it only knew the first.
        "exec_glob": ("build/jacoco/*.exec",
                      "build/outputs/unit_test_code_coverage/*/*.exec"),
        # Gradle has no runOrder of its own, and for 29 of the panel's 75 Java repositories
        # that was the whole of L1.20: the row read "test-order randomization is not
        # implemented for gradle in this harness".
        #
        # So the order comes from the engine instead. JUnit Jupiter reads two properties that
        # name a class orderer and a method orderer, and the init script below sets both on
        # every Test task when it sees this property on the command line. The property is
        # passed rather than the orderers being set unconditionally because L1.19 runs the
        # same suite once, and a coverage number and a determinism number taken from two
        # different orders of one suite are two measurements of two things.
        # Nothing on the command line. Gradle's randomization is a value in the init
        # script's own text, because that is the only place that reaches every build in the
        # tree on every Gradle version: `-P` is empty in a buildSrc or an included build, and
        # `-D` read through System.getProperty is null on Gradle 6.9.2. Both measured on
        # 2026-11-12; `java_trace._gradle_init` carries the evidence.
        "randomized": (),
        "order_source": "JUnit Jupiter's ClassOrderer$Random and MethodOrderer$Random, set "
                        "on every Gradle Test task from an init script",
        # And the two properties reach Jupiter and nothing else, so a task has to show both
        # of these words in the init script's record before a reading taken from it means
        # anything.
        #
        # Gradle's JUnitPlatformOptions is the first half and not the whole of it. A project
        # can run JUnit 4 tests through the platform's vintage engine, which configures those
        # same options, and Jupiter never sees those classes: a ClassOrderer orders the
        # classes of its own engine. So the engine jar on the test runtime classpath is
        # checked as well.
        #
        # A task showing neither runs in the order Gradle's class scan produced, which is the
        # same order every time, and five runs of one order is not five randomized orders.
        # Netflix/Hystrix is that project: every one of its test tasks reads JUnitOptions with
        # no Jupiter engine on its classpath, measured on 2026-11-12, so it is refused rather
        # than reported and its L1.19 of 66.7 per cent stands alone.
        #
        # This comment named LMAX-Exchange/disruptor until 2026-11-12, from a reading taken on
        # 2026-11-11, and that was wrong: disruptor reads 5 of 5 randomized runs with the
        # orderers reaching every test task it has. Which leaves a question worth asking of
        # this check, because a task whose dependencies did not resolve has no engine jar on
        # its classpath either, and this would then refuse it in words that blame its engine.
        "engine_required": ("JUnitPlatformOptions", "junit-jupiter-engine"),
        # Gradle names the results directory after the task that wrote it, so a project whose
        # test task is not called `test` wrote its results where a path ending in `/test/`
        # does not look. Every Android module is such a project: the Android Gradle plugin
        # compiles per variant and its unit tests run in `testDebugUnitTest`, writing
        # `build/test-results/testDebugUnitTest/`. So bumptech/glide's suite ran, its results
        # were on disk, and both indicators read "the suite ran no tests". One star for the
        # task name reads every test task the project has, which is its whole suite.
        #
        # And the Android Gradle plugin writes somewhere else again:
        # build/intermediates/unit_test_results/<variant>/<task>/TEST-*.xml, leaving only a
        # `binary` folder under build/test-results. Both paths are read.
        "test_reports": ("**/build/test-results/*/TEST-*.xml",
                         "**/build/intermediates/unit_test_results/*/*/TEST-*.xml"),
    },
}

# What Surefire's own configuration block calls the switch that stops it running tests. Both
# spellings mean the same thing to Surefire.
_SKIPS = ("skip", "skipTests")
_SUREFIRE_PLUGIN = "maven-surefire-plugin"
# The three switches a pom can set in its own <properties> block to stop Maven running its
# tests. Read so that a row can say the project turned them off, which is the whole of what it
# says now that nothing turns them back on.
_SKIP_PROPERTIES = ("maven.test.skip", "skipTests", "maven.test.skip.exec")


def _local(tag: str) -> str:
    """An XML tag without its namespace. Every pom declares the Maven POM namespace, so
    ElementTree reports `{http://maven.apache.org/POM/4.0.0}plugin`, and matching the plain
    word is what a reader of the file sees."""
    return tag.rsplit("}", 1)[-1]


def _skips_in(pom: str) -> bool | None:
    """Whether this pom's text tells Surefire not to run tests: a `true` under the Surefire
    plugin's own configuration, wherever it sits in the plugin's executions. None when the file
    does not parse, which is neither a yes nor a no and is counted as itself by the caller.

    Parsed rather than searched for as text. `<skip>true</skip>` is also how a pom switches
    off the deploy plugin, the javadoc plugin and half a dozen others, and a text search would
    report those projects as having switched off their tests."""
    try:
        root = ET.fromstring(pom)
    except ET.ParseError:
        return None
    # The pom's own <build>, and not the <build> inside a <profile>. A profile's configuration
    # applies only when that profile is active, which depends on the JDK, on properties and on
    # the command line, and this reader decides none of those. apache/shardingsphere skips
    # Surefire inside its `generateMetadata` profile, which no ordinary build activates, and
    # reading that as "this project switches its tests off" would be a false sentence in a
    # published row.
    builds = [child for child in root if _local(child.tag) == "build"]
    for plugin in (node for build in builds for node in build.iter()):
        if _local(plugin.tag) != "plugin":
            continue
        named = [child for child in plugin if _local(child.tag) == "artifactId"]
        if not any((child.text or "").strip() == _SUREFIRE_PLUGIN for child in named):
            continue
        for element in plugin.iter():
            if _local(element.tag) in _SKIPS and (element.text or "").strip() == "true":
                return True
    return False


@boundary
def _poms_saying(root: Path, says: Callable[[str], bool | None]) -> tuple[list[str], int]:
    """The poms in this project that say the thing `says` reads, by path, and how many poms
    could not be read at all. Both empty when none does, and for a Gradle project, which has
    no pom to read.

    The reader is an argument because there were two of these, one per question, and L1.21
    found them: two functions that leave one shape behind once the names and the strings are
    erased. The questions differ, the walk does not.

    The unreadable ones are counted rather than dropped, because a pom this reader cannot
    parse is not a project that runs its tests, and saying nothing about it would make one
    answer out of two."""
    read = {pom.relative_to(root).as_posix(): says(_read_if_written(pom) or "")
            for pom in root.rglob("pom.xml")}
    return (sorted(name for name, said in read.items() if said is True),
            sum(1 for said in read.values() if said is None))


def _skip_property_in(pom: str) -> bool | None:
    """Whether this pom's own <properties> block switches Maven's test execution off. None
    when the file does not parse, which is neither a yes nor a no and is counted as itself by
    the caller.

    The project's own properties and not a profile's, for the reason `_skips_in` gives: a
    profile applies only when something activates it, and this reader activates nothing."""
    try:
        root = ET.fromstring(pom)
    except ET.ParseError:
        return None
    return any(_local(entry.tag) in _SKIP_PROPERTIES and (entry.text or "").strip() == "true"
               for child in root if _local(child.tag) == "properties"
               for entry in child)


# The two ways a Maven project switches its own tests off, and what a row says about each.
# Both carry one `{}` for the poms that do it.
#
# A skip written as a PROPERTY used to be put back, because a user property on the command
# line beats a pom property. It is left alone since 2026-12-02, so its sentence says what the
# project did and that we left it, and the row carries no number. xuxueli/xxl-job sets
# maven.test.skip in its root pom, and without the note its row reads exactly like a project
# that runs its tests on every build.
#
# A literal `<skip>true</skip>` inside Surefire's own configuration beats the command line,
# and the only way past it is to edit their pom, which this instrument does not do, so its
# sentence says that instead. elunez/eladmin writes exactly that in its root pom: measured on
# 2026-11-11, `mvn test` exits 0, compiles all five of its test classes, runs none of them and
# writes no report, and the refusal used to read "no test results under
# **/target/surefire-reports/TEST-*.xml", which a reader could not tell from a build that had
# failed.
_SWITCHED_OFF = (
    (lambda pom: _skips_in(pom),
     ("; {} tell Surefire to skip tests, and a property on the command line does not override "
      "a plugin's own configuration")),
    (lambda pom: _skip_property_in(pom),
     ("; this project's own build does not run its tests ({} set maven.test.skip or skipTests "
      "true), and this harness leaves a project's own skip in place")),
)


def _tests_switched_off_note(root: Path) -> str:
    """What a row has to say about a project that switches its own tests off, in either of the
    two ways a pom can. Empty for a project that leaves them running, which is most of them,
    because a note on every row is one a reader learns to skip."""
    said = ""
    for says, sentence in _SWITCHED_OFF:
        poms, unreadable = _poms_saying(root, says)
        if not poms:
            continue
        # Named, then counted. pinpoint-apm/pinpoint configures the skip in 64 of its own
        # module poms, every one of them an integration-test module, and a refusal carrying
        # 64 paths is one nobody reads to the end.
        shown = ", ".join(poms[:3]) + (f" and {len(poms) - 3} more" if len(poms) > 3 else "")
        said += disclosure.with_skipped(sentence.format(shown), unreadable)
    return said


# Where the compiled classes land, which is three answers and not two. Maven writes
# `target/classes` per module and Gradle `build/classes/<language>/main`, and the Android
# Gradle plugin writes neither: it compiles once per build variant, into
# `build/intermediates/javac/<variant>/classes` and, for Kotlin,
# `build/tmp/kotlin-classes/<variant>`, with another directory level in AGP 8 for the task
# name. So a report over the first two patterns finds nothing at all in an Android module,
# which on 2026-11-11 was the whole of L1.19 for bumptech/glide, realm/realm-java,
# yuliskov/SmartTube, LawnchairLauncher/lawnchair and
# nostra13/Android-Universal-Image-Loader: the suite ran and there was nothing to report it
# over.
_CLASS_DIRS = ("target/classes", "build/classes/*/main",
               "build/intermediates/javac/*/classes",
               "build/intermediates/javac/*/*/classes",
               "build/tmp/kotlin-classes/*")


def _holds_test_code(directory: Path) -> bool:
    """Whether a compiled-class directory holds the project's TEST code.

    Android names a test variant after the thing it tests plus a suffix, so the project's own
    classes sit in `javac/debug/classes` and its unit tests in `javac/debugUnitTest/classes`,
    and both match one pattern. Read from the path below the build directory and never from
    the whole path, because a MODULE called `integration-test` is the project's own code and
    an earlier version of this read its name and threw its coverage away."""
    parts = directory.parts
    if "build" not in parts:
        return False
    below = parts[len(parts) - parts[::-1].index("build"):]
    return any(part.lower().endswith("test") for part in below)


# Where AGP records which variant its unit-test coverage belongs to: the folder it writes the
# execution data into, build/outputs/unit_test_code_coverage/<variant>UnitTest/<task>.exec.
_UNIT_TEST_COVERAGE = "unit_test_code_coverage"
# The path component before an Android variant's name.
_BEFORE_THE_VARIANT = ("javac", "kotlin-classes")


def _measured_variants(produced: list[Path]) -> frozenset[str]:
    """The build variants the execution data covers, read off the paths AGP wrote it to.
    Empty for a build that is not Android's, which has no variants to choose between."""
    found = set()
    for path in produced:
        parts = path.parts
        if _UNIT_TEST_COVERAGE not in parts:
            continue
        name = parts[parts.index(_UNIT_TEST_COVERAGE) + 1]
        found.add(name.removesuffix("UnitTest"))
    return frozenset(found)


def _variant_of(directory: Path) -> str | None:
    """The build variant an Android compiled-class directory belongs to, or None when the
    directory is not one of AGP's."""
    parts = directory.parts
    for marker in _BEFORE_THE_VARIANT:
        if marker in parts and parts.index(marker) + 1 < len(parts):
            return parts[parts.index(marker) + 1]
    return None


@boundary
def _production_classes(repo: Path, measured: frozenset[str]) -> list[Path]:
    """The directories holding the project's own compiled production classes, which is what
    the report is computed over.

    Each build system writes its own layout and both write one per module, so a fixed path
    finds a fraction of a multi-module project. Test classes are left out on purpose: a report
    that counted the test code would credit the tests for covering themselves.

    `measured` is the Android build variants the execution data covers, and it is what stops
    an Android project being graded against two copies of its own code. AGP compiles each
    module once per variant, so bumptech/glide has its classes in both
    `javac/debug/.../classes` and `javac/release/.../classes`, and its unit tests run against
    debug alone. Reporting over both doubles the denominator and halves the share, about a
    project that ships one copy of each class. A directory for a variant nothing was recorded
    against is left out; a non-Android directory has no variant and is always kept."""
    found = {p for pattern in _CLASS_DIRS for p in repo.rglob(pattern) if p.is_dir()}
    return sorted(p for p in found if not _holds_test_code(p)
                  and (not measured or _variant_of(p) is None or _variant_of(p) in measured))


def _footnotes(repo: Path, found: JavaBuilds) -> str:
    """Everything a measured row has to add about how the measurement was taken: where the
    builds ran, whether this harness overrode a project's own test switch, and which of the
    repository's own builds were left out.

    One function, because every note goes on both indicators and four append sites are four
    places for one of them to be forgotten."""
    builds, refused = found["builds"], found["refused"]
    said = _where_measured(repo, builds)
    notes: list[str] = []
    for build in builds:
        note = _tests_switched_off_note(build["root"])
        if note and note not in notes:
            notes.append(note)
    said += "".join(notes)
    if refused:
        shown = "; ".join(refused[:3])
        said += (f"; {len(refused)} of this repository's {len(builds) + len(refused)} builds "
                 f"could not be run and are left out ({shown})")
    return said


def _where_measured(repo: Path, builds: list[JavaBuild]) -> str:
    """Where the numbers were taken, when that is not simply the repository.

    Empty for the ordinary case of one build at the repository root. One build a folder down
    names the folder; several name how many and the first few, because a reader comparing this
    row with one measured over a whole repository has to be able to see the difference."""
    if len(builds) == 1:
        return _measured_below_the_root(repo, builds[0])
    shown = ", ".join(f"{build['root'].relative_to(repo).as_posix()}/" for build in builds[:3])
    if len(builds) > 3:
        shown += f" and {len(builds) - 3} more"
    return (f"; measured over the {len(builds)} separate builds this repository ships below "
            f"its root, with no aggregator over them, and their counts added ({shown})")


_BUILD_FILES = tuple(name for row in _SYSTEMS.values() for name in row["build_files"])
_NO_BUILD = "needs a Maven or Gradle build (no " + ", ".join(_BUILD_FILES) + " at the repo root"


def _aggregates(pom: str) -> bool | None:
    """Whether this pom is an aggregator: whether it declares modules of its own. None when
    the file does not parse, which is neither a yes nor a no; the caller treats it as not an
    aggregator and refuses, because a pom nobody can read is not a project saying anything.

    Read from the project's own `<modules>` and not from a profile's, for the reason
    `_skips_in` gives above: a profile applies only when something activates it, and this
    reader activates nothing."""
    try:
        root = ET.fromstring(pom)
    except ET.ParseError:
        return None
    return any(_local(entry.tag) == "module"
               for child in root if _local(child.tag) == "modules"
               for entry in child)


@boundary
def _builds_below(repo: Path) -> list[Path]:
    """Every folder one level below the repository that holds the repository's own project,
    when the repository root holds no build at all. Empty otherwise.

    Nothing is returned for a repository with a build AT the root, because a build at the root
    is the project and there is no question to ask.

    ONE folder below it is the project only when its pom aggregates modules of its own.
    jeecgboot/JeecgBoot keeps its Java project in `jeecg-boot/` and its front end in
    `jeecgboot-vue3/`, and opendataloader-project/opendataloader-pdf keeps one in `java/`
    beside `node/` and `python/`. Both were refused with "no pom.xml at the repo root", about
    a repository that ships exactly one Maven project, one directory down. The aggregator
    condition is the one that cost the most thought and it exists for one repository:
    JetBrains/intellij-community has exactly one folder with a build below its root,
    `updater/`, carrying its own Gradle wrapper and its own settings file. It is one helper
    beside a thousand modules that IntelliJ builds with JPS, and measuring it would have
    published a utility's coverage as IntelliJ's. A Gradle build one folder down looks the
    same whether it is the project or a component of it, so this declines to guess at one; a
    pom that aggregates modules is the repository's project saying so.

    SEVERAL folders below it are all of them the repository.
    ityouknow/spring-boot-examples holds sixteen separate projects below its root and
    wuyouzhuguli/SpringAll sixty-four, with no aggregator over any of them. Both were refused
    with "no project-level build", which is false about a repository holding dozens, and
    picking one of them to measure would publish one example's coverage as the repository's.
    Every one is measured instead and the counts are added, which is the same arithmetic a
    multi-module build already gets: each class sits in exactly one of them, and the share of
    the repository's decisions its tests reach is the share over all its code.

    Hidden folders are skipped. A build under `.github` or `.mvn` is tooling for the project
    rather than the project."""
    if any((repo / name).exists() for name in _BUILD_FILES):
        return _separate_builds_below(repo)
    holders = sorted({child for child in repo.iterdir()
                      if child.is_dir() and not child.name.startswith(".")
                      and any((child / name).exists() for name in _BUILD_FILES)})
    if len(holders) != 1:
        return holders
    aggregator = _aggregates(_read_if_written(holders[0] / "pom.xml") or "")
    return holders if aggregator is True else []


# What makes a folder its OWN Gradle build rather than a subproject of the one above it.
# A folder with a build script alone is a subproject; one with a settings file is a build.
_GRADLE_SETTINGS = ("settings.gradle", "settings.gradle.kts")
# How a Gradle settings file names a subproject.
_INCLUDES = "include"


@boundary
def _separate_builds_below(repo: Path) -> list[Path]:
    """The repository's own Gradle builds, when the build AT its root turns out not to be the
    project. Empty in every ordinary case, which is almost every repository.

    realm/realm-java is why. Its root settings file is one line, `rootProject.name =
    'realm-java'`, declaring no subprojects, and its root build script orchestrates releases.
    The project is seven separate Gradle builds below it, each with its own settings file:
    realm/, realm-annotations/, realm-transformer/, gradle-plugin/, examples/,
    library-benchmarks/ and library-build-transformer/. Measured 2026-11-12, where
    `./gradlew testClasses` and `./gradlew compileDebugUnitTestSources` both answered "Task
    not found in root project 'realm-java'" because the root project really has no tasks of
    either name, and neither does any subproject: there are no subprojects.

    Two conditions, and both are needed to keep an ordinary repository out of here. The root's
    own settings file must declare no subproject, because a root that declares them IS the
    multi-project build and the folders below are its parts. And two or more folders below must
    each carry a settings file of their own, because one would be the single-build case this
    module already declines to guess at; read `_builds_below` for why."""
    settings = next((repo / name for name in _GRADLE_SETTINGS if (repo / name).exists()), None)
    if settings is None:
        return []
    if _INCLUDES in (_read_if_written(settings) or ""):
        return []
    below = sorted({child for child in repo.iterdir()
                    if child.is_dir() and not child.name.startswith(".")
                    and any((child / name).exists() for name in _GRADLE_SETTINGS)})
    return below if len(below) > 1 else []


@boundary
def _below_the_root(repo: Path) -> int:
    """How many build files this project keeps somewhere other than its root.

    Asked only when there is none AT the root, and it is the difference between two very
    different repositories. projectlombok/lombok builds with Ant and has no Maven or Gradle
    build anywhere, which is a fact about lombok. wuyouzhuguli/SpringAll and
    ityouknow/spring-boot-examples are collections of separate example projects, each with its
    own pom and no aggregator over them, and both were told "no pom.xml found" about a
    repository holding dozens. A reader who has to clone the repo to tell those apart was
    given a count and no information."""
    return sum(len(list(repo.rglob(name))) for name in _BUILD_FILES)


class JavaBuild(TypedDict):
    """Which build system runs this project, the command that drives it, where it runs, and
    how that system behaves. The row is carried rather than looked up again, so nothing
    downstream has to know the system's name to act on it."""
    system: Literal["maven", "gradle"]
    command: str
    how: BuildSystem
    root: Path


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
def _build_at(root: Path) -> JavaBuild | str:
    """The build that runs in one folder, or the reason there is none to run there.

    Gradle is in this table at all because it used to be refused: fifteen of the thirty-seven
    Java repositories that reported no coverage on 2026-11-05 were refused for being Gradle,
    which measured our harness and not their tests.

    One filesystem read, judged here. Returning the command and the reason as a pair let a
    caller index a command that was None, and two separate reads of the filesystem are two
    answers that can disagree."""
    for system, row in _SYSTEMS.items():
        if not any((root / name).exists() for name in row["build_files"]):
            continue
        command = _command(root, row)
        if command is None:
            return row["missing"]
        # The literal is annotated because the table's keys are plain strings to the type
        # checker, and `system` read out of it widens to str. The cast says what the table's
        # own keys already are, and the test that walks every row holds it.
        found: JavaBuild = {"system": cast('Literal["maven", "gradle"]', system),
                            "command": command, "how": row, "root": root}
        return found
    below = _below_the_root(root)
    return _NO_BUILD + (f"; {below} below it, none of them a project-level build)"
                        if below else ")")


class JavaBuilds(TypedDict):
    """Every build a repository ships, and the folders among its own that could not be built.

    The second half is here because the first is a filter. A repository holding sixty-four
    projects, one of which needs a tool this machine does not carry, would otherwise be
    measured over thirty-three and report a share of the repository's decisions computed from
    part of the repository, with nothing on the row saying so."""
    builds: list[JavaBuild]
    refused: tuple[str, ...]


@boundary
def _builds(repo: Path) -> JavaBuilds | str:
    """Every build this repository ships, or the reason it ships none.

    A list, because a repository is not always one project. Most hold one build, at the root
    or one folder below it; ityouknow/spring-boot-examples holds sixteen and
    wuyouzhuguli/SpringAll sixty-four, each its own Maven project with no aggregator over
    them. Read `_builds_below` for which folders count as the repository's own.

    The refusal is the one the repository root earns, so a repository with nothing to build
    still gets the sentence naming what it would need and counting what it has below the
    root."""
    roots = _builds_below(repo) or [repo]
    found = [(root, _build_at(root)) for root in roots]
    builds = [one for _root, one in found if not isinstance(one, str)]
    if not builds:
        return str(found[0][1])
    return {"builds": builds,
            "refused": tuple(f"{root.name}: {one}" for root, one in found
                             if isinstance(one, str))}



def _measured_below_the_root(repo: Path, build: JavaBuild) -> str:
    """What to add to a result taken from a build that does not sit at the repository root.
    Empty when it does, which is all but two of the panel's Java repositories.

    Said rather than left for the reader to work out. A coverage number from
    `jeecgboot/JeecgBoot/jeecg-boot` is a number about the Java project in that repository and
    not about the Vue front end beside it, and a reader comparing it with a row measured over
    a whole repository has to be able to see the difference."""
    if build["root"] == repo:
        return ""
    return (f"; measured in {build['root'].relative_to(repo).as_posix()}/, the one build below the "
            "repository root")
