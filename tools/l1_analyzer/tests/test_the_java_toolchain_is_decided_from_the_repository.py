"""Which build a Java repository is measured with, and when it cannot be measured at all.

A project that ships its own `./mvnw` or `./gradlew` pins the version it expects, and running
the system tool instead measures a different build than the one the project describes. This is
what makes the audit directory-insensitive: the wrapper in the target repository wins over
whatever happens to be on the machine that launched the analyzer.

Neither decision was held by a test. Java is the least reached of the nine harnesses, and
these are the lines in it that decide anything without running a subprocess.

The refusals matter as much as the choice. A directory with no build at all is told what it
needs, and a project whose build tool is missing is told both ways to supply it. A zero for
either would read as a project whose tests were measured and found wanting.

Gradle used to be refused here. It is measured now, and these tests hold the new answer: the
refusal that remains is for a project with no build file of either kind.
"""

# THE MODULE THAT DECIDES, and not the driver that used to. The build table, the command
# and the build search were read through java_trace while they lived in java_build and
# java_trace imported them. Driving them through the driver drove nothing, and when the
# driver stopped importing one of them these seven tests said the attribute was gone.
import os
import shutil

from l1_analyzer import java_build


def test_a_repository_shipping_its_own_wrapper_is_measured_with_that_wrapper(tmp_path):
    """The wrapper pins the Maven version the project expects, so it wins over the machine's."""
    (tmp_path / "mvnw").write_text("#!/bin/sh\nexec mvn \"$@\"\n")
    row = java_build._SYSTEMS["maven"]
    assert java_build._command(tmp_path, row) == str(tmp_path / "mvnw")


def test_a_repository_with_no_wrapper_falls_back_to_the_machine(tmp_path):
    """Whatever `which mvn` answers, including nothing. The fallback is the machine's Maven
    and the test asserts only that the wrapper is not invented."""
    row = java_build._SYSTEMS["maven"]
    assert java_build._command(tmp_path, row) != str(tmp_path / "mvnw")


def test_a_gradle_repository_shipping_its_own_wrapper_uses_that_wrapper(tmp_path):
    """Pinning matters more for Gradle than for Maven: a build script written for Gradle 6
    does not evaluate under Gradle 8, so the project's own wrapper is the only version that
    can be trusted to read its build."""
    (tmp_path / "gradlew").write_text("#!/bin/sh\nexec gradle \"$@\"\n")
    row = java_build._SYSTEMS["gradle"]
    assert java_build._command(tmp_path, row) == str(tmp_path / "gradlew")


def test_a_gradle_project_is_measured_not_refused(tmp_path):
    (tmp_path / "build.gradle").write_text("plugins { id 'java' }\n")
    (tmp_path / "gradlew").write_text("#!/bin/sh\n")
    found = java_build._builds(tmp_path)
    build = found["builds"][0]
    assert build["system"] == "gradle" and build["command"] == str(tmp_path / "gradlew")


def test_a_kotlin_gradle_project_is_recognised_too(tmp_path):
    (tmp_path / "build.gradle.kts").write_text("plugins { java }\n")
    (tmp_path / "gradlew").write_text("#!/bin/sh\n")
    found = java_build._builds(tmp_path)
    assert not isinstance(found, str) and found["builds"][0]["system"] == "gradle"


def test_maven_wins_when_a_project_carries_both_builds(tmp_path):
    """A project with both builds its releases with Maven and keeps Gradle for something
    else, so the pom decides. Reading Gradle first would measure the side build."""
    (tmp_path / "pom.xml").write_text("<project/>\n")
    (tmp_path / "build.gradle").write_text("plugins { id 'java' }\n")
    (tmp_path / "mvnw").write_text("#!/bin/sh\n")
    (tmp_path / "gradlew").write_text("#!/bin/sh\n")
    found = java_build._builds(tmp_path)
    assert not isinstance(found, str) and found["builds"][0]["system"] == "maven"


def test_a_directory_with_no_build_at_all_is_told_what_it_needs(tmp_path):
    reason = java_build._builds(tmp_path)
    assert isinstance(reason, str)
    assert "pom.xml" in reason and "build.gradle" in reason


def test_a_maven_project_with_no_maven_available_says_so(tmp_path, monkeypatch):
    """The pom is there and the tool is not. The reason names both ways to supply it, so a
    reader knows they can add a wrapper as well as install Maven.

    An empty PATH rather than a replaced `shutil.which`: PATH is the state of the machine,
    which is what a boundary is supposed to read, and a test that replaces the lookup asserts
    against its own fixture."""
    (tmp_path / "pom.xml").write_text("<project/>\n")
    monkeypatch.setenv("PATH", str(tmp_path / "nothing-here"))
    reason = java_build._builds(tmp_path)
    assert isinstance(reason, str)
    assert "mvn" in reason and "mvnw" in reason


def test_a_gradle_project_with_no_gradle_available_says_so(tmp_path, monkeypatch):
    (tmp_path / "build.gradle").write_text("plugins { id 'java' }\n")
    monkeypatch.setenv("PATH", str(tmp_path / "nothing-here"))
    reason = java_build._builds(tmp_path)
    assert isinstance(reason, str)
    assert "gradle" in reason and "gradlew" in reason


def test_a_maven_project_with_maven_on_the_path_is_measurable(tmp_path, monkeypatch):
    """A real executable on a real PATH, found by the real lookup."""
    (tmp_path / "pom.xml").write_text("<project/>\n")
    binaries = tmp_path / "bin"
    binaries.mkdir()
    # shutil.which on Windows only finds names PATHEXT lists; an extensionless `mvn` is
    # invisible there even when it is on PATH.
    mvn = binaries / ("mvn.cmd" if os.name == "nt" else "mvn")
    mvn.write_text("@echo off\n" if os.name == "nt" else "#!/bin/sh\n")
    mvn.chmod(0o755)
    monkeypatch.setenv("PATH", str(binaries))
    build = java_build._builds(tmp_path)["builds"][0]
    # shutil.which on Windows returns the PATHEXT suffix in the case the registry
    # stored it (`.CMD`), not the case the file was written (`.cmd`).
    assert build["system"] == "maven" and build["command"] == shutil.which("mvn")


def test_the_build_is_read_from_the_filesystem_once(tmp_path):
    """One read, judged where it is read. The reason and the command used to come from two
    separate reads of the same directory, with a comment carrying the promise that the two
    agreed, and two reads are two answers that can disagree."""
    import inspect

    source = inspect.getsource(java_build._build_at)
    assert source.count("_command(") == 1
