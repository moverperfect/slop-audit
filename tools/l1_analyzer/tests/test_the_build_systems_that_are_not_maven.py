"""The three JVM build systems this harness learned to drive on 2026-11-13, and what each
driver may and may not claim.

projectlombok/lombok builds with Apache Ant, openjdk/jdk with make and jtreg, and
JetBrains/intellij-community with Bazel over a JPS project model. Every assertion here is on
a pure function over a captured output or a tree built in a temporary directory, because the
things worth guarding are the readers and the refusals, and both are decisions on values.

Two of these guard a claim rather than a calculation, and they are the ones that matter most.
A reading this harness could not take must say that it is OURS and must name the runner, and
`test_jtreg_determinism_names_the_runner_and_runs_nothing` and
`test_an_ant_suite_on_junit_4_refuses_rather_than_timing_one_order` are what stop either
refusal drifting into a sentence about somebody's project.
"""

from __future__ import annotations

import pathlib

from l1_analyzer import ant_trace, bazel_trace, build_systems, jtreg_trace, jvm_coverage
from l1_analyzer.boundary import boundary

# What `ant -p` printed for projectlombok/lombok on 2026-11-13, trimmed to the shapes that
# matter: a header, described targets at one space of indent, and the default-target line.
ANT_LISTING = """Buildfile: /tmp/lombok/build.xml

This buildfile is part of projectlombok.org.

Main targets:

 compile                        Compiles the code
 dist                           Builds the 'everything' lombok.jar
 test                           runs the tests against the default JVM, javac, and eclipse
 test.compile                   compiles the tests
                                a description long enough to wrap onto its own line
Default target: quickstart
"""

# The two summary lines Ant printed for `ant test` on lombok on 2026-11-13, one per <junit>
# task, with this harness's own build listener turning the summary on.
ANT_TWO_TASKS = """    [junit] Tests run: 922, Failures: 0, Errors: 0, Skipped: 60, Time elapsed: 110.6 sec
    [junit] Tests run: 444, Failures: 0, Errors: 0, Skipped: 54, Time elapsed: 30.84 sec
BUILD SUCCESSFUL
"""

# make's own summary table, CAPTURED from openjdk/jdk's completed tier1 on bigvps on
# 2026-11-13 rather than written to match the reader. The first version of this fixture was
# invented, with four counts and no `>>` prefix, and the reader built against it read zero
# from the real table: `how_far` said "no count of any kind, so no test ran" about 11,514
# tests. make prints five counts and wraps a group that had failures in `>> ` and ` <<`.
MAKE_SUMMARY = """Test summary
==============================
   TEST                                              TOTAL  PASS  FAIL ERROR  SKIP
>> jtreg:test/hotspot/jtreg:tier1                     4022  3696     6     4   316 <<
>> jtreg:test/jdk:tier1                               2663  2604     0     2    57 <<
   jtreg:test/langtools:tier1                         4788  4777     0     0    11
   jtreg:test/jaxp:tier1                                 0     0     0     0     0
   jtreg:test/lib-test:tier1                            41    41     0     0     0
==============================
TEST FAILURE
"""

# The records `bazel coverage --combined_report=lcov` writes, two source files' worth.
LCOV = """SF:platform/util/src/com/intellij/util/io/FileUtil.java
BRF:40
BRH:22
LF:300
LH:210
end_of_record
SF:platform/util/src/com/intellij/util/text/StringUtil.java
BRF:60
BRH:18
LF:500
LH:260
end_of_record
"""

BAZEL_TEST_OUTPUT = """//platform/util:util-tests_test                                   PASSED in 41.2s
//platform/util:io-tests_test                                     FAILED in 12.0s
Executed 2 out of 2 tests: 1 test passes and 1 fails locally.
"""


def test_ant_target_names_come_from_the_listing_and_not_from_its_descriptions():
    assert ant_trace.target_names(ANT_LISTING) == ["compile", "dist", "test", "test.compile"]


def test_a_wrapped_description_is_not_read_as_a_target():
    assert "a" not in ant_trace.target_names(ANT_LISTING)


def test_the_test_target_is_chosen_over_the_compile_target_for_a_run():
    declared = ant_trace.target_names(ANT_LISTING)
    assert ant_trace.chosen(declared, ("test", "tests")) == "test"


def test_a_build_declaring_no_known_test_target_gets_no_guess():
    assert ant_trace.chosen(["compile", "dist"], ("test", "tests", "check")) is None


def test_ants_counts_are_summed_over_every_test_task_and_not_taken_from_the_last():
    """922 and then 444 is a suite of 1,366. Keeping the last line said 444 about lombok."""
    said = ant_trace.summarise(ANT_TWO_TASKS)
    assert "Tests run: 1366" in said
    assert "2 test task(s)" in said


def test_a_run_with_no_summary_line_says_so_rather_than_reporting_zero():
    assert ant_trace.summarise("BUILD FAILED") == "no test summary line"
    assert ant_trace.ran_tests("BUILD FAILED") is False


def test_skipped_tests_are_not_failures():
    assert ant_trace.failures(ANT_TWO_TASKS) is False


def test_a_failure_count_above_zero_is_a_failure():
    assert ant_trace.failures("Tests run: 3, Failures: 1, Errors: 0, Skipped: 0") is True


def test_an_ant_suite_on_junit_4_keeps_the_registered_column_empty(tmp_path):
    """L1.20 over a suite nothing can reorder is n/a in the VALUE, whatever the prose adds.

    The registered reading asks whether a suite's result depends on the order its tests run
    in, and a suite nothing can reorder cannot be asked that: projectlombok/lombok ships
    junit 4.13.2 and a `lombok.TestJavac` carrying `@RunWith(Suite.class)`. Repeated runs of
    that one order are real evidence about the project and they go in the prose, so that
    `run_panel.what_this_row_still_owes` still counts L1.20 as a reading this row owes.

    The machine running this test may have no Ant, and that must be a sentence rather than a
    traceback: before this test reached the repeated runs it raised `FileNotFoundError:
    [Errno 2] No such file or directory: 'ant'` out of the indicator."""
    (tmp_path / "build.xml").write_text("<project/>")
    result = ant_trace.test_determinism(tmp_path, 5, 60.0, None)
    assert result["value"] == "n/a"
    assert result["band"] == "n/a"
    assert "this harness cannot randomize" in result["details"]
    assert "<junit>" in result["details"]
    assert "JUnit 4" in result["details"]
    assert "Traceback" not in result["details"]


def test_jtreg_determinism_names_the_runner_and_runs_nothing(tmp_path):
    """The same rule for the other runner with no seed, and it must name jtreg.

    A reader told only that determinism was not measured goes looking in the repository for
    the cause, and the cause is that jtreg has no shuffle."""
    result = jtreg_trace.test_determinism(tmp_path, 5, 60.0, None)
    assert result["value"] == "n/a"
    assert "jtreg" in result["details"]
    assert "no seed" in result["details"]


def test_makes_summary_table_is_summed_over_every_group():
    """Checked against the table by hand: 4022+2663+4788+0+41 tests, 3696+2604+4777+0+41
    passed, 6 failed, 4+2 errored. A group marked `>> ... <<` is a group that had failures
    and its row is read like any other; a group with nothing in it contributes zeroes."""
    assert jtreg_trace.counted(MAKE_SUMMARY) == (11514, 11118, 6, 6)
    assert jtreg_trace.ran_tests(MAKE_SUMMARY) is True
    assert "11514 tests, 11118 passed" in jtreg_trace.how_far(MAKE_SUMMARY)


# jtreg's own lines as it goes, which is all a run this harness stopped still knows.
JTREG_PROGRESS = """Passed: compiler/c2/TestShiftRightAndAccumulate.java#id0
Passed: compiler/codegen/TestIntFloatVect.java
FAILED: serviceability/dcmd/gc/HeapDumpAllTest.java
Error: java/lang/invoke/BadBootstrapMethods.java
Passed: serviceability/dcmd/gc/HeapDumpCompressedTest.java#G1
"""


# jtreg's own count for one group, as it printed it for openjdk/jdk's hotspot tier1 on
# bigvps on 2026-11-13, with the closing line that is not a test result.
JTREG_GROUP = """Passed: serviceability/sa/sadebugd/SADebugDTest.java
Test results: passed: 3,704; failed: 6; error: 4; skipped: 8; excluded: 21
Error: Some tests failed or other problems occurred.
Finished running test 'jtreg:test/hotspot/jtreg:tier1'
"""


# Both groups openjdk/jdk's tier1 closed on bigvps on 2026-11-13, as jtreg printed them.
# The second omits the `failed:` field entirely, which a reader that expected a fixed field
# order would have missed, and the counts carry thousands separators.
JTREG_TWO_GROUPS = """Test results: passed: 3,704; failed: 6; error: 4; skipped: 8; excluded: 21
Finished running test 'jtreg:test/hotspot/jtreg:tier1'
Test results: passed: 2,605; error: 2; skipped: 1; excluded: 5
Finished running test 'jtreg:test/jdk:tier1'
"""


def test_jtregs_own_group_count_is_read_before_our_own_arithmetic():
    """Three readers in order: make's table, then jtreg's group count, then the per-test
    lines. The group count is the runner's own arithmetic and arrives first, which matters
    for a tier that takes an hour."""
    assert jtreg_trace.counted(JTREG_GROUP) == (0, 0, 0, 0)
    assert jtreg_trace.results(JTREG_GROUP) == (3704, 6, 4)
    assert "jtreg reports 3704 passed" in jtreg_trace.how_far(JTREG_GROUP)
    assert "make's own summary table" in jtreg_trace.how_far(MAKE_SUMMARY)


def test_what_jtregs_own_group_output_says_and_what_it_does_not():
    """Two readings of the lines jtreg prints around a group, both against captured output.

    A group that had no failures omits the `failed:` field entirely, so the jdk tier1 line
    goes straight from `passed:` to `error:`: both real groups sum to 6,309 passed, 6 failed
    and 6 errored, which matches the two lines by hand.

    And jtreg ends a group that had failures with "Error: Some tests failed or other
    problems occurred.", which a pattern of `^Error: \\S+` counted as a fifth errored
    test."""
    assert jtreg_trace.results(JTREG_TWO_GROUPS) == (6309, 6, 6)
    assert jtreg_trace.seen(JTREG_GROUP) == (1, 0, 0)


def test_a_failure_this_harness_caused_is_named_as_ours():
    """Six of the ten non-passing results in that group were gtest wrappers, failing because
    our own configure did not pass --with-gtest. A row that counted them as the project's
    failures would blame OpenJDK for a flag this harness left out."""
    gtest = ("Failed. Execution failed: java.lang.Error: TESTBUG: the library has not been "
             "found in .../native. Did you forget to use --with-gtest to configure?")
    assert "this harness's" in jtreg_trace.ours_among(gtest)
    assert "--with-gtest" in jtreg_trace.ours_among(gtest)
    assert jtreg_trace.ours_among(JTREG_GROUP) == ""


def test_a_run_our_clock_stopped_reports_how_far_the_suite_got():
    """A run stopped at our bound never reaches make's summary table, so the table reader
    returns zeros. Reporting that as "no test ran" would state our own stopwatch as the
    project's answer, which is the defect this register names three times. jtreg's own
    per-test lines are what the row carries instead."""
    assert jtreg_trace.counted(JTREG_PROGRESS) == (0, 0, 0, 0)
    assert jtreg_trace.seen(JTREG_PROGRESS) == (3, 1, 1)
    assert jtreg_trace.ran_tests(JTREG_PROGRESS) is True


def test_a_run_that_printed_no_result_at_all_is_a_suite_that_did_not_run():
    """Neither reader finds anything, so `ran_tests` says no. One test over both readers,
    because asserting them separately was two functions of one shape and L1.21.1 said so."""
    broken = "make: *** [test] Error 2"
    assert jtreg_trace.counted(broken) == (0, 0, 0, 0)
    assert jtreg_trace.seen(broken) == (0, 0, 0)
    assert jtreg_trace.ran_tests(broken) is False


def test_the_googletest_version_is_the_projects_own_minimum_and_not_ours():
    """`make/autoconf/lib-tests.m4` sets GTEST_MINIMUM_VERSION, and the harness fetches that
    rather than a version of its own choosing. The comparison is configure's: each part as a
    number."""
    assert jtreg_trace.version_at_least("1.14.0", "1.14.0") is True
    assert jtreg_trace.version_at_least("1.15.2", "1.14.0") is True
    assert jtreg_trace.version_at_least("1.13.0", "1.14.0") is False
    assert jtreg_trace.version_at_least("2.0", "1.14.0") is True


def test_a_project_needing_newer_googletest_than_we_pin_is_told_so(tmp_path):
    """A pin older than the project's minimum is reported rather than handed to configure,
    which would refuse it with a message about our archive."""
    (tmp_path / "make" / "autoconf").mkdir(parents=True)
    (tmp_path / "make" / "autoconf" / "lib-tests.m4").write_text(
        "GTEST_MINIMUM_VERSION=99.0.0\n")
    assert jtreg_trace.gtest_minimum(tmp_path) == "99.0.0"
    said = jtreg_trace.gtest_source(tmp_path)
    assert isinstance(said, str)
    assert "99.0.0 or newer" in said
    assert jtreg_trace.GTEST_VERSION in said


def test_a_project_that_names_no_googletest_minimum_is_not_guessed_at(tmp_path):
    assert jtreg_trace.gtest_minimum(tmp_path) is None


def test_the_boot_jdk_is_read_from_the_projects_own_configuration():
    """openjdk/jdk declares the archive and the digest of the boot JDK its own CI builds
    with, per platform. Fetching that is reading a dependency the project declares."""
    conf = ("LINUX_X64_BOOT_JDK_URL=https://example.invalid/openjdk-27_linux-x64_bin.tar.gz\n"
            "LINUX_X64_BOOT_JDK_SHA256=95fc37eb\n"
            "MACOS_X64_BOOT_JDK_URL=https://example.invalid/mac.tar.gz\n"
            "MACOS_X64_BOOT_JDK_SHA256=dba58de6\n")
    assert jtreg_trace.declared_boot_jdk(conf, "LINUX_X64") == (
        "https://example.invalid/openjdk-27_linux-x64_bin.tar.gz", "95fc37eb")
    assert jtreg_trace.declared_boot_jdk(conf, "WINDOWS_X64") is None


def test_a_sha256_digest_is_checked_the_way_the_publisher_wrote_it():
    """openjdk/jdk publishes its boot JDK with a sha256, and `fetched` can only check a
    digest whose name `_digest` knows. Without this name it raises on the one digest the
    project itself published, so the boot JDK cannot be fetched and the build cannot be
    configured at all."""
    from l1_analyzer import supplied
    empty = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    assert supplied._digest(b"", "sha256") == empty


def test_a_gzipped_tarball_unpacks_and_a_member_that_climbs_out_is_refused(tmp_path):
    """Every JDK vendor publishes a Linux build as a gzipped tarball, and `unpacked` read
    only zip files, so the boot JDK came back as "could not be unpacked (File is not a zip
    file)". The second half is the check the zip arm makes by hand: tarfile's own data
    filter refuses a member whose path leaves the destination, and this asserts that the
    refusal happens rather than trusting the flag's name.
    """
    import tarfile

    from l1_analyzer import supplied

    good = tmp_path / "jdk-27.tar.gz"
    inner = tmp_path / "jdk-27" / "bin"
    inner.mkdir(parents=True)
    (inner / "java").write_text("#!/bin/sh\n")
    with tarfile.open(good, "w:gz") as out:
        out.add(inner.parent, arcname="jdk-27")
    where = supplied.unpacked(good, tmp_path / "unpacked", "jdk-27")
    assert isinstance(where, pathlib.Path)
    assert (where / "bin" / "java").is_file()

    escaping = tmp_path / "evil.tar.gz"
    with tarfile.open(escaping, "w:gz") as out:
        out.add(inner / "java", arcname="../outside")
    refused = supplied.unpacked(escaping, tmp_path / "refused", "jdk-27")
    assert isinstance(refused, str)
    assert not (tmp_path / "outside").exists()


def test_the_host_key_is_spelled_the_way_the_project_spells_it():
    assert jtreg_trace.host_key() in ("LINUX_X64", "LINUX_AARCH64", "MACOS_X64",
                                      "MACOS_AARCH64", "WINDOWS_X64")


def test_bazels_own_directories_are_asked_for_and_never_guessed():
    """`bazel-out` and `bazel-testlogs` in a workspace are convenience symlinks and a
    repository can move them. JetBrains/intellij-community does, with `common
    --symlink_prefix=out/bazel-` in its `common.bazelrc`, so a reader looking under
    `bazel-out` finds nothing and reports a missing report about a run that wrote one.
    `bazel info <key>` is Bazel answering for itself, and it bounds the search as well:
    walking a 3.5 GB clone for the path ran past 120 seconds."""
    printed = "INFO: Invocation ID: x\n/home/u/.cache/bazel/abc/execroot/_main/bazel-out\n"
    got = bazel_trace.named_path(printed, "output_path", 0, "")
    assert isinstance(got, pathlib.Path)
    assert got.name == "bazel-out"


def test_a_bazel_that_named_no_directory_gives_a_reason_and_not_a_guess():
    said = bazel_trace.named_path("", "bazel-testlogs", 37, "ERROR: no such package")
    assert isinstance(said, str)
    assert "named no directory" in said
    assert "bazel-testlogs" in said
    assert "no such package" in said


def test_lcov_branches_and_lines_are_summed_over_every_source_file():
    assert bazel_trace.lcov_totals(LCOV, "branch") == (40, 100)
    assert bazel_trace.lcov_totals(LCOV, "line") == (470, 800)


def test_a_report_with_no_branch_record_is_not_a_report_of_zero_branches():
    """None and (0, 0) are different facts: an instrument that recorded no branch data, and
    a scope with no branches in it. A pair of zeroes would publish 0 per cent."""
    assert bazel_trace.lcov_totals("SF:a.java\nLF:3\nLH:1\nend_of_record\n", "branch") is None


def test_bazels_own_count_is_targets_and_is_read_as_targets():
    assert bazel_trace.executed(BAZEL_TEST_OUTPUT) == (2, 2)
    assert bazel_trace.ran_tests(BAZEL_TEST_OUTPUT) is True
    assert bazel_trace.failures(BAZEL_TEST_OUTPUT) is True
    assert "io-tests_test: FAILED" in bazel_trace.summarise(BAZEL_TEST_OUTPUT)


def test_a_bazel_build_that_reported_no_target_is_not_a_suite_that_ran():
    assert bazel_trace.ran_tests("ERROR: no such package") is False
    assert bazel_trace.summarise("ERROR: no such package") == "Bazel reported no test target"


# A JaCoCo XML report's own report-level counters, as the reporter writes them.
JACOCO_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<report name="x">
<counter type="INSTRUCTION" missed="100" covered="300"/>
<counter type="BRANCH" missed="40" covered="60"/>
<counter type="LINE" missed="25" covered="75"/>
</report>
"""


def test_jacocos_pairs_are_covered_and_missed_and_not_covered_and_total():
    """The convention, written down because getting it wrong published a covered count
    larger than its own denominator. projectlombok/lombok's row read "lines 18755/11619" on
    2026-11-13, in the field a reader takes for a share, because the line pair went to
    `coverage_verdict` unconverted while the branch pair was summed by its caller."""
    assert jvm_coverage.branch_totals(JACOCO_XML) == (60, 40)
    assert jvm_coverage.line_totals(JACOCO_XML) == (75, 25)
    covered, missed = jvm_coverage.line_totals(JACOCO_XML) or (0, 0)
    assert covered <= covered + missed


def test_a_report_with_no_branch_counter_is_zero_branches_and_not_a_refusal():
    """JaCoCo writes no BRANCH counter for a tree with no branches in it, which is a real
    answer, and `coverage_verdict` turns a total of zero into its own sentence."""
    assert jvm_coverage.branch_totals('<report name="x"></report>') == (0, 0)
    assert jvm_coverage.line_totals('<report name="x"></report>') is None


def test_a_run_this_harness_stopped_is_never_an_answer_about_the_project():
    """`run_untrusted` returns 124 for a run we ended, and an install that read only the exit
    code said "exited 124 and left no compiled test class on disk", which a reader cannot
    tell from a build that is broken. One function separates them for all three drivers."""
    ours = jvm_coverage.stopped_by_us(124, 2400.0, "`ant test.compile`")
    assert ours is not None
    assert "this harness stopped `ant test.compile`" in ours
    assert "2400 seconds" in ours
    assert jvm_coverage.stopped_by_us(0, 2400.0, "`ant test.compile`") is None
    assert jvm_coverage.stopped_by_us(1, 2400.0, "`ant test.compile`") is None


def test_the_artifact_target_is_named_on_the_row_only_when_there_was_one():
    assert ant_trace.ran_before(None) == []
    assert ant_trace.ran_before("dist") == ["ant dist"]


def test_the_verdict_reads_a_field_and_a_person_reads_the_sentence():
    """`what_this_row_still_owes` decides a suite ran from `tests_reported`, a declared field
    on the reading, because reading a decision out of prose is the rule this register forbids.
    Each driver sets it from the count its own runner reported, and leaves it absent rather
    than zero where no count was printed: a zero says the suite ran nothing, which is a claim
    about somebody's repository."""
    assert ant_trace.tests_counted(ANT_TWO_TASKS) == 1366
    assert ant_trace.tests_counted("BUILD FAILED") is None
    assert bazel_trace.xml_tests('<testsuite name="x" tests="41" failures="0">') == 41
    assert bazel_trace.xml_tests("<testsuite/>") is None


def test_the_largest_count_wins_because_a_truncated_run_reports_fewer():
    """Repeated runs of one suite report the same number, so the choice only bites a run this
    harness stopped part way, which reports fewer tests than one that finished."""
    reading = {"value": "n/a", "band": "n/a", "details": "x"}
    assert ant_trace._with_count(reading, [])  == reading
    assert ant_trace._with_count(reading, [900, 1366, 1366])["tests_reported"] == 1366


def test_bazels_target_count_is_never_lifted_onto_the_test_count():
    """Bazel's "Executed 2 out of 2 tests" counts TARGETS, and a target is a whole module's
    suite. Lifting it onto `tests_reported` would say a repository ran two tests when it ran
    thousands, so the field comes from each target's JUnit XML instead."""
    assert bazel_trace.executed(BAZEL_TEST_OUTPUT) == (2, 2)
    assert bazel_trace.xml_tests(BAZEL_TEST_OUTPUT) is None


# What Bazel wrote for //platform/util:util-tests_test on 2026-11-13, captured. The runner
# produced no JUnit report of its own, so Bazel wrote a stand-in whose one testcase names the
# TARGET, and the process had been killed rather than returning a verdict.
BAZEL_TARGET_LEVEL_XML = """<?xml version="1.0" encoding="UTF-8"?>
<testsuites>
  <testsuite name="platform/util/util-tests_test" tests="1" failures="0" errors="1">
    <testcase name="platform/util/util-tests_test" classname="" status="run" duration="6737"><error message="exited with error code 137"></error></testcase>
  </testsuite>
</testsuites>
"""


def test_a_target_level_report_is_not_a_count_of_tests():
    """`tests="1"` on that report counts the target, and the same run's log holds thousands
    of named tests. Reading it would say the repository ran one test."""
    assert bazel_trace.a_target_level_report(BAZEL_TARGET_LEVEL_XML) is True
    assert bazel_trace.xml_tests(BAZEL_TARGET_LEVEL_XML) == 1
    per_test = ('<testsuite name="FileUtilLightTest" tests="41" failures="0">'
                '<testcase name="isAncestor" classname="FileUtilLightTest"/></testsuite>')
    assert bazel_trace.a_target_level_report(per_test) is False
    assert bazel_trace.xml_tests(per_test) == 41


def test_a_process_the_host_killed_is_not_a_failing_test():
    """Bazel prints FAILED for a target whose process was killed exactly as it does for one
    whose assertions failed, so the output alone cannot tell them apart and the tally scored
    0/1. Its own report can: `failures="0" errors="1"` beside `exited with error code 137`,
    which is 128 plus SIGKILL. The kernel log named the cause, `Out of memory: Killed process
    1523770 (java)`, on a machine four measurement lanes were sharing."""
    assert bazel_trace.killed_by_a_signal(BAZEL_TARGET_LEVEL_XML) == "137"
    assert bazel_trace.killed_by_a_signal('<error message="exited with error code 1">') is None
    assert bazel_trace.killed_by_a_signal("<testsuite/>") is None


def test_a_compiled_output_directory_is_test_output_by_its_name():
    assert jvm_coverage.is_test_output("build/tests/lombok") is True
    assert jvm_coverage.is_test_output("build/teststubs") is True
    assert jvm_coverage.is_test_output("target/test-classes") is True
    assert jvm_coverage.is_test_output("build/lombok-main") is False
    assert jvm_coverage.is_test_output("testenv/eclipse/plugins") is False


def test_the_agent_appends_so_several_jvms_can_record_into_one_file():
    said = jvm_coverage.agent_option(pathlib.Path("/a/agent.jar"), pathlib.Path("/b/j.exec"))
    assert said == "-javaagent:/a/agent.jar=destfile=/b/j.exec,append=true"


@boundary
def _class_file(where: pathlib.Path, name: str) -> None:
    """Write one compiled-class file where the walk under test will find it.

    Declared an edge, which is what it is: the tests below decide what a tree should hold
    and this writes it. Four bytes, because `class_directories` reads a file's suffix and
    its name and never its contents, and a real class file would be four kilobytes of
    bytecode nothing here looks at."""
    where.mkdir(parents=True, exist_ok=True)
    (where / f"{name}.class").write_bytes(b"\xca\xfe\xba\xbe")


def test_only_the_compiled_classes_this_repository_has_source_for_are_measured(tmp_path):
    """Ant names no output directory, so ownership is read by matching class names against
    source names. lombok's build writes repackaged ASM beside its own classes, and counting
    ASM's branches as decisions lombok's tests failed to reach is a wrong denominator."""
    (tmp_path / "src" / "core" / "lombok" / "core").mkdir(parents=True)
    (tmp_path / "src" / "core" / "lombok" / "core" / "AST.java").write_text("class AST {}")
    _class_file(tmp_path / "build" / "main" / "lombok" / "core", "AST")
    _class_file(tmp_path / "build" / "deps" / "org" / "objectweb" / "asm", "ClassReader")
    found = jvm_coverage.class_directories(tmp_path, 200)
    assert [one.name for one in found["directories"]] == ["core"]
    assert found["third_party"] == 1
    assert found["duplicates"] == 0
    assert found["stopped_at_limit"] is False


def test_a_second_copy_of_the_same_class_is_left_out_because_jacoco_refuses_it(tmp_path):
    """`Can't add different class with same name` is how JaCoCo refuses a whole report, and
    lombok compiles `lombok/eclipse/agent/EclipseLoaderPatcherTransplants` twice."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "agent").mkdir()
    (tmp_path / "src" / "agent" / "Transplants.java").write_text("class Transplants {}")
    _class_file(tmp_path / "build" / "t" / "agent", "Transplants")
    _class_file(tmp_path / "build" / "t" / "Class50" / "agent", "Transplants")
    found = jvm_coverage.class_directories(tmp_path, 200)
    assert len(found["directories"]) == 1
    assert found["duplicates"] == 1


def test_the_test_output_directory_is_left_out_of_what_the_tests_are_said_to_cover(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "core").mkdir()
    (tmp_path / "src" / "core" / "AST.java").write_text("class AST {}")
    (tmp_path / "src" / "core" / "ASTTest.java").write_text("class ASTTest {}")
    _class_file(tmp_path / "build" / "main" / "core", "AST")
    _class_file(tmp_path / "build" / "tests" / "core", "ASTTest")
    found = jvm_coverage.class_directories(tmp_path, 200)
    assert [one.parent.name for one in found["directories"]] == ["main"]


def test_the_limit_is_ours_and_a_reading_that_hit_it_loses_its_band(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a").mkdir()
    (tmp_path / "src" / "a" / "One.java").write_text("class One {}")
    (tmp_path / "src" / "b").mkdir()
    (tmp_path / "src" / "b" / "Two.java").write_text("class Two {}")
    _class_file(tmp_path / "build" / "x" / "a", "One")
    _class_file(tmp_path / "build" / "y" / "b", "Two")
    found = jvm_coverage.class_directories(tmp_path, 1)
    assert len(found["directories"]) == 1
    assert found["stopped_at_limit"] is True


def test_a_maven_repository_is_left_to_the_lane_that_already_measures_it(tmp_path):
    """`driver_for` returning None is what keeps the 43 Maven and Gradle repositories this
    lane shares a machine with out of these drivers entirely."""
    (tmp_path / "pom.xml").write_text("<project/>")
    (tmp_path / "build.xml").write_text("<project/>")
    assert build_systems.driver_for(tmp_path) is None


def test_an_ant_repository_goes_to_the_ant_driver(tmp_path):
    (tmp_path / "build.xml").write_text("<project/>")
    driver = build_systems.driver_for(tmp_path)
    assert driver is not None
    assert driver["name"] == "Apache Ant"


def test_a_repository_with_both_a_bazel_module_and_an_ant_build_file_goes_to_bazel(tmp_path):
    """JetBrains/intellij-community's shape. Its root `build.xml` has two targets and both
    print "Using ant is OBSOLETE", so an Ant driver asked first would take a repository Ant
    does not build."""
    (tmp_path / "MODULE.bazel").write_text("module(name='x')")
    (tmp_path / "build.xml").write_text("<project/>")
    driver = build_systems.driver_for(tmp_path)
    assert driver is not None
    assert driver["name"] == "Bazel"


def test_a_make_and_jtreg_repository_needs_all_three_markers(tmp_path):
    (tmp_path / "configure").write_text("#!/bin/sh\n")
    (tmp_path / "make").mkdir()
    (tmp_path / "make" / "Main.gmk").write_text("all:\n")
    assert build_systems.driver_for(tmp_path) is None
    (tmp_path / "test" / "jdk").mkdir(parents=True)
    (tmp_path / "test" / "jdk" / "TEST.ROOT").write_text("groups=TEST.groups\n")
    driver = build_systems.driver_for(tmp_path)
    assert driver is not None
    assert driver["name"] == "make and jtreg"


def test_every_driver_in_the_table_offers_the_four_functions_both_indicators_ask_for():
    """The table is what `indicators` and the panel driver's install step both read, and a
    row missing a function would fail one of them at the moment it measured a repository."""
    for driver in build_systems.DRIVERS:
        assert driver["name"]
        for key in ("recognises", "coverage", "determinism", "install"):
            assert callable(driver[key]), f"{driver['name']} has no {key}"
