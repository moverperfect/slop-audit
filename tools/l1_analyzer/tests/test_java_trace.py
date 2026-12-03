"""The Java runtime harness (L1.19 JaCoCo branch coverage, L1.20 Surefire random-order
determinism), tested at the two points where it is a pure function of its input.

What this file used to contain, and why it does not: eight tests that stubbed `_maven` and
`_run_untrusted`, fed `decision_space_coverage` and `test_determinism` a JaCoCo report and a
Surefire summary the test itself had written, and asserted the numbers back out. They proved
that the module returns what the test handed it. If Maven changed its output wording or
JaCoCo changed its report layout, every one of them stayed green while the harness broke in
the field. One of them, a `_maven` stub in the Gradle case, was verified dead: the module
returns the Gradle refusal before `_maven` is ever called.

The cause was module shape, not test care. `decision_space_coverage` probed the JDK, ran
`mvn test jacoco:report`, located the report, parsed it and decided the band inside one
function, so there was no value to assert against and a fake was the only way in. That
extraction is now done: `_coverage_verdict` and `_determinism_verdict` take plain values and
return the L1Result, so the bands, the not-run guard, the coverage-missing n/a and the
per-seed failure reason are asserted below as values, with no stub anywhere in this file.
"""

import os
import pathlib

import pytest
from l1_analyzer import incomplete, java_build, java_host, java_suite, java_trace
from l1_analyzer.boundary import boundary


def _branch_xml(covered: int, missed: int) -> str:
    """A JaCoCo report carrying an INSTRUCTION counter and a BRANCH counter. Real report
    layout, so ElementTree parses it the way it parses Maven's own output."""
    return (f'<report name="x"><counter type="INSTRUCTION" missed="1" covered="9"/>'
            f'<counter type="BRANCH" missed="{missed}" covered="{covered}"/></report>')


# --- JaCoCo BRANCH-counter parsing --------------------------------------------

@pytest.mark.parametrize("covered,missed", [(12, 7), (95, 5), (40, 60), (0, 0)])
def test_branch_totals_reads_the_report_level_branch_counter(covered, missed):
    assert java_trace._branch_totals(_branch_xml(covered, missed)) == (covered, missed)


def test_branch_totals_ignores_the_instruction_counter():
    # The INSTRUCTION counter in the sample carries 9 covered and 1 missed. Reading the first
    # counter rather than the BRANCH one would return those numbers instead.
    assert java_trace._branch_totals(_branch_xml(12, 7)) == (12, 7)


def test_branch_totals_returns_zeroes_when_the_report_has_no_branch_counter():
    # A project with no branches to cover, and a report whose BRANCH counter never appeared,
    # produce the same (0, 0). The module cannot tell them apart, and neither can a reader of
    # the number. Recorded here because the conflation is real, not because it is right.
    xml = '<report name="x"><counter type="INSTRUCTION" missed="1" covered="9"/></report>'
    assert java_trace._branch_totals(xml) == (0, 0)


# --- the not-run guard --------------------------------------------------------

def test_ran_tests_detects_execution():
    assert java_trace._ran_tests("Tests run: 5, Failures: 0, Errors: 0")
    assert not java_trace._ran_tests("[ERROR] COMPILATION ERROR : cannot find symbol")


# --- the L1.19 verdict, extracted so it can be asserted without faking a build -------------
#
# Written before `_coverage_verdict` exists. The deleted tests proved this band table only
# through a replaced `_run_untrusted`, so Maven could have been invoked with the wrong goals
# in the wrong directory under the wrong JDK and every one of them would still have passed.
# The claims they defended are real and are restated here as values.

def test_a_completed_build_yields_the_covered_share_and_its_band():
    r = java_trace._coverage_verdict((38, 2), 0, "openjdk 21.0.2", 300.0, "", None, a_test_ran=True)
    assert r["value"] == 95.0 and r["band"] == "Healthy"
    assert "38/40 decision branches" in r["details"]
    assert "suite passed" in r["details"] and "openjdk 21.0.2" in r["details"]


def test_a_failing_but_valid_build_is_still_measured():
    # A non-zero exit means tests ran and some failed, which is a real coverage reading.
    r = java_trace._coverage_verdict((7, 3), 1, "openjdk 21", 300.0, "", None, a_test_ran=True)
    assert r["value"] == 70.0 and r["band"] == "Not Healthy"
    assert "suite exit 1" in r["details"]


def test_the_coverage_band_boundaries_follow_the_spec():
    def band(covered, missed):
        return java_trace._coverage_verdict((covered, missed), 0, "j", 300.0, "", None, a_test_ran=True)["band"]
    assert band(95, 5) == "Healthy"          # above 90
    assert band(90, 10) == "Not Healthy"     # 90 exactly is not above 90
    assert band(60, 40) == "Not Healthy"     # 60 exactly is the floor
    assert band(59, 41) == "Slop"            # just under the floor


def test_a_timed_out_build_is_named_rather_than_scored():
    r = java_trace._coverage_verdict((38, 2), 124, "j", 300.0, "", None, a_test_ran=True)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "timed out" in r["details"]


def test_nothing_recorded_blames_the_suite_not_a_missing_plugin():
    # Nothing recorded means the suite never ran a line of this project's code, NOT that
    # coverage is 0, and no longer that the plugin is missing: this harness attaches the agent
    # itself, so JaCoCo is present in every build it runs. The reason had to change with the
    # mechanism, or a reader would read "needs the JaCoCo plugin" off a project that had it
    # supplied and go configure something that was already configured.
    r = java_trace._coverage_verdict(None, 0, "j", 300.0, "", None, a_test_ran=True)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "JaCoCo" in r["details"] and "executed none of this project's compiled classes" in r["details"]
    assert "needs the JaCoCo plugin" not in r["details"]


def test_zero_enumerable_branches_is_absent_not_zero_percent():
    # A share of no branches is absent. 0.0 here would band Slop and read as measured.
    r = java_trace._coverage_verdict((0, 0), 0, "j", 300.0, "", None, a_test_ran=True)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "zero BRANCH" in r["details"]


# --- the refusals that decide a project cannot be measured here ---------------------------

def test_a_gradle_project_is_measured_rather_than_refused(tmp_path):
    # It used to be refused by name, and fifteen of the thirty-seven Java repositories that
    # reported no coverage on 2026-11-05 were refused for exactly this. The refusal measured
    # our harness, not their tests.
    (tmp_path / "build.gradle").write_text("plugins { id 'java' }\n")
    (tmp_path / "gradlew").write_text("#!/bin/sh\n")
    assert java_build._builds(tmp_path)["builds"][0]["system"] == "gradle"


def test_a_kotlin_dsl_gradle_project_is_measured_too(tmp_path):
    (tmp_path / "build.gradle.kts").write_text("plugins { java }\n")
    (tmp_path / "gradlew").write_text("#!/bin/sh\n")
    assert java_build._builds(tmp_path)["builds"][0]["system"] == "gradle"


def test_a_project_with_no_build_file_at_all_is_told_what_it_needs(tmp_path):
    reason = java_build._builds(tmp_path)
    assert isinstance(reason, str) and "pom.xml" in reason and "build.gradle" in reason
    assert "below it" not in reason, "there is nothing below it either"


def test_every_project_in_a_collection_of_examples_is_measured(tmp_path):
    # wuyouzhuguli/SpringAll and ityouknow/spring-boot-examples hold dozens of separate
    # example projects, each with its own pom and no aggregator over them. Both were told
    # "no project-level build", which is false about a repository holding dozens, and picking
    # one of them would publish one example's coverage as the repository's. Every one is
    # measured and the counts are added.
    for name in ("chapter1", "chapter2"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "pom.xml").write_text("<project/>")
        (tmp_path / name / "mvnw").write_text("#!/bin/sh\n")
    found = java_build._builds(tmp_path)
    assert not isinstance(found, str), found
    assert [build["root"].name for build in found["builds"]] == ["chapter1", "chapter2"]
    note = java_build._footnotes(tmp_path, found)
    assert "2 separate builds" in note and "chapter1/" in note


def test_a_folder_in_a_collection_that_cannot_be_built_is_named(tmp_path):
    # A share of the repository's decisions computed over part of the repository has to say
    # which part. Nothing else on the row would show it.
    for name in ("chapter1", "chapter2"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "pom.xml").write_text("<project/>")
        (tmp_path / name / "mvnw").write_text("#!/bin/sh\n")
    found = {"builds": java_build._builds(tmp_path)["builds"][:1],
             "refused": ("chapter2: needs Maven (mvn) on PATH or a ./mvnw wrapper in the repo",)}
    note = java_build._footnotes(tmp_path, found)
    assert "1 of this repository's 2 builds could not be run" in note
    assert "chapter2:" in note


def test_a_root_build_that_declares_no_subproject_is_not_the_project(tmp_path):
    # realm/realm-java's root settings file is one line naming the root project, and its root
    # build script orchestrates releases. The project is seven separate Gradle builds below
    # it, each with its own settings file, so `gradlew testClasses` answered "Task not found
    # in root project 'realm-java'" truthfully: the root really has no such task and there are
    # no subprojects to look in.
    (tmp_path / "settings.gradle").write_text("rootProject.name = 'realm-java'\n")
    (tmp_path / "build.gradle").write_text("// release orchestration\n")
    for name in ("realm", "realm-annotations", "examples"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "settings.gradle").write_text("")
        (tmp_path / name / "build.gradle").write_text("")
    found = java_build._builds_below(tmp_path)
    assert [p.name for p in found] == ["examples", "realm", "realm-annotations"]


def test_a_root_that_declares_its_subprojects_is_the_project(tmp_path):
    # The ordinary multi-project build. GoogleContainerTools/jib declares nine subprojects in
    # its root settings file, and those are its parts rather than nine separate builds.
    (tmp_path / "settings.gradle").write_text('include ":core"\ninclude ":cli"\n')
    (tmp_path / "build.gradle").write_text("")
    for name in ("core", "cli"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "build.gradle").write_text("")
    assert java_build._builds_below(tmp_path) == []


def test_one_separate_build_below_a_bare_root_is_not_guessed_at(tmp_path):
    # One is the single-build case this module declines to guess at, for the reason
    # JetBrains/intellij-community gives: a build one folder down looks the same whether it is
    # the project or one helper beside it.
    (tmp_path / "settings.gradle").write_text("rootProject.name = 'x'\n")
    (tmp_path / "build.gradle").write_text("")
    (tmp_path / "helper").mkdir()
    (tmp_path / "helper" / "settings.gradle").write_text("")
    (tmp_path / "helper" / "build.gradle").write_text("")
    assert java_build._builds_below(tmp_path) == []


def test_a_hidden_folder_is_not_one_of_the_repositorys_projects(tmp_path):
    # A build under .github or .mvn is tooling for the project rather than the project.
    for name in (".github", "app", "tools"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "pom.xml").write_text("<project/>")
    assert [p.name for p in java_build._builds_below(tmp_path)] == ["app", "tools"]


def test_the_one_maven_project_below_the_root_is_measured(tmp_path):
    # jeecgboot/JeecgBoot ships its Java project in jeecg-boot/ and its front end beside it,
    # and was refused with "no pom.xml at the repo root" about a repository holding one.
    (tmp_path / "jeecg-boot").mkdir()
    (tmp_path / "jeecg-boot" / "pom.xml").write_text(
        "<project><modules><module>core</module></modules></project>")
    (tmp_path / "jeecg-boot" / "mvnw").write_text("#!/bin/sh\n")
    (tmp_path / "jeecgboot-vue3").mkdir()
    found = java_build._builds(tmp_path)
    assert not isinstance(found, str), found
    assert [build["root"] for build in found["builds"]] == [tmp_path / "jeecg-boot"]
    assert "measured in jeecg-boot/" in java_build._footnotes(tmp_path, found)


def test_one_gradle_build_below_the_root_is_not_the_project(tmp_path):
    # JetBrains/intellij-community has exactly one folder with a build below its root,
    # updater/, carrying its own wrapper and settings file. It is one helper beside a thousand
    # modules built with JPS, and measuring it would publish a utility's coverage as
    # IntelliJ's.
    (tmp_path / "updater").mkdir()
    (tmp_path / "updater" / "build.gradle.kts").write_text("plugins { java }")
    (tmp_path / "updater" / "settings.gradle.kts").write_text('rootProject.name = "updater"')
    (tmp_path / "platform").mkdir()
    reason = java_build._builds(tmp_path)
    assert isinstance(reason, str) and "at the repo root" in reason


def test_a_leaf_pom_below_the_root_is_not_the_project(tmp_path):
    # A pom that aggregates nothing is one component, and a component's coverage published as
    # the repository's is a false row.
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "pom.xml").write_text("<project><artifactId>one</artifactId></project>")
    assert java_build._builds_below(tmp_path) == []


def test_a_build_at_the_root_is_never_looked_past(tmp_path):
    (tmp_path / "pom.xml").write_text("<project/>")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "pom.xml").write_text(
        "<project><modules><module>x</module></modules></project>")
    assert java_build._builds_below(tmp_path) == []


def test_a_project_that_ships_with_its_tests_off_says_so(tmp_path):
    # Passing Maven's three skip properties as false buys a reading from a project whose own
    # build runs no tests, and costs the reader the ability to see that it does not. Both
    # facts belong on the row. xuxueli/xxl-job sets maven.test.skip in its root pom.
    (tmp_path / "pom.xml").write_text(
        "<project><properties><maven.test.skip>true</maven.test.skip></properties></project>")
    note = java_build._tests_switched_off_note(tmp_path)
    assert "does not run its tests" in note and "pom.xml" in note


def test_a_profile_is_not_the_projects_own_build(tmp_path):
    # A profile applies only when something activates it, and this reader activates nothing.
    (tmp_path / "pom.xml").write_text(
        "<project><profiles><profile><properties>"
        "<maven.test.skip>true</maven.test.skip>"
        "</properties></profile></profiles></project>")
    assert java_build._tests_switched_off_note(tmp_path) == ""


def test_a_project_that_runs_its_own_tests_gets_no_note(tmp_path):
    # A note that appears on every row is one a reader learns to skip.
    (tmp_path / "pom.xml").write_text("<project><properties/></project>")
    assert java_build._tests_switched_off_note(tmp_path) == ""


def test_gradles_cache_location_reaches_the_build(monkeypatch):
    # environment.py hands a child GOCACHE, CARGO_HOME, NUGET_PACKAGES and MAVEN_OPTS and has
    # no entry for Gradle's, so a Gradle build this harness starts ignored GRADLE_USER_HOME
    # and wrote 17 GB into $HOME/.gradle on a root filesystem at 92 per cent.
    monkeypatch.delenv("GRADLE_USER_HOME", raising=False)
    assert java_host._caches() == {}
    monkeypatch.setenv("GRADLE_USER_HOME", "/mnt/bigdisk/caches/gradle")
    assert java_host._caches() == {"GRADLE_USER_HOME": "/mnt/bigdisk/caches/gradle"}


def test_the_init_script_attaches_lazily(tmp_path):
    # The eager form realizes every Test task the moment it is called and every task
    # registered after it, and it is called while the project is still applying its own
    # plugins. apple/pkl stopped building: "Failed to apply plugin 'org.jetbrains.kotlin.jvm'
    # > Gradle#projectsEvaluated(Action) on build ':' cannot be executed in the current
    # context". Bisected on 2026-11-11; the lazy form builds it.
    script = java_trace._gradle_init(tmp_path / java_suite._PROBE, randomize=False)
    assert "configureEach(attach)" in script
    assert "MissingMethodException" in script, "an old wrapper needs the eager fallback"


def test_the_projects_own_log_is_not_the_builds_diagnosis():
    # alibaba/canal's suite prints Spring's DEBUG log, and one of those lines carries
    # `testException = [null]`, which matches the word `Exception`. The refusal for a project
    # whose tests wrote no report quoted a Spring context dump as the reason.
    chatter = ("22:52:43.337 [pool-1-thread-8] DEBUG org.springframework.test.context - "
               "Before test class: context [testException = [null]]")
    assert java_host._labelled([chatter]) == []
    assert java_host._labelled(["[ERROR] Failed to execute goal surefire:test"]) == [
        "[ERROR] Failed to execute goal surefire:test"]


def test_each_build_system_has_its_own_randomization():
    # Both systems randomize now, in two different places, and each row says where. Until
    # 2026-11-11 Gradle's was None and 29 of the panel's 75 Java repositories reported
    # "test-order randomization is not implemented for gradle in this harness" for L1.20.
    assert java_build._SYSTEMS["maven"]["randomized"] == ("-Dsurefire.runOrder=random",)
    # A SYSTEM property, because `-P` reaches only the build Gradle was invoked on and an
    # init script is applied to buildSrc and to every included build as well. skylot/jadx has
    # a buildSrc with its own settings file and its whole measurement failed on that.
    assert java_build._SYSTEMS["gradle"]["randomized"] == (), (
        "Gradle randomizes from the init script's own text, not from the command line")
    # And each names the source, because a reader of a 5/5 row cannot otherwise tell what was
    # shuffled: Surefire shuffles classes for any provider, and Jupiter's orderers reach
    # Jupiter alone.
    assert java_build._SYSTEMS["maven"]["engine_required"] is None
    assert java_build._SYSTEMS["gradle"]["engine_required"] == (
        "JUnitPlatformOptions", "junit-jupiter-engine")
    for row in java_build._SYSTEMS.values():
        assert row["order_source"]


def test_a_gradle_project_on_junit_4_is_refused_rather_than_reported(tmp_path):
    # The two properties the init script sets reach JUnit Jupiter and nothing else, so a
    # project whose test tasks all run on JUnit 4 would be measured five times in one order
    # and reported as five randomized runs. It is refused instead, and the refusal quotes
    # what Gradle said about each task.
    build = {"system": "gradle", "command": "gradlew", "how": java_build._SYSTEMS["gradle"],
             "root": tmp_path}
    (tmp_path / java_suite._PROBE).write_text(
        "declared\t:core:test\ndeclared\t:api:test\n"
        "ran\t:core:test\tJUnitOptions_Decorated\tno-jupiter-engine\n"
        "ran\t:api:test\tJUnitOptions_Decorated\tno-jupiter-engine\n")
    refusal = java_trace._order_not_randomized(build, tmp_path)
    assert "no Gradle test task in this project runs on JUnit Jupiter" in refusal
    assert "JUnitOptions_Decorated" in refusal


def test_the_platform_alone_is_not_jupiter(tmp_path):
    # A project can run JUnit 4 tests through the platform's vintage engine, which configures
    # the same JUnitPlatformOptions, and a Jupiter ClassOrderer orders the classes of its own
    # engine and no others. Reading the options alone would report five runs of one order as
    # five randomized ones.
    build = {"system": "gradle", "command": "gradlew", "how": java_build._SYSTEMS["gradle"],
             "root": tmp_path}
    (tmp_path / java_suite._PROBE).write_text(
        "declared\t:core:test\n"
        "ran\t:core:test\tJUnitPlatformOptions_Decorated\tno-jupiter-engine\n")
    assert "runs on JUnit Jupiter" in java_trace._order_not_randomized(build, tmp_path)


def test_the_same_failure_in_every_run_is_said_rather_than_left_as_a_zero():
    # A bare "0 of 5 randomized-order runs passed cleanly" reads as a suite in chaos.
    # apple/pkl is the opposite: 5204 tests in every seed with the same single failure each
    # time, which is one broken test and a suite that does not vary with the order.
    same = [frozenset({"p.ATest.one"})] * 5
    said = java_trace._same_tests_every_run(same)
    assert "the same 1 test(s) failed in every run" in said
    assert "p.ATest.one" in said


def test_a_different_failure_each_run_is_not_called_the_same_one():
    varied = [frozenset({"p.ATest.one"}), frozenset({"p.BTest.two"})]
    assert java_trace._same_tests_every_run(varied) == ""


def test_one_failing_run_is_not_a_pattern():
    # One run agreeing with itself says nothing about the order.
    assert java_trace._same_tests_every_run([frozenset({"p.ATest.one"}), frozenset()]) == ""


def test_no_failures_at_all_adds_nothing():
    assert java_trace._same_tests_every_run([frozenset(), frozenset()]) == ""


def test_the_failing_test_names_come_from_the_reports(tmp_path):
    build = {"system": "maven", "command": "mvn", "how": java_build._SYSTEMS["maven"],
             "root": tmp_path}
    reports = tmp_path / "target" / "surefire-reports"
    reports.mkdir(parents=True)
    (reports / "TEST-p.ATest.xml").write_text(
        '<testsuite tests="2" failures="1" errors="0" skipped="0">'
        '<testcase classname="p.ATest" name="ok"/>'
        '<testcase classname="p.ATest" name="broken"><failure>boom</failure></testcase>'
        "</testsuite>")
    assert java_trace._tests_that_failed(tmp_path, build) == frozenset({"p.ATest.broken"})


def _a_run(**kw):
    """One Ran record, with the fields a reader of these tests does not care about filled."""
    base = {"root": pathlib.Path("/r"), "produced": [], "classes": [], "said": "",
            "returncode": 1, "a_test_ran": True, "tests_failed": True, "stepped": ""}
    base.update(kw)
    return base


def test_the_repository_budget_is_eight_hours_unless_a_run_asks_otherwise(monkeypatch):
    """The per-build bound is the honest bound on one suite; this stops sixty-four of them
    multiplying it. wuyouzhuguli/SpringAll ships 64 separate builds, so at the published five
    seeds one row of 300 is 384 build executions."""
    monkeypatch.delenv(java_suite._BUDGET_VARIABLE, raising=False)
    assert java_trace._repository_budget() == 28800.0
    monkeypatch.setenv(java_suite._BUDGET_VARIABLE, "3600")
    assert java_trace._repository_budget() == 3600.0


def test_a_repository_budget_that_is_not_a_number_of_seconds_is_refused(monkeypatch):
    monkeypatch.setenv(java_suite._BUDGET_VARIABLE, "overnight")
    try:
        java_trace._repository_budget()
    except incomplete.IncompleteCode as refusal:
        assert java_suite._BUDGET_VARIABLE in str(refusal)
    else:
        raise AssertionError("a value that is not a number of seconds was accepted")


def test_the_budget_never_bites_a_single_project_repository():
    """Eight hours is above anything a single-project repository can reach, which is what
    makes it safe: at the published five seeds it makes six suite runs, each bounded by the
    per-build hour, so six hours is its ceiling."""
    published_seeds, per_build_hour = 5, 3600.0
    ceiling = (published_seeds + 1) * per_build_hour
    assert ceiling < java_trace._repository_budget()


def test_the_budget_says_how_many_builds_it_measured_and_how_many_it_did_not():
    said = java_trace._over_budget(11, ["spring-boot-mybatis", "spring-boot-redis"], 28800.0)
    assert "11 of this repository's 13 builds were measured" in said
    assert "28800s budget ran out" in said
    assert "spring-boot-mybatis" in said


def test_a_repository_inside_its_budget_says_nothing_about_it():
    assert java_trace._over_budget(16, [], 28800.0) == ""


def test_the_retry_looks_only_at_older_jdks(monkeypatch, tmp_path):
    # The driver tries the newest runtime a project's declared release permits and stops at
    # the first that COMPILES, so a suite that then fails to execute wants something older.
    # nostra13/Android-Universal-Image-Loader compiled under 11 and its tests run only on 8.
    for major in (8, 11, 17):
        home = tmp_path / f"jdk-{major}"
        (home / "bin").mkdir(parents=True)
        (home / "bin" / "java").write_text("#!/bin/sh\n")
        monkeypatch.setenv(f"JAVA_{major}_HOME", str(home))
    using = tmp_path / "temurin-11-jdk-amd64"
    (using / "bin").mkdir(parents=True)
    older = java_trace._older_jdks({"JAVA_HOME": str(using)})
    assert [major for major, _home in older] == [8], older


def test_the_retry_reads_the_environment_and_never_globs(monkeypatch, tmp_path):
    # The JDK list has one owner: run_panel exports JAVA_<n>_HOME for the JDKs it found and
    # environment.PASSED_THROUGH carries the names here. A second glob would be a second owner.
    for name in list(os.environ):
        if name.startswith("JAVA_") and name.endswith("_HOME"):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("JAVA_HOME", str(tmp_path / "temurin-21-jdk-amd64"))
    assert java_trace._older_jdks({}) == []


def test_a_refusal_is_never_retried_under_another_jdk():
    # A suite that never ran, a build that wrote no classes, a report nobody could read: all
    # the same under every runtime, and none of them worth a second suite execution.
    settled = java_trace._settled(java_trace._na("the suite ran no tests"))
    assert settled["reached_nothing"] is False


def test_zero_covered_with_every_test_failing_is_not_a_verdict():
    # nostra13/Android-Universal-Image-Loader pins robolectric 3.0-rc3, a 2015 release
    # candidate. Under the JDK 11 this harness chose, all 7 of its tests died in
    # ExceptionInInitializerError at android.os.Build$VERSION, giving 0 of 2628 branches and
    # a band of Slop. Under JDK 8 the same 7 tests pass. The install accepted 11 because the
    # test sources compile under it, and compiling is not running.
    said = java_trace._reached_nothing([_a_run()], (0, 2628))
    assert "did not execute the code" in said
    assert "2628 branches" in said


def test_a_suite_that_passes_and_covers_nothing_is_not_the_retry_case():
    # A real finding, and a different one: tests that run, pass, and reach no branch. Another
    # JDK cannot help a suite that already passes, so `_nothing_was_watching` answers it and
    # this function stays out of it.
    assert java_trace._reached_nothing(
        [_a_run(returncode=0, tests_failed=False)], (0, 2628)) == ""


def _passed():
    return _a_run(returncode=0, tests_failed=False)


def test_a_passing_suite_that_covered_no_line_measured_nothing():
    """nostra13/Android-Universal-Image-Loader under JDK 8 on 2026-11-12: its tests run and
    pass, and JaCoCo recorded 0 of 2628 branches and 0 of 6850 lines. 0.0 per cent would say
    their tests reach none of their own code, and what happened is that Robolectric's
    classloader redefined the classes the report was built from."""
    said = java_trace._nothing_was_watching([_passed()], (0, 2628), (0, 6850))
    assert "2628 branches" in said and "6850 lines" in said
    assert "nothing was watching" in said


def test_a_suite_that_covered_lines_but_no_branch_is_a_reading():
    # Zero branches with lines covered is a project whose tests reach code that does not
    # branch, which is a measurement and not a blind agent.
    assert java_trace._nothing_was_watching([_passed()], (0, 2628), (41, 6850)) == ""


def test_a_zero_from_failing_tests_belongs_to_the_other_rule():
    # Every test that ran also failed: that is the case worth another JDK, and this rule must
    # not swallow it by refusing first.
    assert java_trace._nothing_was_watching([_a_run()], (0, 2628), (0, 6850)) == ""


def test_a_suite_that_ran_no_test_is_not_this_case():
    # No test ran at all already has its own refusal, which names the reports it looked for.
    assert java_trace._nothing_was_watching(
        [_a_run(a_test_ran=False, tests_failed=False)], (0, 2628), (0, 6850)) == ""


def test_a_share_above_zero_is_a_reading_however_it_ended():
    assert java_trace._reached_nothing([_a_run()], (5, 2628)) == ""


def test_one_build_failing_among_several_that_passed_keeps_the_band():
    # Only when EVERY build that ran tests also failed them. One failing build beside one
    # that passed is an ordinary partial failure, which other rules already describe.
    runs = [_a_run(), _a_run(returncode=0, tests_failed=False)]
    assert java_trace._reached_nothing(runs, (0, 2628)) == ""


def test_nothing_to_cover_is_not_this_case():
    assert java_trace._reached_nothing([_a_run()], (0, 0)) == ""


def test_the_clock_names_the_build_it_stopped():
    # The bound is PER BUILD, so "the suite timed out" says nothing about which suite when a
    # repository ships sixteen. ityouknow/spring-boot-examples is sixteen separate builds, one
    # of them a Spring Boot aggregator over about thirty modules, and the row said only "test
    # suite timed out ... It was allowed 3600s" while fifteen builds had finished.
    ran = [{"root": pathlib.Path("/r/2.x"), "produced": [], "classes": [], "said": "",
            "returncode": 124, "a_test_ran": False},
           {"root": pathlib.Path("/r/hello"), "produced": [], "classes": [], "said": "",
            "returncode": 0, "a_test_ran": True}]
    said = java_trace._timed_out_builds(ran, 3600.0)
    assert "1 of this repository's 2 builds was stopped by the clock" in said
    assert "each allowed 3600s of its own" in said
    assert "2.x" in said


def test_no_build_stopped_by_the_clock_says_nothing():
    ran = [{"root": pathlib.Path("/r/a"), "produced": [], "classes": [], "said": "",
            "returncode": 1, "a_test_ran": True}]
    assert java_trace._timed_out_builds(ran, 3600.0) == ""


def test_a_repository_part_of_which_ran_no_tests_gets_no_band():
    # realm/realm-java ships seven separate Gradle builds; six ran no tests and the seventh
    # covered 0 of 54 branches, and that banded Slop: a verdict on a project measured over
    # about one per cent of itself. The prose said so beside the band, which is what a reader
    # scanning a column of bands never sees.
    ran = [{"root": pathlib.Path("/a"), "produced": [], "classes": [], "said": "",
            "returncode": 0, "a_test_ran": True},
           {"root": pathlib.Path("/b"), "produced": [], "classes": [], "said": "",
            "returncode": 0, "a_test_ran": False}]
    said = java_trace._partly_silent(ran)
    assert "1 of this repository's 2 builds ran no tests" in said


def test_one_build_that_ran_its_tests_is_not_partly_silent():
    ran = [{"root": pathlib.Path("/a"), "produced": [], "classes": [], "said": "",
            "returncode": 0, "a_test_ran": True}]
    assert java_trace._partly_silent(ran) == ""


def test_the_record_asks_the_task_graph_and_not_the_whole_build(tmp_path):
    # `gradle test` runs the `test` lifecycle task and nothing else, while a project may
    # register Test tasks that `test` never depends on. apple/pkl has 212 of them and `test`
    # asks for 59, so reading every Test task the build HAS made 153 of them "never ran" and
    # withheld both of pkl's bands after it had read 73.8 per cent and a clean 0 of 5.
    script = java_trace._gradle_init(tmp_path / java_suite._PROBE, randomize=False)
    assert "gradle.taskGraph.whenReady" in script
    assert "graph.allTasks" in script
    assert "projectsEvaluated" not in script, "that read the build and not the invocation"
    assert "org.gradle.api.tasks.testing.Test" in script, "fully qualified, to always resolve"


def test_a_module_with_no_tests_is_not_a_task_that_could_not_run(tmp_path):
    # A Gradle Test task with no tests in its module is reported NO-SOURCE and never
    # executed, so it writes no line and looks exactly like one that could not run.
    # pxb1988/dex2jar is nine test tasks of which two belong to modules with no tests; its
    # suite PASSED and L1.20 was still withheld as an incomplete measurement.
    (tmp_path / java_suite._PROBE).write_text(
        "declared\t:core:test\ndeclared\t:empty:test\n"
        "ran\t:core:test\tJUnitPlatformOptions\tjunit-jupiter-engine-5.10.2.jar\n")
    (tmp_path / "core" / "build" / "classes" / "java" / "test").mkdir(parents=True)
    (tmp_path / "empty").mkdir()
    ran = java_trace._recorded(tmp_path, java_trace._RAN)
    assert java_trace._test_tasks_missing(tmp_path, ran, tmp_path) == ""


def test_an_empty_class_directory_is_not_tests_either(tmp_path):
    # Maven and Gradle both create the directory for a module with no tests in it, so the
    # directory existing is not the evidence; a class file in it is.
    (tmp_path / java_suite._PROBE).write_text(
        "declared\t:core:test\ndeclared\t:empty:test\n"
        "ran\t:core:test\tJUnitPlatformOptions\tjunit-jupiter-engine-5.10.2.jar\n")
    (tmp_path / "empty" / "build" / "classes" / "java" / "test").mkdir(parents=True)
    ran = java_trace._recorded(tmp_path, java_trace._RAN)
    assert java_trace._test_tasks_missing(tmp_path, ran, tmp_path) == ""


def test_a_band_over_part_of_a_suite_is_withheld(tmp_path):
    # Five clean runs of the test tasks that started says nothing about the ones that did not,
    # and a caveat beside a clean band is read as a clean band by anyone scanning a column of
    # them. The count still goes out, because a repair pass needs to know the suite executed.
    (tmp_path / java_suite._PROBE).write_text(
        "declared\t:core:test\ndeclared\t:api:test\n"
        "ran\t:core:test\tJUnitPlatformOptions\tjunit-jupiter-engine-5.10.2.jar\n")
    (tmp_path / "api" / "build" / "classes" / "java" / "test" / "p").mkdir(parents=True)
    (tmp_path / "api" / "build" / "classes" / "java" / "test" / "p" / "T.class").write_bytes(
        b"\xca\xfe\xba\xbe")
    ran = java_trace._recorded(tmp_path, java_trace._RAN)
    assert java_trace._test_tasks_missing(tmp_path, ran, tmp_path) == (
        "1 of 2 never ran: :api:test")


def test_a_band_stands_when_every_declared_task_ran(tmp_path):
    (tmp_path / java_suite._PROBE).write_text(
        "declared\t:core:test\n"
        "ran\t:core:test\tJUnitPlatformOptions\tjunit-jupiter-engine-5.10.2.jar\n")
    ran = java_trace._recorded(tmp_path, java_trace._RAN)
    assert java_trace._test_tasks_missing(tmp_path, ran, tmp_path) == ""


def test_a_record_with_tasks_missing_is_our_failure_and_not_their_engine(tmp_path):
    # LMAX-Exchange/disruptor was refused as a project off Jupiter on 2026-11-11 and read 5 of
    # 5 with the orderers reaching every task it has on 2026-11-12. The older reading was
    # taken while this harness handed Gradle an init script it had to compile afresh every
    # run; a build that stops early writes a record of the tasks that happened to start, and
    # the refusal read that as a fact about their engine.
    build = {"system": "gradle", "command": "gradlew", "how": java_build._SYSTEMS["gradle"],
             "root": tmp_path}
    (tmp_path / java_suite._PROBE).write_text(
        "declared\t:core:test\ndeclared\t:api:test\n"
        "ran\t:core:test\tJUnitOptions_Decorated\tno-jupiter-engine\n")
    # :api:test's module compiled test classes, so the task could have run and did not.
    (tmp_path / "api" / "build" / "classes" / "java" / "test" / "p").mkdir(parents=True)
    (tmp_path / "api" / "build" / "classes" / "java" / "test" / "p" / "T.class").write_bytes(
        b"\xca\xfe\xba\xbe")
    refusal = java_trace._order_not_randomized(build, tmp_path)
    assert "did not complete" in refusal, refusal
    assert "1 of 2 never ran: :api:test" in refusal, refusal
    assert "JUnit Jupiter" not in refusal, "it must not blame their engine"


def test_every_declared_task_running_is_a_fact_about_their_build(tmp_path):
    # The other side of it: when every task the build has started and none showed Jupiter,
    # the project runs on JUnit 4 and the refusal says so.
    build = {"system": "gradle", "command": "gradlew", "how": java_build._SYSTEMS["gradle"],
             "root": tmp_path}
    (tmp_path / java_suite._PROBE).write_text(
        "declared\t:core:test\n"
        "ran\t:core:test\tJUnitOptions_Decorated\tno-jupiter-engine\n")
    refusal = java_trace._order_not_randomized(build, tmp_path)
    assert "runs on JUnit Jupiter" in refusal and "did not complete" not in refusal


def test_a_build_that_declared_nothing_is_not_read_as_having_run_everything(tmp_path):
    # A build that never reached projectsEvaluated wrote no declared lines. Reading that
    # silence as "every task ran" is the reading these tests exist to stop, so the engine
    # refusal still stands on the ran lines alone and says nothing it cannot know.
    build = {"system": "gradle", "command": "gradlew", "how": java_build._SYSTEMS["gradle"],
             "root": tmp_path}
    (tmp_path / java_suite._PROBE).write_text(
        "ran\t:core:test\tJUnitOptions_Decorated\tno-jupiter-engine\n")
    assert java_trace._recorded(tmp_path, java_trace._DECLARED) == []
    assert "runs on JUnit Jupiter" in java_trace._order_not_randomized(build, tmp_path)


def test_one_test_task_on_jupiter_is_enough_to_randomize(tmp_path):
    build = {"system": "gradle", "command": "gradlew", "how": java_build._SYSTEMS["gradle"],
             "root": tmp_path}
    (tmp_path / java_suite._PROBE).write_text(
        "declared\t:core:test\ndeclared\t:api:test\n"
        "ran\t:core:test\tJUnitOptions_Decorated\tno-jupiter-engine\n"
        "ran\t:api:test\tJUnitPlatformOptions_Decorated\tjunit-jupiter-engine-5.10.2.jar\n")
    assert java_trace._order_not_randomized(build, tmp_path) == ""


def test_a_suite_that_never_ran_is_not_an_unrandomized_one(tmp_path):
    # No record at all means no test task was configured, which the tally already refuses in
    # its own words. Two refusals for one event would send a reader to the wrong place.
    build = {"system": "gradle", "command": "gradlew", "how": java_build._SYSTEMS["gradle"],
             "root": tmp_path}
    assert java_trace._order_not_randomized(build, tmp_path) == ""
    assert "no task of type Test ran" in java_trace._no_test_task_note(build, tmp_path)


def test_maven_is_never_asked_which_engine_ran_it(tmp_path):
    # Surefire shuffles whatever provider it drives, so there is nothing to probe and no
    # record to read. A Maven build writes none, and reading its absence as "not randomized"
    # would refuse all 39 Maven repositories in the panel.
    build = {"system": "maven", "command": "mvn", "how": java_build._SYSTEMS["maven"]}
    assert java_trace._order_not_randomized(build, tmp_path) == ""
    assert java_trace._no_test_task_note(build, tmp_path) == ""


# --- the L1.20 verdict, extracted so the per-seed outcomes can be asserted -----------------

def _ok(n=12):
    return f"[INFO] Tests run: {n}, Failures: 0, Errors: 0, Skipped: 0\n"


def _failed(failures=2, n=12):
    return f"[INFO] Tests run: {n}, Failures: {failures}, Errors: 0, Skipped: 0\n"


def test_every_randomized_run_passing_is_healthy():
    r = java_trace._determinism_verdict([(0, _ok())] * 5, "openjdk 21", 300.0)
    assert r["value"] == "5/5" and r["band"] == "Healthy"
    assert "openjdk 21" in r["details"]


def test_one_failing_run_is_not_healthy_and_the_seed_carries_its_counts():
    outcomes = [(0, _ok()), (0, _ok()), (1, _failed(2)), (0, _ok()), (0, _ok())]
    r = java_trace._determinism_verdict(outcomes, "j", 300.0)
    assert r["value"] == "4/5" and r["band"] == "Not Healthy"
    assert "seed 3: Tests run: 12, Failures: 2, Errors: 0, Skipped: 0" in r["details"]


def test_two_failing_runs_are_slop():
    outcomes = [(0, _ok()), (1, _failed()), (1, _failed()), (0, _ok()), (0, _ok())]
    assert java_trace._determinism_verdict(outcomes, "j", 300.0)["band"] == "Slop"


def test_at_most_three_failing_seeds_are_named():
    r = java_trace._determinism_verdict([(1, _failed())] * 5, "j", 300.0)
    assert r["value"] == "0/5" and r["band"] == "Slop"
    assert r["details"].count("seed ") == 3


def test_a_failing_seed_with_no_summary_line_still_carries_a_reason():
    r = java_trace._determinism_verdict([(0, _ok()), (1, "Tests run: 1\n[ERROR] boom")], "j", 300.0)
    assert "seed 2:" in r["details"]


def test_a_run_that_executed_no_tests_is_not_a_determinism_result():
    # A compilation failure is not flakiness. 0/5 here would read as a flaky suite.
    outcomes = [(0, _ok()), (1, "[ERROR] COMPILATION ERROR : cannot find symbol")]
    r = java_trace._determinism_verdict(outcomes, "openjdk 21", 300.0)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "seed 2" in r["details"] and "did not run" in r["details"]
    assert "openjdk 21" in r["details"]


def test_a_timed_out_run_stops_the_count_and_names_its_seed():
    outcomes = [(0, _ok()), (0, _ok()), (124, "")]
    r = java_trace._determinism_verdict(outcomes, "j", 300.0)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "timed out" in r["details"] and "seed 3" in r["details"]


def test_a_terminal_run_stops_the_remaining_runs_from_being_made():
    # The harness hands the outcomes over lazily, so the verdict returning at seed 2 is what
    # stops seeds 3, 4 and 5 from each burning a full timeout.
    made = []

    def outcomes():
        for seed, pair in enumerate([(124, ""), (0, _ok()), (0, _ok())], start=1):
            made.append(seed)
            yield pair

    java_trace._determinism_verdict(outcomes(), "j", 300.0)
    assert made == [1]


def test_no_runs_at_all_is_absent_not_a_clean_sweep():
    # 0 of 0 satisfies "every run passed". It must not band Healthy.
    r = java_trace._determinism_verdict([], "j", 300.0)
    assert r["band"] == "n/a" and r["value"] == "n/a"


def test_a_timeout_in_any_build_is_the_repositorys_exit_code():
    """A repository was not measured when one of its builds could not finish in the time
    allowed, and an ordinary failure earlier does not hide that."""
    assert java_trace._one_code([1, 124, 0]) == 124
    assert java_trace._one_code([0, 3, 0]) == 3
    assert java_trace._one_code([0, 0]) == 0
    assert java_trace._one_code([7]) == 7


def test_one_build_is_the_seed_it_produced():
    # Every repository but the collections ships one build, and its seed must pass through
    # untouched: a rewrite here would reword every Java row in the panel.
    assert java_trace._one_seed([(1, "Tests run: 3, Failures: 1, Errors: 0, Skipped: 0")]) == (
        1, "Tests run: 3, Failures: 1, Errors: 0, Skipped: 0")


def test_a_seed_over_several_builds_adds_their_counts():
    # A repository holding sixteen example projects has sixteen suites, and L1.20 counts runs:
    # a run is clean when every one of them passed.
    code, evidence = java_trace._one_seed([
        (0, "Tests run: 3, Failures: 0, Errors: 0, Skipped: 1"),
        (1, "Tests run: 4, Failures: 2, Errors: 0, Skipped: 0")])
    assert code == 1
    assert evidence.startswith("Tests run: 7, Failures: 2, Errors: 0, Skipped: 1")
    assert java_trace._failing_tests(evidence) is True


def test_a_timed_out_build_decides_its_whole_seed():
    # The tally stops the remaining seeds on a timeout, and a repository with one build that
    # cannot finish in the time allowed has not been measured.
    code, _evidence = java_trace._one_seed([
        (0, "Tests run: 1, Failures: 0, Errors: 0, Skipped: 0"),
        (124, java_suite._NO_REPORTS)])
    assert code == 124


def test_a_seed_whose_builds_all_wrote_nothing_carries_their_reasons():
    code, evidence = java_trace._one_seed([(1, java_suite._NO_REPORTS),
                                           (1, java_suite._NO_REPORTS)])
    assert code == 1 and evidence == java_suite._NO_REPORTS
    assert java_trace._ran_tests(evidence) is False


def test_a_seed_says_how_many_of_the_builds_were_silent():
    _code, evidence = java_trace._one_seed([
        (0, "Tests run: 2, Failures: 0, Errors: 0, Skipped: 0"),
        (0, java_suite._NO_REPORTS)])
    assert "1 of this repository's 2 builds ran no tests" in evidence


# The Maven row, for the readers that take one. Both indicators used to assume Maven's paths;
# they take the build system now, because Gradle writes its test results somewhere else and a
# reader that guessed would report every Gradle suite as never having run.
MAVEN: java_build.JavaBuild = {"system": "maven", "command": "mvn",
                               "how": java_build._SYSTEMS["maven"]}


# --- what Surefire recorded, read from its reports ----------------------------
#
# The console used to be the source. Both Maven commands pass `-q`, `-q` suppresses the
# `Tests run:` summary, so the console carried no count and every Maven project was reported
# as never having run its suite. The XML below is what Surefire writes for machines and what
# the harness reads now.

@boundary
def _report(root, name: str, **counts: int) -> None:
    """One Surefire result file, in the directory Maven puts them in."""
    attrs = " ".join(f'{key}="{value}"' for key, value in counts.items())
    folder = root / "target" / "surefire-reports"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"TEST-{name}.xml").write_text(f'<testsuite name="{name}" {attrs}/>')


def test_the_counts_come_from_the_reports_not_from_the_console(tmp_path):
    _report(tmp_path, "band.BandTest", tests=7, failures=2, errors=1, skipped=0)
    evidence = java_trace._test_evidence(tmp_path, MAVEN)
    assert java_trace._ran_tests(evidence)
    assert java_trace._surefire_summary(evidence) == "Tests run: 7, Failures: 2, Errors: 1, Skipped: 0"


def test_every_module_in_a_multi_module_build_is_counted(tmp_path):
    _report(tmp_path / "core", "a.ATest", tests=3, failures=0, errors=0, skipped=1)
    _report(tmp_path / "web", "b.BTest", tests=4, failures=1, errors=0, skipped=0)
    evidence = java_trace._test_evidence(tmp_path, MAVEN)
    assert evidence == "Tests run: 7, Failures: 1, Errors: 0, Skipped: 1"


def test_a_build_that_wrote_no_report_did_not_run_its_suite(tmp_path):
    assert not java_trace._ran_tests(java_trace._test_evidence(tmp_path, MAVEN))


def test_a_report_of_zero_tests_did_not_run_its_suite_either(tmp_path):
    # A module Surefire visited and found nothing in. Zero clean runs out of zero is not a
    # determinism result, so it has to read as absence and not as a passing empty suite.
    _report(tmp_path, "band.BandTest", tests=0, failures=0, errors=0, skipped=0)
    assert not java_trace._ran_tests(java_trace._test_evidence(tmp_path, MAVEN))


def test_an_unreadable_report_says_so_rather_than_counting_zero(tmp_path):
    # Maven ran the suite and we cannot tell what happened. That is a broken measurement,
    # and it must not read the same as a project with no tests.
    folder = tmp_path / "target" / "surefire-reports"
    folder.mkdir(parents=True)
    (folder / "TEST-band.BandTest.xml").write_text("<testsuite tests=")
    evidence = java_trace._test_evidence(tmp_path, MAVEN)
    assert not java_trace._ran_tests(evidence)
    assert "unreadable" in evidence


def test_the_previous_seeds_reports_are_deleted_before_the_next_run(tmp_path):
    # Maven leaves them on disk. A seed that fails to compile would otherwise inherit the
    # counts of the seed before it and be scored as a suite that ran and passed.
    _report(tmp_path, "band.BandTest", tests=7, failures=0, errors=0, skipped=0)
    java_trace._clear_reports(tmp_path, MAVEN)
    assert java_suite._reports(tmp_path, MAVEN) == []
    assert not java_trace._ran_tests(java_trace._test_evidence(tmp_path, MAVEN))



def recorder(log, result):
    """A stand-in for the subprocess runner that records the build invocations only.

    `java -version` runs through the same runner to name the JDK, so a recorder that keeps
    everything counts three invocations where the build ran twice."""
    def run(cmd, cwd, env, timeout_seconds):
        if cmd[0] != "java":
            log.append(cmd)
        return result()
    return run

# --- JaCoCo is supplied by the harness, not required of the target -------------------------

def test_maven_gets_the_agent_from_the_environment():
    # Naming the plugin goals on the Maven command line only sets the argLine PROPERTY, and a
    # pom that writes <argLine> in its Surefire configuration overrides it, so the agent never
    # attaches. google/guice does exactly that and was recorded as having no coverage while all
    # its tests passed. JAVA_TOOL_OPTIONS is read by the JVM itself and no pom can override it.
    build = {"system": "maven", "command": "mvn", "how": java_build._SYSTEMS["maven"]}
    env = java_trace._agent_env(build, pathlib.Path("/cache/agent.jar"),
                                pathlib.Path("/tmp/jacoco.exec"))
    assert env["JAVA_TOOL_OPTIONS"] == \
        "-javaagent:/cache/agent.jar=destfile=/tmp/jacoco.exec,append=true"


def test_gradle_does_not_get_the_agent_from_the_environment(tmp_path):
    # Gradle does not pass JAVA_TOOL_OPTIONS to its test workers. Measured against mockito:
    # the variable produced a 45-byte exec file and 10 of 3439 branches, where the init script
    # produced 2884 of 3439. Setting it anyway would attach the agent to Gradle's own launcher.
    build = {"system": "gradle", "command": "gradlew", "how": java_build._SYSTEMS["gradle"],
             "root": tmp_path}
    assert java_trace._agent_env(build, pathlib.Path("/cache/agent.jar"),
                                 pathlib.Path("/tmp/jacoco.exec")) == {}


def test_the_maven_command_carries_no_coverage_goal_and_skips_the_projects_own():
    # A project that ships the plugin would attach a SECOND agent to the same JVM, which kills
    # the test process: the fixture project reported 0 of 4 branches and exit 1 until
    # jacoco.skip went on the line. One agent per JVM, and it is ours.
    build = {"system": "maven", "command": "mvnw", "how": java_build._SYSTEMS["maven"]}
    command = java_trace._test_command(build, pathlib.Path("/holder"), ())
    assert command == ["mvnw", "-q", "-Djacoco.skip=true", "-fae",
                       "-Dmaven.test.skip=false", "-DskipTests=false",
                       "-Dmaven.test.skip.exec=false", "test"]
    assert not any("jacoco-maven-plugin" in part for part in command)


def test_a_build_that_switched_its_own_tests_off_is_told_to_run_them():
    # xuxueli/xxl-job sets <maven.test.skip>true</maven.test.skip> in its own pom properties.
    # Measured on 2026-11-11: a plain `mvn test` there exits 0, compiles 161 classes, runs no
    # test and writes no report, and the harness reported "the suite ran no tests" about a
    # project that ships 23 test classes. A user property on the command line beats a pom
    # property, so the suite runs; it does not make anything pass, and the one failing test
    # xxl-job then has is published.
    for flag in ("-Dmaven.test.skip=false", "-DskipTests=false", "-Dmaven.test.skip.exec=false"):
        assert flag in java_build._SYSTEMS["maven"]["arguments"]


def test_one_broken_module_does_not_end_a_maven_build_before_the_rest_is_tested():
    # Maven stops at the first module that fails and Gradle's row has carried --continue all
    # along. alibaba/Sentinel stopped at sentinel-datasource-consul, whose tests want a Consul
    # server, and the whole project reported no coverage. The same checkout measures 1831 of
    # 3607 branches without the flag, over only the modules that compiled before Maven gave
    # up, and 2880 of 17634 with it, over the project.
    assert "-fae" in java_build._SYSTEMS["maven"]["arguments"]
    assert "--continue" in java_build._SYSTEMS["gradle"]["arguments"]


def test_the_determinism_command_carries_everything_the_coverage_command_does():
    # L1.20 built its own command line and left out every argument the row carries, so the
    # properties that make a skipped suite run reached coverage and not determinism. One
    # builder, and the randomization flag is what the caller adds.
    build = {"system": "maven", "command": "mvn", "how": java_build._SYSTEMS["maven"]}
    randomized = java_build._SYSTEMS["maven"]["randomized"]
    command = java_trace._test_command(build, pathlib.Path("/holder"), randomized)
    for part in java_build._SYSTEMS["maven"]["arguments"]:
        assert part in command
    assert "-Dsurefire.runOrder=random" in command and command[-1] == "test"


def test_the_gradle_command_carries_the_init_script_from_outside_the_repository(tmp_path):
    # Writing it inside the clone would edit the code under audit.
    build = {"system": "gradle", "command": "gradlew", "how": java_build._SYSTEMS["gradle"],
             "root": tmp_path}
    command = java_trace._test_command(build, tmp_path, randomize=False)
    assert "--no-daemon" in command and "--continue" in command and command[-1] == "test"
    script = pathlib.Path(command[command.index("--init-script") + 1])
    assert script.exists() and script.parent == tmp_path, "beside the run, never in the clone"


def test_the_randomized_and_plain_scripts_are_different_files(tmp_path):
    # A run must not read the other indicator's script. L1.19 runs the suite once in whatever
    # order the build gives; L1.20 runs it five times in a randomized one, and a coverage
    # number and a determinism number taken from two orders of one suite are two measurements
    # of two things.
    build = {"system": "gradle", "command": "gradlew", "how": java_build._SYSTEMS["gradle"],
             "root": tmp_path}
    plain = java_trace._test_command(build, tmp_path, randomize=False)
    shuffled = java_trace._test_command(build, tmp_path, randomize=True)
    one = plain[plain.index("--init-script") + 1]
    two = shuffled[shuffled.index("--init-script") + 1]
    assert one != two
    assert "def randomize = false" in pathlib.Path(one).read_text()
    assert "def randomize = true" in pathlib.Path(two).read_text()

def test_the_init_script_applies_jacoco_at_the_pinned_version(tmp_path):
    script = java_trace._gradle_init(tmp_path / java_suite._PROBE, randomize=False)
    assert "apply plugin: 'jacoco'" in script
    assert f"toolVersion = '{java_trace._JACOCO_VERSION}'" in script


def test_the_init_script_applies_jacoco_to_every_project(tmp_path):
    # Not only to the ones carrying Gradle's `java` plugin, which is the condition that used
    # to guard it. An Android module applies `com.android.library`, which brings in
    # `java-base` and never `java`, so the agent reached none of their unit tests.
    script = java_trace._gradle_init(tmp_path / java_suite._PROBE, randomize=False)
    assert "withId('java')" not in script
    assert "allprojects" in script


def test_the_init_script_randomizes_only_when_the_command_line_asks(tmp_path):
    # L1.19 runs the same suite once. A coverage number and a determinism number taken from
    # two different orders of one suite are two measurements of two things.
    # The flag is a value in the text and not a property Gradle has to carry: `-P` is empty
    # in a buildSrc or an included build and `-D` is null on Gradle 6.9.2, both measured.
    off = java_trace._gradle_init(tmp_path / java_suite._PROBE, randomize=False)
    on = java_trace._gradle_init(tmp_path / java_suite._PROBE, randomize=True)
    assert "def randomize = false" in off and "def randomize = true" in on
    assert "ClassOrderer$Random" in on and "MethodOrderer$Random" in on
    assert (tmp_path / java_suite._PROBE).as_posix() in off, "the probe path travels in the text"


def test_android_variant_classes_are_reported_over(tmp_path):
    # The Android Gradle plugin compiles per build variant into build/intermediates, and the
    # project's own classes and its unit tests both match one pattern there.
    for tail in ("build/intermediates/javac/debug/classes",
                 "build/intermediates/javac/debugUnitTest/classes",
                 "build/tmp/kotlin-classes/release",
                 "build/tmp/kotlin-classes/releaseUnitTest",
                 "integration-test/build/classes/java/main"):
        (tmp_path / tail).mkdir(parents=True)
    found = {p.relative_to(tmp_path).as_posix()
             for p in java_build._production_classes(tmp_path, frozenset())}
    assert found == {"build/intermediates/javac/debug/classes",
                     "build/tmp/kotlin-classes/release",
                     "integration-test/build/classes/java/main"}, found


def test_one_android_variant_is_reported_over_and_not_two(tmp_path):
    # AGP compiles each module once per variant, so glide's classes sit in both
    # javac/debug/.../classes and javac/release/.../classes while its unit tests run against
    # debug alone. Reporting over both doubles the denominator and halves the share, about a
    # project that ships one copy of each class.
    for tail in ("build/intermediates/javac/debug/compileDebugJavaWithJavac/classes",
                 "build/intermediates/javac/release/compileReleaseJavaWithJavac/classes",
                 "build/tmp/kotlin-classes/debug"):
        (tmp_path / tail).mkdir(parents=True)
    exec_file = (tmp_path / "build/outputs/unit_test_code_coverage/debugUnitTest"
                 / "testDebugUnitTest.exec")
    exec_file.parent.mkdir(parents=True)
    exec_file.write_bytes(b"recorded")
    measured = java_build._measured_variants([exec_file])
    assert measured == frozenset({"debug"})
    found = {p.relative_to(tmp_path).as_posix()
             for p in java_build._production_classes(tmp_path, measured)}
    assert found == {"build/intermediates/javac/debug/compileDebugJavaWithJavac/classes",
                     "build/tmp/kotlin-classes/debug"}, found


def test_a_maven_module_has_no_variant_to_choose_between(tmp_path):
    # A non-Android directory has no variant, and is kept whatever the exec data named.
    (tmp_path / "core/target/classes").mkdir(parents=True)
    found = java_build._production_classes(tmp_path, frozenset({"debug"}))
    assert found == [tmp_path / "core/target/classes"]


def test_a_module_named_for_tests_keeps_its_coverage(tmp_path):
    # Read below the build directory and never over the whole path: a MODULE called
    # `integration-test` is the project's own code.
    (tmp_path / "integration-test/build/classes/java/main").mkdir(parents=True)
    assert not java_build._holds_test_code(
        tmp_path / "integration-test/build/classes/java/main")
    assert java_build._holds_test_code(tmp_path / "core/build/classes/java/test")





def test_gradles_per_task_exec_files_are_all_handed_to_the_report(tmp_path):
    # Gradle 7 removed the `append` setting, so two Test tasks pointed at one path truncate
    # each other. The CLI takes any number of exec files, so they are all handed over.
    build = {"system": "gradle", "command": "gradlew", "how": java_build._SYSTEMS["gradle"],
             "root": tmp_path}
    for module in ("core", "extensions/proxy"):
        directory = tmp_path / module / "build" / "jacoco"
        directory.mkdir(parents=True)
        (directory / "test.exec").write_bytes(b"data")
    (tmp_path / "empty" / "build" / "jacoco").mkdir(parents=True)
    (tmp_path / "empty" / "build" / "jacoco" / "test.exec").write_bytes(b"")
    found = java_trace._exec_files(build, tmp_path, tmp_path / "unused.exec")
    assert len(found) == 2, "an empty exec file is not execution data"


def test_mavens_single_exec_file_is_the_one_the_agent_was_pointed_at(tmp_path):
    build = {"system": "maven", "command": "mvn", "how": java_build._SYSTEMS["maven"]}
    data = tmp_path / "jacoco.exec"
    assert java_trace._exec_files(build, tmp_path, data) == []
    data.write_bytes(b"data")
    assert java_trace._exec_files(build, tmp_path, data) == [data]


def test_production_classes_are_found_for_both_builds_and_tests_left_out(tmp_path):
    # A report that counted the test code would credit the tests for covering themselves.
    for path in ("core/target/classes", "core/target/test-classes",
                 "lib/build/classes/java/main", "lib/build/classes/java/test",
                 "lib/build/classes/kotlin/main"):
        (tmp_path / path).mkdir(parents=True)
    found = {p.relative_to(tmp_path).as_posix()
             for p in java_build._production_classes(tmp_path, frozenset())}
    assert found == {"core/target/classes", "lib/build/classes/java/main",
                     "lib/build/classes/kotlin/main"}


def test_a_suite_that_ran_no_tests_is_not_nought_per_cent_coverage(tmp_path, monkeypatch):
    # Found on 2026-11-07 against elunez/eladmin. The agent recorded 3493 branches off the
    # compiled classes and nothing covered, and the verdict published 0.0 per cent with
    # "suite passed". L1.20 said in the same row that the suite had run no tests at all. A
    # zero reads as a project whose tests reach nothing; the truth was that no test ran,
    # which is a fact about the build and not about their tests.
    (tmp_path / "pom.xml").write_text("<project/>\n")
    (tmp_path / "mvnw").write_text("#!/bin/sh\n")
    classes = tmp_path / "target" / "classes"
    classes.mkdir(parents=True)
    data = tmp_path / "jacoco.exec"

    # Execution data and compiled classes both present, and no test result anywhere.
    assert java_suite._reports(tmp_path, MAVEN) == []
    data.write_bytes(b"recorded")
    assert java_trace._exec_files(MAVEN, tmp_path, data) == [data]
    assert java_build._production_classes(tmp_path, frozenset()) == [classes]
    assert not java_trace._ran_tests(java_trace._test_evidence(tmp_path, MAVEN))


def test_each_build_system_is_asked_for_its_own_test_results(tmp_path):
    # Maven writes surefire-reports and Gradle writes build/test-results. A reader that
    # assumed Maven's path would report every Gradle suite as never having run, and every
    # Gradle coverage reading would then be refused.
    maven = java_build._SYSTEMS["maven"]["test_reports"]
    gradle = java_build._SYSTEMS["gradle"]["test_reports"]
    assert any("surefire-reports" in pattern for pattern in maven)
    assert any("test-results" in pattern for pattern in gradle)
    # And the Android Gradle plugin writes somewhere else again, leaving only a `binary`
    # folder under build/test-results. bumptech/glide's suite ran, 13 XML files were on disk
    # under build/intermediates/unit_test_results, and both indicators read "no tests ran".
    assert any("unit_test_results" in pattern for pattern in gradle)
    assert maven != gradle

    gradle_build: java_build.JavaBuild = {"system": "gradle", "command": "gradlew",
                                          "how": java_build._SYSTEMS["gradle"]}
    written = tmp_path / "core" / "build" / "test-results" / "test"
    written.mkdir(parents=True)
    (written / "TEST-band.BandTest.xml").write_text(
        '<testsuite tests="1" failures="0" errors="0" skipped="0"/>')
    assert len(java_suite._reports(tmp_path, gradle_build)) == 1
    assert java_suite._reports(tmp_path, MAVEN) == []


def test_a_gradle_test_task_not_called_test_still_wrote_its_results(tmp_path):
    # Gradle names the results directory after the task. The Android Gradle plugin runs unit
    # tests in `testDebugUnitTest`, so glide's suite ran, its results were on disk, and both
    # indicators read "the suite ran no tests" from a path ending in `/test/`.
    gradle_build: java_build.JavaBuild = {"system": "gradle", "command": "gradlew",
                                          "how": java_build._SYSTEMS["gradle"],
                                          "root": tmp_path}
    for task in ("testDebugUnitTest", "testReleaseUnitTest"):
        written = tmp_path / "library" / "build" / "test-results" / task
        written.mkdir(parents=True)
        (written / "TEST-glide.LoadTest.xml").write_text(
            '<testsuite tests="3" failures="0" errors="0" skipped="0"/>')
    assert len(java_suite._reports(tmp_path, gradle_build)) == 2
    assert java_trace._test_evidence(tmp_path, gradle_build) == (
        "Tests run: 6, Failures: 0, Errors: 0, Skipped: 0")


# --- a refusal with no reason in it, which is its own defect ------------------------------

def test_every_way_jacoco_records_nothing_still_names_a_reason():
    # Seven of the twenty-six Java rows in the Paper A panel of 2026-11-11 said coverage was
    # not measured and gave no reason: glide, langchain4j, ghidra, grpc-java, neo4j,
    # metersphere and Android-Universal-Image-Loader. The reason field held
    # "TypeError: _coverage_verdict() missing 1 required positional argument: 'lines'". Two
    # call sites refused the same way, a new argument reached one of them, and the driver
    # caught the exception and wrote it where the reason goes. One function refuses now.
    r = java_trace._nothing_recorded(1, "openjdk 17", 300.0, "[ERROR] no such module")
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "executed none of this project's compiled classes" in r["details"]
    assert "[ERROR] no such module" in r["details"], "a refusal keeps its evidence"


def test_our_own_report_tool_writing_nothing_is_not_blamed_on_their_suite(tmp_path):
    # The same sentence used to cover both: an empty exec file and a report tool that read a
    # full one and wrote nothing. They send a reader to different places, so they are two
    # sentences, and this one says whose tool it was and what it was given.
    import subprocess
    reported = subprocess.CompletedProcess(["java"], 1, "", "unsupported class file version")
    said = java_trace._no_report_written([tmp_path / "a.exec"], [tmp_path / "classes"],
                                         reported, 0)
    assert "1 execution data file(s)" in said and "1 compiled-class directory" in said
    assert "unsupported class file version" in said
    assert "executed none of this project's compiled classes" not in said


# --- why a suite that ran nothing ran nothing ---------------------------------------------

_SKIPPED_POM = """<project xmlns="http://maven.apache.org/POM/4.0.0">
  <build><plugins><plugin>
    <groupId>org.apache.maven.plugins</groupId>
    <artifactId>maven-surefire-plugin</artifactId>
    <configuration><skip>true</skip></configuration>
  </plugin></plugins></build>
</project>
"""


def test_a_pom_that_tells_surefire_to_skip_is_read_and_named(tmp_path):
    # elunez/eladmin writes exactly this in its root pom. Measured on 2026-11-11: `mvn test`
    # exits 0, compiles all five of its test classes, runs none of them and writes no report.
    # A property on the command line cannot override a plugin's own configuration, so the
    # only repair is to edit their pom, which this instrument does not do. The row says so
    # rather than reporting the absence of a report.
    (tmp_path / "pom.xml").write_text("<project/>")
    (tmp_path / "system").mkdir()
    (tmp_path / "system" / "pom.xml").write_text(_SKIPPED_POM)
    assert java_build._poms_saying(tmp_path, java_build._skips_in) == (["system/pom.xml"], 0)
    note = java_build._tests_switched_off_note(tmp_path)
    assert "system/pom.xml" in note and "skip" in note


def test_skiptests_inside_an_execution_counts_too():
    pom = _SKIPPED_POM.replace("<configuration><skip>true</skip></configuration>",
                               "<executions><execution><configuration>"
                               "<skipTests>true</skipTests>"
                               "</configuration></execution></executions>")
    assert java_build._skips_in(pom)


def test_another_plugins_skip_is_not_a_test_skip():
    # <skip>true</skip> is also how a pom switches off the deploy plugin, the javadoc plugin
    # and half a dozen others. A text search would report those projects as having switched
    # off their tests.
    assert not java_build._skips_in(
        _SKIPPED_POM.replace("maven-surefire-plugin", "maven-deploy-plugin"))


def test_a_property_skip_is_not_reported_because_it_is_overridden():
    # The harness puts this one back on the command line, so naming it in a refusal would
    # send a reader to fix something that was already handled.
    assert not java_build._skips_in(
        '<project><properties><maven.test.skip>true</maven.test.skip></properties></project>')


def test_an_unreadable_pom_is_neither_a_skip_nor_a_run():
    assert java_build._skips_in("<project> not xml") is None


def test_a_project_that_runs_its_tests_gets_no_note(tmp_path):
    # A note on every refusal is one a reader learns to skip.
    (tmp_path / "pom.xml").write_text("<project/>")
    assert java_build._tests_switched_off_note(tmp_path) == ""


def test_a_gradle_project_has_no_pom_to_read(tmp_path):
    (tmp_path / "build.gradle").write_text("plugins { id 'java' }")
    assert java_build._poms_saying(tmp_path, java_build._skips_in) == ([], 0)


def test_a_pom_that_cannot_be_parsed_is_counted_rather_than_read_as_a_no(tmp_path):
    # Neither a yes nor a no. Counting it keeps one answer from standing for two.
    (tmp_path / "pom.xml").write_text(_SKIPPED_POM)
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "pom.xml").write_text("<project> not xml")
    assert java_build._poms_saying(tmp_path, java_build._skips_in) == (["pom.xml"], 1)
    assert "1 file(s) unreadable" in java_build._tests_switched_off_note(tmp_path)


# --- the JDK a result names is the one the build ran under ---------------------------------

def test_the_named_jdk_is_the_one_java_home_points_at(monkeypatch):
    # Both mvn and gradlew prefer $JAVA_HOME/bin/java over PATH. Measured on 2026-11-11
    # against alibaba/Sentinel: JAVA_HOME pointed at 17, java 21 was first on PATH, Maven
    # built under 17 and the details line said "ran under openjdk version 21.0.13". The panel
    # driver pins a JDK per repository exactly that way.
    monkeypatch.delenv("JAVA_HOME", raising=False)
    assert java_trace._java_program({"JAVA_HOME": "/usr/lib/jvm/temurin-8-jdk-amd64"}) == \
        "/usr/lib/jvm/temurin-8-jdk-amd64/bin/java"


def test_the_inherited_java_home_is_used_when_the_caller_pins_nothing(monkeypatch):
    # child_environment passes JAVA_HOME through, so the build sees ours when no shim
    # resolved one for the repository.
    monkeypatch.setenv("JAVA_HOME", "/opt/jdk17")
    assert java_trace._java_program({}) == "/opt/jdk17/bin/java"


def test_with_no_java_home_anywhere_the_path_java_is_named(monkeypatch):
    monkeypatch.delenv("JAVA_HOME", raising=False)
    assert java_trace._java_program({}) == "java"


def test_the_report_runs_under_the_same_java_as_the_build(tmp_path):
    # A JVM cannot read a class file newer than itself, so a report run under an older java
    # than the build used says "unsupported class file major version" about a project that
    # compiled and tested cleanly.
    command = java_trace._report_command("/opt/jdk21/bin/java", tmp_path / "cli.jar",
                                         [tmp_path / "a.exec"], [tmp_path / "classes"],
                                         tmp_path / "out.xml")
    assert command[0] == "/opt/jdk21/bin/java"


# --- what a refusal quotes from the build ------------------------------------------------

_MAVEN_FAILURE = """[INFO] Building xxl-job-core
[ERROR] There was an error in the forked process
[ERROR] The wrapped NoClassDefFoundError is likely caused by the versions of JUnit jars
[ERROR] - org.junit.jupiter.api: 6.0.3
[ERROR] Failed to execute goal maven-surefire-plugin:3.5.4:test on project xxl-job-core:
[ERROR] -> [Help 1]
[ERROR] To see the full stack trace of the errors, re-run Maven with the -e switch.
[ERROR] After correcting the problems, you can resume the build with the command
[ERROR]   mvn <args> -rf :xxl-job-core
"""


def test_a_refusal_quotes_the_cause_and_not_mavens_advice():
    # The last three lines of a failed Maven build are always the resume hint, and that is
    # what every Java refusal in the Paper A panel of 2026-11-11 carried. xxl-job's real
    # cause, eight lines higher, is a JUnit version conflict that stops Surefire forking.
    said = java_trace._said(_MAVEN_FAILURE, "")
    assert "NoClassDefFoundError" in said and "JUnit" in said
    assert "resume the build" not in said and "-rf :" not in said


def test_a_gradle_footer_is_not_a_reason_either():
    gradle = ("* What went wrong:\nExecution failed for task ':core:test'.\n"
              "> There were failing tests.\n"
              "* Try:\n> Run with --scan to get full insights.\n"
              "> Get more help at https://help.gradle.org.\nBUILD FAILED in 5m 43s\n")
    said = java_trace._said(gradle, "")
    assert "What went wrong" in said or "Execution failed" in said
    assert "--scan" not in said and "BUILD FAILED in" not in said


def test_a_build_that_printed_no_diagnosis_still_quotes_its_last_words():
    # Nothing recognisable is not nothing. The shared tail reader is the fallback.
    said = java_trace._said("downloading one artifact\ndownloading another\nand a third\n", "")
    assert "and a third" in said


# --- one report per class directory, added up ---------------------------------------------

def _jacoco_report(branch_covered, branch_missed, line_covered, line_missed):
    return (f'<report name="x">'
            f'<counter type="LINE" missed="{line_missed}" covered="{line_covered}"/>'
            f'<counter type="BRANCH" missed="{branch_missed}" covered="{branch_covered}"/>'
            f'</report>')


def test_the_directories_counters_are_added_up():
    # JaCoCo's report tool refuses to put two classes with the same name in one report: it
    # dies with "Can't add different class with same name" and writes nothing at all.
    # baomidou/mybatis-plus compiles DataChangeRecorderInnerInterceptor$OperationResult in two
    # modules, and on 2026-11-11 its suite passed, 19 execution data files were written, and
    # the report tool exited 1, so nothing about any of its code was measured.
    branches, lines = java_trace._summed([_jacoco_report(10, 5, 100, 20), _jacoco_report(2, 3, 30, 10)])
    assert branches == (12, 8)
    assert lines == (130, 160), "lines carry (covered, total), as the verdict expects"


def test_one_directory_gives_what_one_report_gave():
    # Each class sits in exactly one directory, so a project with no duplicate class name
    # gets the same number it got from a single report over everything.
    assert java_trace._summed([_jacoco_report(38, 2, 90, 10)]) == ((38, 2), (90, 100))


def test_a_report_with_no_line_counter_leaves_the_line_pair_absent():
    assert java_trace._summed([('<report name="x"><counter type="BRANCH" missed="1" '
                                'covered="9"/></report>')])[1] is None


def test_a_skip_inside_a_profile_is_not_this_projects_build():
    # apache/shardingsphere skips Surefire inside its `generateMetadata` profile, which no
    # ordinary build activates. Reading that as "this project switches its tests off" would
    # put a false sentence in a published row, and whether a profile is active depends on the
    # JDK, on properties and on the command line, none of which this reader decides.
    profiled = ('<project xmlns="http://maven.apache.org/POM/4.0.0"><profiles><profile>'
                '<id>generateMetadata</id><build><plugins><plugin>'
                '<artifactId>maven-surefire-plugin</artifactId>'
                '<configuration><skipTests>true</skipTests></configuration>'
                '</plugin></plugins></build></profile></profiles></project>')
    assert java_build._skips_in(profiled) is False


def test_the_note_names_three_poms_and_counts_the_rest(tmp_path):
    # pinpoint-apm/pinpoint configures the skip in 64 of its own module poms. A refusal
    # carrying 64 paths is one nobody reads to the end.
    for index in range(5):
        module = tmp_path / f"module{index}"
        module.mkdir()
        (module / "pom.xml").write_text(_SKIPPED_POM)
    note = java_build._tests_switched_off_note(tmp_path)
    assert note.count("pom.xml") == 3 and "and 2 more" in note


def test_mavens_blank_error_lines_are_not_a_reason():
    # Maven prints bare `[ERROR]` lines as spacing around the real ones, and they match the
    # words a diagnosis has. xxl-job's refusal carried one of them as its third line.
    said = java_trace._said("[ERROR] There was an error in the forked process\n[ERROR]\n"
                            "[ERROR] \n[ERROR] and the JUnit jars disagree\n", "")
    assert said == ("[ERROR] There was an error in the forked process | "
                    "[ERROR] and the JUnit jars disagree")


def test_gradle_puts_its_cause_under_a_heading_and_the_reader_looks_there():
    # bumptech/glide's cause is "SDK location not found. Define a valid SDK location with an
    # ANDROID_HOME environment variable", which carries no error word at all. Gradle writes
    # it under `* What went wrong:` and the Maven reader, looking for labelled lines, found
    # only "FAILURE: Build failed with an exception." and the heading itself.
    said = java_trace._said(
        "FAILURE: Build failed with an exception.\n\n* What went wrong:\n"
        "Could not determine the dependencies of task ':benchmark:testReleaseUnitTest'.\n"
        "> SDK location not found. Define a valid SDK location with an ANDROID_HOME variable.\n"
        "\n* Try:\n> Run with --stacktrace option to get the stack trace.\n"
        "BUILD FAILED in 1m 12s\n", "")
    assert "SDK location not found" in said
    assert "--stacktrace" not in said and "What went wrong" not in said


def test_a_report_without_line_data_keeps_its_figure():
    # The argument this rule makes needs the line counters. Without them it says nothing and
    # the figure goes out, rather than refusing on an argument it cannot make.
    assert java_trace._nothing_was_watching([_passed()], (0, 2628), None) == ""


def test_a_build_tool_that_cannot_read_this_jdk_is_named_as_such():
    """realm/realm-java on 2026-11-12: five of its seven Gradle builds answered this under
    JDK 21 and ran no test, while two of them ran under that same 21."""
    said = java_trace._refused_this_jdk(
        "Could not open init generic class cache for initialization script "
        "'/tmp/x/inject-jacoco.gradle' | > BUG! exception in phase 'semantic analysis' in "
        "source unit '_BuildScript_' Unsupported class file major version 65")
    assert "cannot read the class files" in said


def test_an_ordinary_build_failure_is_not_a_wrong_jdk():
    # Stepping down a JDK on a compilation error would measure the project under a runtime it
    # never asked for and call the result theirs.
    assert java_trace._refused_this_jdk("COMPILATION ERROR: cannot find symbol") == ""
    assert java_trace._refused_this_jdk("") == ""


def test_the_older_jdk_goes_in_front_of_the_path():
    # A Gradle wrapper runs `java` from PATH as well as reading JAVA_HOME, so both have to
    # move together or the build compiles under one JDK and runs under another.
    under = java_trace._with_jdk({"PATH": "/usr/bin", "GRADLE_USER_HOME": "/c"}, "/jvm/17")
    assert under["JAVA_HOME"] == "/jvm/17"
    assert under["PATH"].startswith(f"/jvm/17/bin{os.pathsep}")
    assert under["GRADLE_USER_HOME"] == "/c"


def test_the_row_names_the_build_that_stepped_down():
    # A share added up over builds measured under two runtimes has to say which was which.
    said = java_trace._stepped_down(pathlib.Path("/r/realm-annotations"), 17, "it was refused")
    assert "realm-annotations was measured under JDK 17" in said


def test_a_refusal_carries_no_number_for_a_column_to_publish():
    """A value means a publishable number, which is the rule the driver's column relies on.

    Both of this file's zero-coverage refusals go through `_na`, so a column reading the value
    by type gets nothing from either, and never has to infer it from a withheld band."""
    assert not isinstance(java_trace._na("the suite did not execute the code")["value"],
                          (int, float))


def test_a_retry_with_nowhere_to_go_says_so(monkeypatch):
    """A counter that cannot see its work must say so rather than proceed in silence.

    `_older_jdks` reads JAVA_<major>_HOME from this process, so on a machine where the driver
    exported none the retry quietly does not happen and the row carries a refusal an older JDK
    might have answered. The pool's cap taught this the hard way on 2026-11-12, when a wait
    that timed out was read as permission to continue and started 52 repositories at once."""
    for name in list(os.environ):
        if name.startswith("JAVA_") and name.endswith("_HOME") and name != "JAVA_HOME":
            monkeypatch.delenv(name, raising=False)
    assert java_trace._older_jdks({"JAVA_HOME": "/jvm/temurin-21-jdk"}) == []
