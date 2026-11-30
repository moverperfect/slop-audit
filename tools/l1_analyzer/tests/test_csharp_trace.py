"""The C# runtime harness (L1.19 Cobertura branch coverage, L1.20 repeat-run determinism).

Pure values in, verdict out. No fixture, no stub, no monkeypatch.

The old tests replaced _dotnet and _run_untrusted with a fake that both answered
`dotnet --version` and wrote the Cobertura report the module then read back, so the parser was
proved against the test's own XML and `dotnet test` could have been invoked with any flags at
all. The decisions those tests defended are now extracted: `_coverage_verdict(branches,
returncode, sdk, 300.0)` and `_determinism_verdict(outcomes, sdk, 300.0)` take plain values and return the
L1Result, so the bands, the not-run guard and the two coverage refusals are asserted directly.
What still needs a real .NET SDK and a real project fixture is the I/O half: that `dotnet test`
is invoked with the flags the docstring claims, in the repository, and that the report is found
where the collector writes it.
"""

from l1_analyzer import (
    csharp_trace,
    dotnet_flags,
    dotnet_host,
    dotnet_layout,
    dotnet_output,
    dotnet_supplied,
)
from l1_analyzer.boundary import boundary


def test_ran_tests_detects_execution():
    assert csharp_trace._ran_tests("Passed!  - Failed: 0, Total: 5")
    assert csharp_trace._ran_tests("Failed!  - Failed: 2, Total: 5")
    assert not csharp_trace._ran_tests("Build FAILED. error CS0246")


# --- the L1.19 verdict, extracted so it can be asserted without faking a run ---------------
#
# Written before `_coverage_verdict` exists. The deleted tests replaced both `_dotnet` and
# `_run_untrusted` with a fake that answered `dotnet --version` and wrote the Cobertura report
# the module then read back, so the band table was proved against the test's own XML and
# `dotnet test` could have been invoked with any flags at all. The claims are real and are
# restated here as values.

def test_a_completed_run_yields_the_covered_share_and_its_band():
    r = csharp_trace._coverage_verdict((38, 40), 0, "dotnet 8.0.401", 300.0, "", None, "collector", a_test_ran=True, note="", tests_only=True)
    assert r["value"] == 95.0 and r["band"] == "Healthy"
    assert "38/40 decision branches" in r["details"]
    assert "suite passed" in r["details"] and "dotnet 8.0.401" in r["details"]


def test_what_the_run_did_decides_whether_the_share_is_published():
    """Two readings of the same (covered, valid) pair, separated only by how the run ended. A
    suite that failed is still measured, because coverage from a red suite is true and is not
    the same evidence as coverage from a green one. A suite that timed out is not measured at
    all, because the share it reached is a share of the tests that got to run.

    One table rather than two near-identical functions: L1.21.1 flagged the pair on
    2026-11-11, and it was right, since what separated them was an exit code and a word."""
    readings = {
        1: ((7, 10), 70.0, "Not Healthy", "suite exit 1"),
        124: ((38, 40), "n/a", "n/a", "timed out"),
    }
    for returncode, (branches, value, band, word) in readings.items():
        got = csharp_trace._coverage_verdict(branches, returncode, "dotnet 8", 300.0, "",
                                             None, "collector", a_test_ran=True, note="", tests_only=True)
        assert (got["value"], got["band"]) == (value, band), returncode
        assert word in got["details"], returncode


def test_the_coverage_band_boundaries_follow_the_spec():
    def band(covered, valid):
        return csharp_trace._coverage_verdict((covered, valid), 0, "d", 300.0, "", None, "collector", a_test_ran=True, note="", tests_only=True)["band"]
    assert band(95, 100) == "Healthy"        # above 90
    assert band(90, 100) == "Not Healthy"    # 90 exactly is not above 90
    assert band(60, 100) == "Not Healthy"    # 60 exactly is the floor
    assert band(59, 100) == "Slop"           # just under the floor


def test_a_run_that_wrote_no_cobertura_report_names_a_suite_nothing_traced():
    # No report here means a suite ran and nothing traced it, NOT that coverage is 0, and no
    # longer that the collector is unreferenced: this harness supplies the collector itself,
    # so a reader told to reference coverlet.collector would configure something that was
    # never missing. A run where no test executed is refused before it reaches this.
    r = csharp_trace._coverage_verdict(None, 0, "d", 300.0, "MSBUILD : error MSB1003", None, "collector", a_test_ran=True, note="", tests_only=True)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "nothing traced the code under test" in r["details"]
    assert "needs coverlet.collector in the test project" not in r["details"]


def test_branches_valid_of_zero_is_absent_not_zero_percent_and_carries_its_remedy():
    # Nothing had a branch to cover, usually because the code under test sits in the test
    # assembly. 0.0 here would band Slop and read as measured-and-terrible.
    r = csharp_trace._coverage_verdict((0, 0), 0, "d", 300.0, "", None, "collector", a_test_ran=True, note="", tests_only=True)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "test assembly" in r["details"] and "separate project" in r["details"]


# --- the L1.20 verdict, extracted so the per-run outcomes can be asserted ------------------

_PASSED = "Passed!  - Failed: 0, Passed: 5, Skipped: 0, Total: 5\n"
_FAILED = "Failed!  - Failed: 2, Passed: 3, Skipped: 0, Total: 5\n"


def test_every_run_passing_is_healthy():
    r = csharp_trace._determinism_verdict([(0, _PASSED)] * 5, "dotnet 8.0.401", 300.0)
    assert r["value"] == "5/5" and r["band"] == "Healthy"
    assert "dotnet 8.0.401" in r["details"]


def test_the_detail_says_the_order_was_scheduler_varied_not_seed_controlled():
    # dotnet test takes no seed, so claiming a controlled shuffle would overstate the measure.
    r = csharp_trace._determinism_verdict([(0, _PASSED)] * 5, "d", 300.0)
    assert "scheduler-varied" in r["details"] and "not seed-controlled" in r["details"]


def test_one_failing_run_is_not_healthy_and_the_run_carries_its_first_line():
    outcomes = [(0, _PASSED), (0, _PASSED), (1, _FAILED), (0, _PASSED), (0, _PASSED)]
    r = csharp_trace._determinism_verdict(outcomes, "d", 300.0)
    assert r["value"] == "4/5" and r["band"] == "Not Healthy"
    assert "run 3: Failed!  - Failed: 2, Passed: 3, Skipped: 0, Total: 5" in r["details"]


def test_two_failing_runs_are_slop():
    outcomes = [(0, _PASSED), (1, _FAILED), (1, _FAILED), (0, _PASSED), (0, _PASSED)]
    assert csharp_trace._determinism_verdict(outcomes, "d", 300.0)["band"] == "Slop"


def test_at_most_three_failing_runs_are_named():
    r = csharp_trace._determinism_verdict([(1, _FAILED)] * 5, "d", 300.0)
    assert r["value"] == "0/5" and r["band"] == "Slop"
    assert r["details"].count("run ") == 3


def test_a_run_where_the_suite_never_executed_is_not_a_determinism_result():
    # A build error is not flakiness. 0/5 here would read as a flaky suite.
    outcomes = [(0, _PASSED), (1, "Build FAILED. error CS0246: type or namespace not found")]
    r = csharp_trace._determinism_verdict(outcomes, "dotnet 8", 300.0)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "run 2" in r["details"] and "did not run" in r["details"]
    assert "dotnet 8" in r["details"]


def test_the_run_that_never_executed_carries_what_dotnet_printed():
    """Eleven of the 22 C# rows measured on 2026-11-10 said only "no test project built or
    executed" and none said which of five unrelated walls the run hit."""
    outcomes = [(1, ("Determining projects to restore...\n"
                     "error MSB4278: The imported file VCTargetsPath does not exist\n"))]
    r = csharp_trace._determinism_verdict(outcomes, "dotnet 10.0.403", 300.0)
    assert "MSB4278" in r["details"]


def test_a_timed_out_run_stops_the_count_and_names_its_run():
    r = csharp_trace._determinism_verdict([(0, _PASSED), (0, _PASSED), (124, "")], "d", 300.0)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "timed out" in r["details"] and "run 3" in r["details"]


def test_a_terminal_run_stops_the_remaining_runs_from_being_made():
    # The harness hands the outcomes over lazily, so the verdict returning at run 1 is what
    # stops runs 2 and 3 from each burning a full timeout.
    made = []

    def outcomes():
        for attempt, pair in enumerate([(124, ""), (0, _PASSED), (0, _PASSED)], start=1):
            made.append(attempt)
            yield pair

    csharp_trace._determinism_verdict(outcomes(), "d", 300.0)
    assert made == [1]


def test_no_runs_at_all_is_absent_not_a_clean_sweep():
    # 0 of 0 satisfies "every run passed". It must not band Healthy.
    r = csharp_trace._determinism_verdict([], "d", 300.0)
    assert r["band"] == "n/a" and r["value"] == "n/a"


# --- coverlet is supplied by the harness, not required of the test project -----------------

def test_the_collector_is_named_by_version_and_pinned_by_digest():
    # Nine of the twelve C# repositories measured by 2026-11-05 reported no coverage because
    # their test projects do not reference coverlet.collector. The test platform finds no
    # collector, prints "Unable to find a datacollector", and reports the suite as passed with
    # no coverage at all: a green run and a silent absence.
    assert dotnet_supplied._COVERLET_VERSION in dotnet_supplied._COVERLET_URL
    assert dotnet_supplied._COVERLET_SHA512.endswith("==")
    assert len(dotnet_supplied._COVERLET_SHA512) == 88, "a base64 sha512 is 88 characters"


def test_the_adapter_folder_is_the_one_every_host_can_load():
    # The package ships four framework folders. netstandard2.0 is chosen because the test
    # platform loads an adapter built for it under any host, so nothing has to guess which
    # framework the project targets. Verified against a net10.0 host on 2026-11-07: the
    # netstandard2.0 collector produced the same 2-of-4 report as the net10.0 one.
    assert dotnet_supplied._COVERLET_ADAPTER == "build/netstandard2.0"


def test_a_report_that_was_never_written_blames_the_suite_not_a_missing_package():
    # The reason had to change with the mechanism. "needs coverlet.collector in the test
    # project" would send a reader to add a package reference that was never the problem,
    # because this harness supplies the collector itself.
    r = csharp_trace._coverage_verdict(None, 0, "dotnet 9", 300.0, "", None, "collector", a_test_ran=True, note="", tests_only=True)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "coverlet" in r["details"] and "supplied" in r["details"]
    assert "needs coverlet.collector" not in r["details"]


def test_the_measured_detail_names_the_coverlet_version_that_produced_it():
    # A number from one version of an instrument is not comparable with a number from
    # another, so the version travels with the number.
    r = csharp_trace._coverage_verdict((2, 4), 0, "dotnet 9", 300.0, "", None, "collector", a_test_ran=True, note="", tests_only=True)
    assert r["value"] == 50.0
    assert dotnet_supplied._COVERLET_VERSION in r["details"]


def test_every_cobertura_report_is_summed_not_just_the_first():
    """Coverlet writes one report per test project into a GUID-named directory, so reading
    one of them scored a solution on whichever GUID sorted first and the figure moved between
    runs of the same repository. microsoft/semantic-kernel writes 34: the first alone gave
    434/4705 on one run and 0/6837 on another, and all 34 summed give 20449/206658."""
    first = '<coverage branches-covered="434" branches-valid="4705">'
    second = '<coverage branches-covered="0" branches-valid="6837">'
    third = '<coverage branches-covered="2663" branches-valid="5133">'
    assert csharp_trace._all_totals([first], "branches") == (434, 4705)
    assert csharp_trace._all_totals([first, second, third], "branches") == (3097, 16675)


def test_a_report_that_counted_zero_lowers_the_total_rather_than_vanishing():
    """A project whose tests covered nothing is a zero and not an absence, so it belongs in
    the denominator. Dropping it would raise the share by removing the code it failed to
    cover."""
    covered = '<coverage branches-covered="50" branches-valid="100">'
    nothing = '<coverage branches-covered="0" branches-valid="100">'
    assert csharp_trace._all_totals([covered, nothing], "branches") == (50, 200)


def test_only_an_unknown_schema_everywhere_is_an_absence():
    """None means no report carried branch attributes at all, which is a schema this reader
    does not know. One readable report among unreadable ones is still a measurement."""
    good = '<coverage branches-covered="7" branches-valid="9">'
    assert csharp_trace._all_totals(['<nope/>', '<also-nope/>'], "branches") is None
    assert csharp_trace._all_totals(['<nope/>', good], "branches") == (7, 9)


# --- what `dotnet test` is handed, and in which spelling ----------------------------------

@boundary
def _write_solution(folder, name, *projects):
    """A solution file naming `projects`, with each of those project files beside it.

    The projects are written too, because a solution naming a project that is not there is
    one `_runnable` refuses: StockSharp's root solution names 471 and 382 of them live in
    sibling repositories the clone does not contain."""
    folder.mkdir(parents=True, exist_ok=True)
    for project in projects:
        (folder / project).parent.mkdir(parents=True, exist_ok=True)
        (folder / project).write_text("<Project/>")
    body = "".join(f'<Project Path="{project}" />' for project in projects)
    (folder / name).write_text(f"<Solution>{body}</Solution>")
    return folder / name


def test_a_solution_at_the_root_is_named_rather_than_left_to_dotnet(tmp_path):
    """Returning None for a root solution cost two repositories their coverage. StockSharp
    keeps three solutions at its root and `dotnet test` with no argument refused with
    MSB1011; files-community/Files keeps one and its runner refused a directory outright."""
    _write_solution(tmp_path, "Thing.slnx", "src/Thing.Tests/Thing.Tests.csproj")
    assert dotnet_layout.solution(tmp_path) == "Thing.slnx"


def test_a_solution_that_can_run_a_test_beats_the_alphabet(tmp_path):
    """DevToys keeps four solutions in `src/`, and the alphabetically first holds one
    project: its NUKE build script. `dotnet test` on it runs no test at all."""
    _write_solution(tmp_path, "Build.sln", "build/_build.csproj")
    _write_solution(tmp_path, "DevToys-Linux.sln", "app/DevToys.UnitTests.csproj")
    assert dotnet_layout.solution(tmp_path) == "DevToys-Linux.sln"


def test_a_solution_naming_a_project_that_is_not_there_is_passed_over(tmp_path):
    """StockSharp's root solution names 382 projects that live in sibling repositories, and
    `dotnet test` stopped on MSB3202 before building anything. `StockSharp_Tests.slnx` names
    22 and has them all."""
    _write_solution(tmp_path, "StockSharp_Tests.slnx", "Tests/Tests.csproj")
    (tmp_path / "StockSharp.slnx").write_text(
        '<Solution><Project Path="../Connectors/ZeroX/ZeroX.Tests.csproj" /></Solution>')
    assert dotnet_layout.solution(tmp_path) == "StockSharp_Tests.slnx"


def test_a_solution_four_folders_down_is_still_found(tmp_path):
    """QuestPDF keeps its solution at `src/dotnet/library/QuestPDF.slnx`. Three levels of
    search found nothing there and `dotnet test` reported MSB1003 against the repository."""
    _write_solution(tmp_path / "src" / "dotnet" / "library", "QuestPDF.slnx",
                    "QuestPDF.UnitTests/QuestPDF.UnitTests.csproj")
    assert dotnet_layout.solution(tmp_path) == "src/dotnet/library/QuestPDF.slnx"


def test_a_solution_beats_a_project_and_a_shallow_file_beats_a_deep_one(tmp_path):
    """A solution builds every project it names; a project builds only itself."""
    (tmp_path / "Thing.csproj").write_text("<Project/>")
    _write_solution(tmp_path, "Thing.sln", "Thing.Tests/Thing.Tests.csproj")
    _write_solution(tmp_path / "src", "Deeper.sln", "Deeper.Tests/Deeper.Tests.csproj")
    assert dotnet_layout.solution(tmp_path) == "Thing.sln"


def test_the_console_driver_is_pointed_at_every_built_test_project(tmp_path):
    """coverlet's console driver takes directories of assemblies, not projects, so the harness
    has to find where `dotnet build` put each test project's output. A test project targeting
    two frameworks has two output directories and each holds its own copy of the code under
    test, so both are instrumented; a project that is not a test project is not."""
    (tmp_path / "tests" / "Acme.Tests").mkdir(parents=True)
    (tmp_path / "src" / "Acme").mkdir(parents=True)
    (tmp_path / "Acme.sln").write_text(
        'Project("{X}") = "Acme.Tests", "tests/Acme.Tests/Acme.Tests.csproj", "{A}"\n'
        'Project("{X}") = "Acme", "src/Acme/Acme.csproj", "{B}"\n')
    for framework in ("net8.0", "net10.0"):
        built = tmp_path / "tests" / "Acme.Tests" / "bin" / "Debug" / framework
        built.mkdir(parents=True)
        (built / "Acme.Tests.dll").write_bytes(b"")
    product = tmp_path / "src" / "Acme" / "bin" / "Debug" / "net8.0"
    product.mkdir(parents=True)
    (product / "Acme.dll").write_bytes(b"")

    found = dotnet_layout.test_modules(tmp_path, "Acme.sln")
    assert [path.parent.name for path in found] == ["net10.0", "net8.0"]
    assert {path.stem for path in found} == {"Acme.Tests"}


def test_a_repository_that_collects_its_output_in_artifacts_is_still_found(tmp_path):
    """App-vNext/Polly sets `UseArtifactsOutput`, so `dotnet build` writes to
    `artifacts/bin/<project>/<configuration>_<framework>/` and nothing lands beside the
    project. Looking only beside the project reported that the build produced no test project
    while it had just produced eleven."""
    (tmp_path / "tests" / "Acme.Tests").mkdir(parents=True)
    (tmp_path / "Acme.sln").write_text(
        'Project("{X}") = "Acme.Tests", "tests/Acme.Tests/Acme.Tests.csproj", "{A}"\n')
    built = tmp_path / "artifacts" / "bin" / "Acme.Tests" / "debug_net8.0"
    built.mkdir(parents=True)
    (built / "Acme.Tests.dll").write_bytes(b"")

    assert dotnet_layout.test_modules(tmp_path, "Acme.sln") == [built / "Acme.Tests.dll"]


def test_a_build_that_produced_no_test_module_is_not_a_zero(tmp_path):
    """Nothing to instrument is nothing measured. A build that produced no test module leaves
    the console driver with no directory, and a run made anyway would report a suite that
    covered nothing rather than a build that produced nothing."""
    (tmp_path / "Acme.sln").write_text(
        'Project("{X}") = "Acme.Tests", "tests/Acme.Tests/Acme.Tests.csproj", "{A}"\n')
    assert dotnet_layout.test_modules(tmp_path, "Acme.sln") == []


def test_an_sdk_no_root_can_serve_names_the_roots_and_keeps_dotnets_words():
    """dotnet/orleans pins 11.0.100-rc.3.26522.148 with "rollForward": "disable", so no
    released SDK satisfies it and `dotnet` refuses before building anything. "No SDK was
    found" would read as an empty machine; the count and `dotnet`'s own line say which
    version was asked for and that three roots were tried."""
    said = "A compatible .NET SDK was not found. | Requested SDK version: 11.0.100"
    refusal = dotnet_host._cannot_serve(3, said)
    assert "3 SDK roots" in refusal and "global.json" in refusal
    assert said in refusal
    assert dotnet_host._cannot_serve(1, "").endswith("building anything")


def test_a_tree_with_no_project_file_is_an_absence_with_its_own_reason(tmp_path):
    (tmp_path / "README.md").write_text("no code here")
    assert dotnet_layout.solution(tmp_path) is None
    assert "nothing to build" in dotnet_layout.NO_TARGET


def test_the_platform_runner_opt_in_is_read_from_either_file(tmp_path):
    """`dotnet test` becomes a different command when a repository opts in: the positional
    path becomes `--solution`, and `--collect` stops being an option at all."""
    assert not dotnet_layout.testing_platform(tmp_path)
    (tmp_path / "global.json").write_text(
        '{"sdk": {"version": "10.0.403"}, "test": {"runner": "Microsoft.Testing.Platform"}}')
    assert dotnet_layout.testing_platform(tmp_path)


def test_a_global_json_that_pins_only_an_sdk_is_not_an_opt_in(tmp_path):
    (tmp_path / "global.json").write_text('{"sdk": {"version": "10.0.403"}}')
    assert not dotnet_layout.testing_platform(tmp_path)


def test_vstest_takes_the_path_as_a_positional_argument():
    assert dotnet_flags.naming("Thing.slnx", testing_platform=False)[0] == "Thing.slnx"


def test_only_vstest_is_told_on_the_command_line_not_to_reuse_nodes():
    """MSBuild keeps its worker nodes alive for the next invocation and Roslyn keeps a
    compiler server, and both outlive the run: 48 of the 181 dotnet processes on bigvps on
    2026-11-11 were orphaned to init, the oldest over ten hours old, and a suite measured
    beside them hits the timeout and is read as the repository's failure.

    `dotnet test` hands MSBuild arguments through on the VSTest path. The platform runner
    parses its own command line and would refuse an unknown switch, costing that repository
    its row, so it is told by the environment instead."""
    assert dotnet_flags.NO_NODE_REUSE_FLAG in dotnet_flags.naming("x.slnx", False)
    assert dotnet_flags.NO_NODE_REUSE_FLAG not in dotnet_flags.naming("x.slnx", True)
    assert dotnet_flags.NO_NODE_REUSE == {"MSBUILDDISABLENODEREUSE": "1"}


def test_the_platform_runner_takes_a_solution_or_a_project_flag():
    """It refuses a bare path: "Specifying a directory for 'dotnet test' should be via
    '--project' or '--solution'"."""
    assert dotnet_flags.naming("Files.slnx", testing_platform=True)[:2] == [
        "--solution", "Files.slnx"]
    assert dotnet_flags.naming("src/Thing.csproj", testing_platform=True)[:2] == [
        "--project", "src/Thing.csproj"]


def test_every_run_asks_for_the_windows_targeting_packs():
    """One Windows project fails a whole solution with NETSDK1100 on Linux, so the portable
    test projects beside it are never built. JamesNK/Newtonsoft.Json read the same 84.2 per
    cent over twice the branches once a second target framework of its test project built."""
    for platform in (True, False):
        assert "-p:EnableWindowsTargeting=true" in dotnet_flags.naming("x.sln", platform)


def test_each_runner_is_measured_by_the_driver_it_can_carry():
    """A repository that opted into Microsoft.Testing.Platform was refused by name until
    2026-11-11, and 17 of the 72 unmeasured C# repositories opt in. The platform runner takes
    no VSTest data collector, so those are driven by coverlet's console instead, which
    instruments the built test projects on disk before the runner starts them."""
    assert csharp_trace._DRIVER_FOR[True] == "console"
    assert csharp_trace._DRIVER_FOR[False] == "collector"
    assert set(csharp_trace._DRIVERS) == {"console", "collector"}


def test_a_number_says_which_coverlet_door_it_came_through():
    """Two drivers, one indicator, so the row has to name which one ran. A console figure read
    as a collector figure would hide that the suite was instrumented on disk rather than traced
    in the test host."""
    console = csharp_trace._coverage_verdict((2, 4), 0, "dotnet 11.0.100", 300.0, "", None,
                                             "console", a_test_ran=True, note="", tests_only=True)
    assert dotnet_layout.TESTING_PLATFORM in console["details"]
    assert dotnet_supplied._CONSOLE_VERSION in console["details"]
    collector = csharp_trace._coverage_verdict((2, 4), 0, "dotnet 11.0.100", 300.0, "", None,
                                               "collector", a_test_ran=True, note="", tests_only=True)
    assert "XPlat Code Coverage" in collector["details"]


# --- a report from a run that executed nothing ---------------------------------------------

def test_a_test_host_that_never_started_leaves_no_run_summary():
    """Devolutions/UniGetUI built its test assembly for arm64, found no arm64 runtime on an
    x64 host, and left a report counting 0 of 432 branches. That is 0.0 per cent, which bands
    Slop and reads as a project whose tests reach nothing."""
    aborted = ("A total of 1 test files matched the specified pattern.\n"
               "Could not find 'dotnet' host for the 'ARM64' architecture.\n"
               "Test Run Aborted.\n")
    assert not csharp_trace._ran_tests(aborted)
    assert "executed nothing" in csharp_trace._NOTHING_RAN


def test_a_run_that_reached_its_banner_did_execute():
    assert csharp_trace._ran_tests("A total of 1 test files matched the specified pattern.\n"
                                  "Failed!  - Failed: 1, Passed: 336, Total: 337\n")


def test_both_streams_reach_the_reader():
    """`dotnet test` prints the build and the test banners on stdout and the test host's own
    refusal to start on stderr, and `disclosure.tail` reads the second only when the first is
    empty. Cysharp/UniTask's refusal kept "A total of 1 test files matched the specified
    pattern" and threw away the line naming the .NET 7 runtime it could not find."""
    both = csharp_trace._printed("a total of 1 test files matched", "framework_version=7.0.0")
    assert csharp_trace._run_summary(both).endswith("framework_version=7.0.0")


# --- a solution one project cannot build --------------------------------------------------

def test_the_test_projects_a_solution_names_are_found_without_the_ones_it_does_not(tmp_path):
    """louthy/language-ext ships Samples/TestBed.WPF, which will not restore on Linux, beside
    LanguageExt.Tests, which runs by itself. `dotnet test` on the solution builds both and
    runs neither, so the fallback needs the test projects and only those."""
    (tmp_path / "Tests").mkdir()
    (tmp_path / "Samples").mkdir()
    (tmp_path / "Tests" / "LanguageExt.Tests.csproj").write_text("<Project />")
    (tmp_path / "Samples" / "TestBed.WPF.csproj").write_text("<Project />")
    (tmp_path / "language-ext.sln").write_text(
        'Project("{X}") = "LanguageExt.Tests", "Tests\\LanguageExt.Tests.csproj", "{A}"\n'
        'Project("{X}") = "TestBed.WPF", "Samples\\TestBed.WPF.csproj", "{B}"\n')
    assert dotnet_layout.named_tests(tmp_path, "language-ext.sln") == [
        "Tests/LanguageExt.Tests.csproj"]


def test_a_project_the_clone_does_not_hold_is_not_offered_to_the_fallback(tmp_path):
    """StockSharp.slnx names 471 projects and 382 of them live in sibling repositories. A
    fallback handed one of those spends a whole attempt on MSB3202."""
    (tmp_path / "Here.Tests.csproj").write_text("<Project />")
    (tmp_path / "s.slnx").write_text('<Project Path="Here.Tests.csproj" />'
                                     '<Project Path="../Away.Tests.csproj" />')
    assert dotnet_layout.named_tests(tmp_path, "s.slnx") == ["Here.Tests.csproj"]


def test_a_target_that_is_itself_a_project_has_nothing_to_fall_back_to(tmp_path):
    assert dotnet_layout.named_tests(tmp_path, "Only.Tests.csproj") == []


def test_a_figure_from_part_of_a_suite_carries_its_denominator():
    """A share measured over 4 of 11 test projects is a real measurement of a smaller thing.
    A reader not told the denominator reads it as the whole suite."""
    part = csharp_trace._coverage_verdict((2, 4), 0, "dotnet 10.0.403", 300.0, "", None,
                                          "collector", True,
                                          csharp_trace._partial_note(4, 11, "project"), tests_only=True)
    assert "4 of the 11 test projects" in part["details"]


# --- a test project that ships no VSTest adapter -------------------------------------------

def test_a_run_that_found_no_adapter_says_where_one_has_to_go(tmp_path):
    """louthy/language-ext's test project references xunit 2.7.0 and Microsoft.NET.Test.Sdk
    and not xunit.runner.visualstudio, so `dotnet test` loaded an assembly holding 1,456
    `[Fact]` methods and reported no test available. The adapter goes where VSTest's own
    message says the assembly is, and deciding that needs nothing fetched."""
    beside = tmp_path / "bin" / "Debug" / "net10.0"
    beside.mkdir(parents=True)
    (beside / "xunit.execution.dotnet.dll").write_text("")
    printed = (f"A total of 1 test files matched the specified pattern.\n"
               f"No test is available in {beside / 'LanguageExt.Tests.dll'}. Make sure that "
               f"test discoverer & executors are registered and platform & framework version "
               f"settings are appropriate and try again.\n")
    assert dotnet_supplied.adapter_wanted(printed) == (beside, "xunit")


def test_the_supplied_adapter_lands_in_the_build_output(tmp_path):
    """The copy, on its own, with a real source directory and a real destination."""
    source, beside = tmp_path / "supplied", tmp_path / "out"
    source.mkdir()
    beside.mkdir()
    (source / "xunit.runner.visualstudio.testadapter.dll").write_text("adapter")
    (source / "notes.txt").write_text("not a dll")
    dotnet_supplied.place_adapter(beside, source)
    assert (beside / "xunit.runner.visualstudio.testadapter.dll").read_text() == "adapter"
    assert not (beside / "notes.txt").exists()


def test_a_run_that_failed_for_another_reason_is_left_alone():
    """The trigger is VSTest's own sentence about discoverers, and nothing else. A build that
    failed or a test host that would not start must not have an adapter written into it."""
    assert dotnet_supplied.adapter_wanted("error NETSDK1100: set EnableWindowsTargeting") is None


def test_an_assembly_of_an_unknown_framework_gets_no_adapter(tmp_path):
    """Only a framework this harness carries an adapter for. A directory with no
    xunit.execution.dotnet.dll beside it is a test project whose runner is something else, and
    guessing xunit at it would report a missing adapter as the reason for whatever is wrong."""
    beside = tmp_path / "out"
    beside.mkdir()
    printed = (f"No test is available in {beside / 'Some.Tests.dll'}. Make sure that test "
               f"discoverer & executors are registered\n")
    assert dotnet_supplied.adapter_wanted(printed) is None


def test_a_machine_with_no_process_table_reaps_nothing_and_says_so(tmp_path):
    """macOS has no /proc. `_strays` iterated it unconditionally from inside a `finally`, so
    three real-toolchain fixtures went red on the laptop and passed on the Linux host. The
    question belongs at the edge, and a row from such a machine has to say that nobody looked
    rather than read as a machine that was found clean."""
    assert dotnet_host.process_table(tmp_path / "no-such-proc") is None
    assert "no readable process table" in dotnet_host.reaping_note(None)


def test_a_machine_with_a_process_table_adds_nothing_to_the_row(tmp_path):
    assert dotnet_host.process_table(tmp_path) == tmp_path
    assert dotnet_host.reaping_note(tmp_path) == ""


def test_the_reaper_reads_the_table_it_is_handed(tmp_path):
    """Handed a directory holding no process entries, it finds no strays and does not raise."""
    assert dotnet_host.strays(tmp_path, tmp_path) == []


def test_a_row_from_a_machine_that_could_not_look_says_so():
    clean = {"value": "1/1", "band": "n/a", "details": "1 of 1 runs passed cleanly"}
    got = csharp_trace._withheld(clean, [], dotnet_host.reaping_note(None))
    assert "no readable process table" in got["details"]


def test_a_count_over_part_of_a_suite_carries_no_band():
    """5 of 5 over two of a solution's nine test projects reads, in a column of bands,
    exactly like 5 of 5 over nine. A caveat in the prose beside a clean band is read as a
    clean band, because a reader comparing the column never sees the sentence."""
    whole = {"value": "5/5", "band": "Healthy", "details": "5 of 5 runs passed cleanly"}
    got = csharp_trace._withheld(whole, [csharp_trace._partial_note(2, 9, "project")], "")
    assert got["value"] == "5/5"
    assert got["band"] == "n/a"
    assert "2 of the 9 test projects" in got["details"]


def test_a_count_over_the_whole_suite_keeps_its_band():
    whole = {"value": "5/5", "band": "Healthy", "details": "5 of 5 runs passed cleanly"}
    assert csharp_trace._withheld(whole, [], "") == whole


def test_a_repair_pass_may_ask_for_fewer_runs(monkeypatch):
    """The authoritative panel is re-run with one repository in flight on an idle box, because
    L1.20 under contention records the host's load as the project's flakiness. A repair pass
    only asks whether the suite executes."""
    monkeypatch.delenv("PANEL_SEEDS", raising=False)
    assert csharp_trace._requested(5) == 5
    monkeypatch.setenv("PANEL_SEEDS", "1")
    assert csharp_trace._requested(5) == 1
    monkeypatch.setenv("PANEL_SEEDS", "9")
    assert csharp_trace._requested(5) == 5
    monkeypatch.setenv("PANEL_SEEDS", "nonsense")
    assert csharp_trace._requested(5) == 5


# --- a limit of ours is never a reading about the project ----------------------------------

def test_the_no_target_refusal_does_not_blame_our_depth_limit():
    """A bound this harness chose is never a reading about the project. The sentence names
    what was searched, because the five-level search and the unbounded search for a test
    project both have to come back empty before it is reached. dotnet/AspNetCore.Docs carried
    the old wording while holding 621 project files eight levels down."""
    assert "at any depth" in dotnet_layout.NO_TARGET
    assert "the repository holds no" in dotnet_layout.NO_TARGET


def test_a_suite_cut_off_by_our_budget_says_the_budget_was_ours():
    """The timeout refusal names the seconds it allowed and how to raise them, so a reader
    cannot mistake our limit for the project's property."""
    cut = csharp_trace._coverage_verdict(None, 124, "dotnet 10.0.403", 3600.0, "", None,
                                         "collector", a_test_ran=True, note="", tests_only=True)
    assert cut["band"] == "n/a"
    assert "timed out" in cut["details"]
    assert "3600" in cut["details"]


# --- a host that cannot start the test project it built ------------------------------------

def test_a_windows_test_host_names_the_runtime_this_host_lacks():
    """lepoco/wpfui's refusal read "error run failed: === COMMAND LINE ===", which is a
    command-line echo where the reason should be. The reason is in two facts the harness
    already holds: the framework the assembly was built for, spelled by its own output path,
    and the runtimes this dotnet root carries."""
    printed = ("/repo/tests/Wpf.Ui.UnitTests/bin/Debug/net10.0-windows/Wpf.Ui.UnitTests.dll : "
               "error run failed: === COMMAND LINE ===\n")
    asked = dotnet_host.missing_runtime(printed)
    assert asked == ("the test project built for net10.0-windows, whose test host needs",
                     "Microsoft.WindowsDesktop.App")
    said = dotnet_host.platform_wall(asked, {"Microsoft.NETCore.App",
                                               "Microsoft.AspNetCore.App"}, "Linux")
    assert "Microsoft.WindowsDesktop.App" in said
    assert "rather than a reading about it" in said


def test_the_host_s_own_download_link_is_read_when_no_build_path_was_echoed():
    """STranslate/STranslate's run echoed no build directory, so the path said nothing, while
    the .NET host printed the framework it could not find and named Linux as the operating
    system it could not find it on. That is better evidence than anything inferred here."""
    printed = ("To install missing framework, download: https://aka.ms/dotnet-core-applaunch?"
               "framework=Microsoft.WindowsDesktop.App&framework_version=10.0.0&arch=x64&"
               "rid=linux-x64&os=linux\nTest Run Aborted.\n")
    asked = dotnet_host.missing_runtime(printed)
    assert asked == ("the test host asked for", "Microsoft.WindowsDesktop.App")


def test_a_host_that_carries_the_runtime_says_nothing():
    asked = ("the test host asked for", "Microsoft.WindowsDesktop.App")
    assert dotnet_host.platform_wall(asked, {"Microsoft.WindowsDesktop.App"},
                                     "Windows") == ""


def test_a_portable_test_project_is_not_blamed_on_a_platform():
    """A net10.0 assembly names no platform and the output names no framework, so there is
    nothing to say. A refusal blaming a missing Windows runtime for an ordinary failure would
    send a reader to a wall that was never there."""
    assert dotnet_host.missing_runtime("/repo/t/bin/Debug/net10.0/T.dll : run failed") is None


def test_a_test_project_that_carries_the_runner_is_read_as_an_opt_in(tmp_path):
    """BornToBeRoot/NETworkManager declares Microsoft.Testing.Platform.MSBuild in its test
    project and nothing in its root files, and `dotnet test` then refused the VSTest path:
    "Testing with VSTest target is no longer supported by Microsoft.Testing.Platform on .NET
    10 SDK and later". Our choice of driver had become a build error on their row."""
    (tmp_path / "NETworkManager.Tests.csproj").write_text(
        '<Project><ItemGroup><PackageReference '
        'Include="Microsoft.Testing.Platform.MSBuild" Version="2.5.2" />'
        '</ItemGroup></Project>')
    assert dotnet_layout.testing_platform(tmp_path) is True


def test_a_project_that_carries_xunit_v3_is_read_the_same_way(tmp_path):
    """xunit v3 is built on the same platform and ships no VSTest adapter of its own."""
    (tmp_path / "Foo.Tests.csproj").write_text(
        '<Project><PackageReference Include="xunit.v3" Version="1.0.0" /></Project>')
    assert dotnet_layout.testing_platform(tmp_path) is True


def test_an_ordinary_vstest_project_is_not_read_as_an_opt_in(tmp_path):
    """xunit 2 with Microsoft.NET.Test.Sdk is the VSTest path, and reading it as the platform
    runner would send every such repository down a driver that cannot measure it."""
    (tmp_path / "Foo.Tests.csproj").write_text(
        '<Project><PackageReference Include="xunit" Version="2.7.0" />'
        '<PackageReference Include="Microsoft.NET.Test.Sdk" Version="17.7.0" /></Project>')
    assert dotnet_layout.testing_platform(tmp_path) is False


def test_a_project_that_is_not_a_test_project_is_not_consulted(tmp_path):
    """Only the test projects. A sample or a tool that happens to mention the platform says
    nothing about how this repository's tests run."""
    (tmp_path / "Sample.csproj").write_text(
        '<Project><PackageReference Include="Microsoft.Testing.Platform" /></Project>')
    assert dotnet_layout.testing_platform(tmp_path) is False


# --- a file NuGet will not find because of its case -----------------------------------------

def test_a_central_packages_file_in_the_wrong_case_is_pointed_at(tmp_path):
    """MaterialDesignInXAML/MaterialDesignInXamlToolkit ships `Directory.packages.props` with
    a lower-case p. Windows and macOS find it and a case-sensitive filesystem does not, so
    every PackageReference in the repository lost its version: "error NU1015: The following
    PackageReference item(s) do not have a version specified"."""
    shipped = tmp_path / "Directory.packages.props"
    shipped.write_text("<Project />")
    assert dotnet_layout.central_flags(tmp_path) == [
        f"-p:DirectoryPackagesPropsPath={shipped}"]


def test_a_central_packages_file_nuget_already_finds_is_left_alone(tmp_path):
    """The flag is for the case NuGet cannot find. Passing it when the convention was followed
    would put our path into a build that needed nothing from us."""
    (tmp_path / "Directory.Packages.props").write_text("<Project />")
    assert dotnet_layout.central_flags(tmp_path) == []


def test_a_repository_with_no_central_packages_file_gets_no_flag(tmp_path):
    assert dotnet_layout.central_flags(tmp_path) == []


# --- the same modules on a machine that is not this one -------------------------------------

def test_the_wall_names_the_operating_system_it_was_read_on():
    """The row used to assert "Microsoft publishes no Microsoft.WindowsDesktop.App for Linux"
    wherever a runtime was missing. A Windows runner is being stood up for the repositories
    that produced those rows, and on that machine the sentence would be false twice: the
    operating system is not Linux, and a runtime missing there is one nobody installed rather
    than one nobody publishes."""
    asked = ("the test host asked for", "Microsoft.WindowsDesktop.App")
    on_linux = dotnet_host.platform_wall(asked, {"Microsoft.NETCore.App"}, "Linux")
    on_windows = dotnet_host.platform_wall(asked, {"Microsoft.NETCore.App"}, "Windows")
    assert "on Linux carries only" in on_linux
    assert "on Windows carries only" in on_windows
    assert "for Linux" not in on_windows


def test_the_operating_system_is_read_from_the_host():
    """Three names are possible and any of them is an answer. An empty one is not, because a
    row reading "this dotnet root on  carries only" says nothing."""
    assert dotnet_host.operating_system() in ("Linux", "Darwin", "Windows") or \
        dotnet_host.operating_system() == "an unnamed operating system"


def test_both_spellings_of_the_muxer_are_looked_for():
    """The file is `dotnet` on Linux and macOS and `dotnet.exe` on Windows. A glob for one
    name would make an alternate SDK root on the Windows runner invisible."""
    import inspect
    source = inspect.getsource(dotnet_host._muxers)
    assert '"dotnet", "dotnet.exe"' in source


# --- a rule that lived in one indicator and not the other -----------------------------------

def test_both_indicators_reach_the_same_builder():
    """The defect class this file has now seen three times: a rule learned in one indicator
    and not the other. L1.19 had the per-project build fallback and L1.20 had none, so
    files-community/Files read n/a for coverage and 0/1 for determinism in the same run on the
    same clone, and wpfui published a coverage figure with no determinism count at all.

    Asserted on the source rather than by driving a build, because what went wrong was never
    a build: it was two call sites where there should have been one. A fixture would prove
    today's builds work and let the paths drift apart again tomorrow."""
    import inspect

    for function in (csharp_trace._platform_run, csharp_trace._module_outcomes):
        source = inspect.getsource(function)
        assert "_built_modules(" in source, function.__name__


def test_the_builder_falls_back_to_the_test_projects_the_target_names():
    """And the builder it is, which is where the fallback lives: the whole target first, then
    each test project the target names when that leaves no module. dotnet/wpf keeps seven test
    projects in managed directories beside C++ projects the dotnet CLI cannot import, so
    building them one at a time skips what they do not reference."""
    import inspect

    source = inspect.getsource(csharp_trace._built_modules)
    assert "named_tests(repo, target)" in source
    assert source.index("test_modules(repo, target)") < source.index("named_tests(repo, target)")


# --- a report from a run that executed nothing ----------------------------------------------
#
# These two were written on 2026-11-12 and then lost, when a later edit replaced everything
# from one function to the end of this file and took them with it. Nothing failed, because a
# deleted test fails nothing. They are restored here with the signature the guard now takes,
# and the loss is worth its own note: the hazard they cover is a published false number, which
# is worse than a missing one.

def test_a_run_that_executed_nothing_leaves_no_report_behind(tmp_path):
    """Coverlet writes its report when the test session closes, whether or not a test ran, so
    a run that found no adapter leaves 0 covered out of thousands valid. Every report one
    indicator writes is summed, and that zero would contribute its denominator and nothing
    else: 4,000 of 5,000 branches read as 40 per cent."""
    stale = tmp_path / "abc-guid"
    stale.mkdir()
    (stale / "coverage.cobertura.xml").write_text(
        "<coverage branches-valid=\"5000\" branches-covered=\"0\"/>")
    dotnet_supplied.discard_reports(str(tmp_path), frozenset())
    assert list(tmp_path.rglob("coverage.cobertura.xml")) == []


def test_the_determinism_indicator_has_no_reports_to_discard():
    """It attaches no collector, so it passes None and nothing is deleted."""
    dotnet_supplied.discard_reports(None, frozenset())


def test_a_good_report_from_an_earlier_project_survives(tmp_path):
    """A solution is run project by project and a tree is instrumented module by module, so by
    the time one of them executes nothing there may be good reports from the ones that did.
    Deleting every report under the directory would turn a partial measurement into no
    measurement at all, which is a worse answer than the dilution the discard prevents."""
    good, bad = tmp_path / "first-guid", tmp_path / "second-guid"
    good.mkdir()
    (good / "coverage.cobertura.xml").write_text(
        "<coverage branches-valid=\"5000\" branches-covered=\"4000\"/>")
    before = dotnet_supplied.reports_now(str(tmp_path))
    bad.mkdir()
    (bad / "coverage.cobertura.xml").write_text(
        "<coverage branches-valid=\"5000\" branches-covered=\"0\"/>")
    dotnet_supplied.discard_reports(str(tmp_path), before)
    assert (good / "coverage.cobertura.xml").is_file()
    assert not (bad / "coverage.cobertura.xml").exists()


# --- a refusal that offers a cause it cannot know -------------------------------------------

def test_a_no_branches_refusal_offers_the_cause_only_when_it_could_be_true():
    """MahApps/MahApps.Metro passes 2,645 tests, writes reports with no branches, and already
    keeps its code under test in `src/MahApps.Metro`, a separate project its tests reference.
    Telling that reader to put the code in a separate project sends them to do what they have
    already done. A refusal that guesses wrong is worse than one that says less."""
    possible = csharp_trace._coverage_verdict((0, 0), 0, "dotnet 10", 300.0, "", None,
                                              "collector", True, "", tests_only=True)
    assert "in the test assembly" in possible["details"]
    impossible = csharp_trace._coverage_verdict((0, 0), 0, "dotnet 10", 300.0, "", None,
                                                "collector", True, "", tests_only=False)
    assert "is not inside the test assembly" in impossible["details"]
    assert "put it in a separate project" not in impossible["details"]
    assert "not in what this run read" in impossible["details"]


def test_a_target_naming_a_product_project_is_not_tests_only(tmp_path):
    (tmp_path / "Foo.Tests.csproj").write_text("<Project />")
    (tmp_path / "Foo.csproj").write_text("<Project />")
    (tmp_path / "Foo.sln").write_text(
        'Project("{X}") = "Foo.Tests", "Foo.Tests.csproj", "{A}"\n'
        'Project("{X}") = "Foo", "Foo.csproj", "{B}"\n')
    assert dotnet_layout.only_test_projects(tmp_path, "Foo.sln") is False


def test_a_target_naming_only_test_projects_is_tests_only(tmp_path):
    (tmp_path / "Foo.Tests.csproj").write_text("<Project />")
    (tmp_path / "Foo.sln").write_text(
        'Project("{X}") = "Foo.Tests", "Foo.Tests.csproj", "{A}"\n')
    assert dotnet_layout.only_test_projects(tmp_path, "Foo.sln") is True


# --- a count that names the host it belongs to ----------------------------------------------

def test_a_failing_host_is_named_when_others_passed():
    """MahApps multi-targets four frameworks, so one host failing beside three that passed is
    the likely shape of a 0 beside 2,645 passing tests, and the row has to say which one."""
    said = csharp_trace._which_failed(["net462"], 4)
    assert said == ["1 of the 4 built test hosts exited non-zero: net462"]


def test_nothing_is_attributed_when_every_host_failed():
    """"All 4 of 4" is what the count already says, and repeating it pushes the reason out of
    a tail that keeps the end."""
    assert csharp_trace._which_failed(["net462", "net8.0-windows"], 2) == []


def test_nothing_is_attributed_when_every_host_passed():
    assert csharp_trace._which_failed([], 4) == []


def test_the_framework_comes_from_the_module_s_own_output_path():
    import pathlib as _p
    module = _p.Path("/r/t/bin/Debug/net462/MahApps.Metro.Tests.dll")
    assert csharp_trace._framework_of(module) == "net462"


def test_a_target_nobody_can_read_is_its_own_answer(tmp_path):
    """None, not False. A target that could not be read is a different fact from one that
    names product projects, and returning False for it told a reader the code under test is
    not in the test assembly, which nothing had established."""
    assert dotnet_layout.only_test_projects(tmp_path, "Missing.sln") is None


# --- a multi-targeted suite's tail kept one target of four ----------------------------------

def test_every_target_a_run_reported_is_named():
    """MahApps/MahApps.Metro builds for four frameworks. net462 and net6.0 each passed 2,645
    tests and the two newer targets fail real assertions, so the run exits non-zero because
    tests failed and "0 of 1 runs passed cleanly" is honest. What a reader could not do was
    reconcile that count with the "Passed! - Failed: 0, Passed: 2645" the tail had kept."""
    output = (
        "Failed!  - Failed: 3, Passed: 2642, Skipped: 0, Total: 2645 - "
        "MahApps.Metro.Tests.dll (net9.0-windows)\n"
        "Failed!  - Failed: 2, Passed: 2643, Skipped: 0, Total: 2645 - "
        "MahApps.Metro.Tests.dll (net8.0-windows)\n"
        "Passed!  - Failed: 0, Passed: 2645, Skipped: 0, Total: 2645 - "
        "MahApps.Metro.Tests.dll (net6.0)\n"
        "Passed!  - Failed: 0, Passed: 2645, Skipped: 0, Total: 2645 - "
        "MahApps.Metro.Tests.dll (net462)\n")
    said = csharp_trace._run_summary(output)
    assert "across 4 target frameworks" in said
    for target in ("net9.0-windows failed", "net8.0-windows failed",
                   "net6.0 passed", "net462 passed"):
        assert target in said, said


def test_a_single_target_suite_says_nothing_extra():
    """Its tail already says everything there is to say, and a line repeating one framework
    would push the reason out of a tail that keeps the end."""
    output = ("Passed!  - Failed: 0, Passed: 12, Skipped: 0, Total: 12 - "
              "Foo.Tests.dll (net10.0)\n")
    assert dotnet_output._across_targets(output) == ""
    assert "across" not in csharp_trace._run_summary(output)


def test_both_artifacts_layouts_are_looked_in(tmp_path):
    """The SDK writes `artifacts/bin/<project>/<configuration>_<framework>/` or
    `artifacts/bin/<project>/<configuration>/<framework>/` depending on its version.
    App-vNext/Polly uses the first and dotnet/efcore the second, and looking for only one cost
    efcore its coverage reading while its own build log said "ef.Tests ->
    artifacts/bin/ef.Tests/Debug/net12.0/ef.Tests.dll"."""
    (tmp_path / "Foo.sln").write_text(
        'Project("{X}") = "Flat.Tests", "Flat.Tests.csproj", "{A}"\n'
        'Project("{X}") = "Deep.Tests", "Deep.Tests.csproj", "{B}"\n')
    for name in ("Flat.Tests", "Deep.Tests"):
        (tmp_path / f"{name}.csproj").write_text("<Project />")
    flat = tmp_path / "artifacts" / "bin" / "Flat.Tests" / "Debug_net8.0"
    deep = tmp_path / "artifacts" / "bin" / "Deep.Tests" / "Debug" / "net12.0"
    for folder, name in ((flat, "Flat.Tests"), (deep, "Deep.Tests")):
        folder.mkdir(parents=True)
        (folder / f"{name}.dll").write_text("")
    found = {p.name for p in dotnet_layout.test_modules(tmp_path, "Foo.sln")}
    assert found == {"Flat.Tests.dll", "Deep.Tests.dll"}, found


def test_a_count_over_some_of_a_trees_modules_says_over_how_many():
    """pardeike/Harmony multi-targets five .NET Framework versions beside five .NET ones, and
    the Framework halves abort under Mono. Counting an aborted module's exit code with the
    rest made the attempt non-zero while every test that ran had passed, which the shared
    tally reads as a build that failed and answers with no count: Harmony had 49.5 per cent
    coverage proving its suite ran and nothing at all beside it."""
    note = csharp_trace._partial_note(5, 10, "module")
    assert "over 5 of the 10 built test modules" in note
    clean = {"value": "1/1", "band": "Healthy", "details": "1 of 1 runs passed cleanly"}
    got = csharp_trace._withheld(clean, [note], "")
    assert got["value"] == "1/1"
    assert got["band"] == "n/a"
    assert "5 of the 10 built test modules" in got["details"]
