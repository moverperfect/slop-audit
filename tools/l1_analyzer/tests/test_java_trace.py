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
extraction is now done: `_coverage_verdict(branches, returncode, jdk, timeout_seconds)` and
`_determinism_verdict(outcomes, jdk, timeout_seconds)` take plain values and return the
L1Result, so the bands,
the not-run guard, the coverage-missing n/a and the per-seed failure reason are asserted
below as values, with no stub anywhere in this file.
"""

import pathlib

import pytest
from l1_analyzer import java_trace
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
    r = java_trace._coverage_verdict((38, 2), 0, "openjdk 21.0.2", 300.0)
    assert r["value"] == 95.0 and r["band"] == "Healthy"
    assert "38/40 decision branches" in r["details"]
    assert "suite passed" in r["details"] and "openjdk 21.0.2" in r["details"]


def test_a_failing_but_valid_build_is_still_measured():
    # A non-zero exit means tests ran and some failed, which is a real coverage reading.
    r = java_trace._coverage_verdict((7, 3), 1, "openjdk 21", 300.0)
    assert r["value"] == 70.0 and r["band"] == "Not Healthy"
    assert "suite exit 1" in r["details"]


def test_the_coverage_band_boundaries_follow_the_spec():
    def band(covered, missed):
        return java_trace._coverage_verdict((covered, missed), 0, "j", 300.0)["band"]
    assert band(95, 5) == "Healthy"          # above 90
    assert band(90, 10) == "Not Healthy"     # 90 exactly is not above 90
    assert band(60, 40) == "Not Healthy"     # 60 exactly is the floor
    assert band(59, 41) == "Slop"            # just under the floor


def test_a_timed_out_build_is_named_rather_than_scored():
    r = java_trace._coverage_verdict((38, 2), 124, "j", 300.0)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "timed out" in r["details"]


def test_nothing_recorded_blames_the_suite_not_a_missing_plugin():
    # Nothing recorded means the suite never ran a line of this project's code, NOT that
    # coverage is 0, and no longer that the plugin is missing: this harness attaches the agent
    # itself, so JaCoCo is present in every build it runs. The reason had to change with the
    # mechanism, or a reader would read "needs the JaCoCo plugin" off a project that had it
    # supplied and go configure something that was already configured.
    r = java_trace._coverage_verdict(None, 0, "j", 300.0)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "JaCoCo" in r["details"] and "executed none of this project's compiled classes" in r["details"]
    assert "needs the JaCoCo plugin" not in r["details"]


def test_zero_enumerable_branches_is_absent_not_zero_percent():
    # A share of no branches is absent. 0.0 here would band Slop and read as measured.
    r = java_trace._coverage_verdict((0, 0), 0, "j", 300.0)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "zero BRANCH" in r["details"]


# --- the refusals that decide a project cannot be measured here ---------------------------

def test_a_gradle_project_is_measured_rather_than_refused(tmp_path):
    # It used to be refused by name, and fifteen of the thirty-seven Java repositories that
    # reported no coverage on 2026-11-05 were refused for exactly this. The refusal measured
    # our harness, not their tests.
    (tmp_path / "build.gradle").write_text("plugins { id 'java' }\n")
    (tmp_path / "gradlew").write_text("#!/bin/sh\n")
    assert java_trace._build(tmp_path)["system"] == "gradle"


def test_a_kotlin_dsl_gradle_project_is_measured_too(tmp_path):
    (tmp_path / "build.gradle.kts").write_text("plugins { java }\n")
    (tmp_path / "gradlew").write_text("#!/bin/sh\n")
    assert java_trace._build(tmp_path)["system"] == "gradle"


def test_a_project_with_no_build_file_at_all_is_told_what_it_needs(tmp_path):
    reason = java_trace._build(tmp_path)
    assert isinstance(reason, str) and "pom.xml" in reason and "build.gradle" in reason


def test_only_maven_can_be_asked_for_a_random_test_order():
    # L1.19 learned Gradle and L1.20 did not. The row says so, rather than a name comparison
    # inside the indicator. Left to fall through, L1.20 would run the suite five times with
    # Surefire's flag ignored, find no Surefire reports, and report "no tests ran" about a
    # project whose tests ran five times.
    assert java_trace._SYSTEMS["maven"]["randomized"] == ("-Dsurefire.runOrder=random",)
    assert java_trace._SYSTEMS["gradle"]["randomized"] is None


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


# The Maven row, for the readers that take one. Both indicators used to assume Maven's paths;
# they take the build system now, because Gradle writes its test results somewhere else and a
# reader that guessed would report every Gradle suite as never having run.
MAVEN: java_trace.JavaBuild = {"system": "maven", "command": "mvn",
                               "how": java_trace._SYSTEMS["maven"]}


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
    assert java_trace._reports(tmp_path, MAVEN) == []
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
    build = {"system": "maven", "command": "mvn", "how": java_trace._SYSTEMS["maven"]}
    env = java_trace._agent_env(build, pathlib.Path("/cache/agent.jar"),
                                pathlib.Path("/tmp/jacoco.exec"))
    assert env["JAVA_TOOL_OPTIONS"] == \
        "-javaagent:/cache/agent.jar=destfile=/tmp/jacoco.exec,append=true"


def test_gradle_does_not_get_the_agent_from_the_environment():
    # Gradle does not pass JAVA_TOOL_OPTIONS to its test workers. Measured against mockito:
    # the variable produced a 45-byte exec file and 10 of 3439 branches, where the init script
    # produced 2884 of 3439. Setting it anyway would attach the agent to Gradle's own launcher.
    build = {"system": "gradle", "command": "gradlew", "how": java_trace._SYSTEMS["gradle"]}
    assert java_trace._agent_env(build, pathlib.Path("/cache/agent.jar"),
                                 pathlib.Path("/tmp/jacoco.exec")) == {}


def test_the_maven_command_carries_no_coverage_goal_and_skips_the_projects_own():
    # A project that ships the plugin would attach a SECOND agent to the same JVM, which kills
    # the test process: the fixture project reported 0 of 4 branches and exit 1 until
    # jacoco.skip went on the line. One agent per JVM, and it is ours.
    build = {"system": "maven", "command": "mvnw", "how": java_trace._SYSTEMS["maven"]}
    command = java_trace._test_command(build, pathlib.Path("/holder"))
    assert command == ["mvnw", "-q", "-Djacoco.skip=true", "test"]
    assert not any("jacoco-maven-plugin" in part for part in command)


def test_the_gradle_command_carries_the_init_script_from_outside_the_repository(tmp_path):
    # Writing it inside the clone would edit the code under audit.
    build = {"system": "gradle", "command": "gradlew", "how": java_trace._SYSTEMS["gradle"]}
    command = java_trace._test_command(build, tmp_path)
    assert "--no-daemon" in command and "--continue" in command and command[-1] == "test"
    script = pathlib.Path(command[command.index("--init-script") + 1])
    assert script.parent == tmp_path and script.exists()


def test_the_init_script_applies_jacoco_at_the_pinned_version(tmp_path):
    assert "apply plugin: 'jacoco'" in java_trace._GRADLE_INIT
    assert f"toolVersion = '{java_trace._JACOCO_VERSION}'" in java_trace._GRADLE_INIT


def test_gradles_per_task_exec_files_are_all_handed_to_the_report(tmp_path):
    # Gradle 7 removed the `append` setting, so two Test tasks pointed at one path truncate
    # each other. The CLI takes any number of exec files, so they are all handed over.
    build = {"system": "gradle", "command": "gradlew", "how": java_trace._SYSTEMS["gradle"]}
    for module in ("core", "extensions/proxy"):
        directory = tmp_path / module / "build" / "jacoco"
        directory.mkdir(parents=True)
        (directory / "test.exec").write_bytes(b"data")
    (tmp_path / "empty" / "build" / "jacoco").mkdir(parents=True)
    (tmp_path / "empty" / "build" / "jacoco" / "test.exec").write_bytes(b"")
    found = java_trace._exec_files(build, tmp_path, tmp_path / "unused.exec")
    assert len(found) == 2, "an empty exec file is not execution data"


def test_mavens_single_exec_file_is_the_one_the_agent_was_pointed_at(tmp_path):
    build = {"system": "maven", "command": "mvn", "how": java_trace._SYSTEMS["maven"]}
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
    found = {str(p.relative_to(tmp_path)) for p in java_trace._production_classes(tmp_path)}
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
    assert java_trace._reports(tmp_path, MAVEN) == []
    data.write_bytes(b"recorded")
    assert java_trace._exec_files(MAVEN, tmp_path, data) == [data]
    assert java_trace._production_classes(tmp_path) == [classes]
    assert not java_trace._ran_tests(java_trace._test_evidence(tmp_path, MAVEN))


def test_each_build_system_is_asked_for_its_own_test_results(tmp_path):
    # Maven writes surefire-reports and Gradle writes build/test-results. A reader that
    # assumed Maven's path would report every Gradle suite as never having run, and every
    # Gradle coverage reading would then be refused.
    maven = java_trace._SYSTEMS["maven"]["test_reports"]
    gradle = java_trace._SYSTEMS["gradle"]["test_reports"]
    assert "surefire-reports" in maven and "test-results" in gradle
    assert maven != gradle

    gradle_build: java_trace.JavaBuild = {"system": "gradle", "command": "gradlew",
                                          "how": java_trace._SYSTEMS["gradle"]}
    written = tmp_path / "core" / "build" / "test-results" / "test"
    written.mkdir(parents=True)
    (written / "TEST-band.BandTest.xml").write_text(
        '<testsuite tests="1" failures="0" errors="0" skipped="0"/>')
    assert len(java_trace._reports(tmp_path, gradle_build)) == 1
    assert java_trace._reports(tmp_path, MAVEN) == []
