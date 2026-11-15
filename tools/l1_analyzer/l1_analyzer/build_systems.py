"""Which JVM build system a repository's own build uses, when it is neither Maven nor Gradle.

WHY THERE IS A REGISTRY AND NOT THREE SEPARATE CHECKS. Three repositories in the Paper A
panel are built by something `java_trace` and the panel driver's install step cannot start,
and each needed its own driver: projectlombok/lombok with Apache Ant, openjdk/jdk with make
and jtreg, JetBrains/intellij-community with JPS and Bazel. Both the install step and the
indicator dispatcher have to ask the same question and get the same answer, and a question
asked in two places is a question answered two ways: `csharp_trace` lost a day to exactly
that on 2026-11-12, when L1.19 and L1.20 disagreed about whether one repository had a
buildable test project in the same run on the same clone. So the answer is computed once,
here, and both callers read it.

ORDER MATTERS AND IS STATED RATHER THAN RELIED ON. The most specific recognizer is asked
first. JetBrains/intellij-community ships a root `build.xml` whose two targets print "Using
ant is OBSOLETE" and shell out elsewhere, so an Ant recognizer asked first would take a
repository Ant does not build; the Bazel recognizer, asked before it, sees that repository's
`MODULE.bazel` and claims it. Each recognizer is also written to be specific enough to stand
alone: both require no Maven or Gradle build at the root, and the make-and-jtreg one requires
a `configure`, a `make/Main.gmk` and a jtreg `TEST.ROOT` together. The order is the second
guard, not the only one.

WHAT A REPOSITORY WITH NO DRIVER GETS. Nothing, and that is the point: `driver_for` returns
None, both callers go on doing what they did before, and the 43 Maven and Gradle
repositories this lane shares a machine with never reach this file.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TypedDict

from l1_analyzer import ant_trace, bazel_trace, jtreg_trace
from l1_analyzer.pytest_trace import L1Result


class Driver(TypedDict):
    """One build system this harness can drive, as a table row.

    Functions in a table rather than a module object, because a module satisfies nothing a
    type checker can read: `driver_for` would hand back a ModuleType and every call on it
    would be an attribute nobody had promised. Named functions in a declared record are
    checked at the point the table is written."""

    name: str
    recognises: Callable[[Path], bool]
    coverage: Callable[[Path, float, str | None], L1Result]
    determinism: Callable[[Path, int, float, str | None], L1Result]
    install: Callable[[Path, Path, float], dict[str, object]]


# Most specific first. See the module docstring for why the order is a guard and not the
# mechanism.
DRIVERS: tuple[Driver, ...] = (
    {"name": "make and jtreg",
     "recognises": jtreg_trace.recognises,
     "coverage": jtreg_trace.decision_space_coverage,
     "determinism": jtreg_trace.test_determinism,
     "install": jtreg_trace.install},
    {"name": "Bazel",
     "recognises": bazel_trace.recognises,
     "coverage": bazel_trace.decision_space_coverage,
     "determinism": bazel_trace.test_determinism,
     "install": bazel_trace.install},
    {"name": "Apache Ant",
     "recognises": ant_trace.recognises,
     "coverage": ant_trace.decision_space_coverage,
     "determinism": ant_trace.test_determinism,
     "install": ant_trace.install},
)


def driver_for(repo: Path) -> Driver | None:
    """The driver whose build system this repository uses, or None for every other repository.

    None rather than a default driver. A repository nothing here recognises is one the Maven
    and Gradle lane already measures, and handing it to a driver that would run the wrong
    build tool is how a harness comes to publish a refusal about a project that builds
    fine."""
    return next((one for one in DRIVERS if one["recognises"](repo)), None)
