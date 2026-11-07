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

from l1_analyzer import csharp_trace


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
    r = csharp_trace._coverage_verdict((38, 40), 0, "dotnet 8.0.401", 300.0)
    assert r["value"] == 95.0 and r["band"] == "Healthy"
    assert "38/40 decision branches" in r["details"]
    assert "suite passed" in r["details"] and "dotnet 8.0.401" in r["details"]


def test_a_failing_but_valid_run_is_still_measured():
    r = csharp_trace._coverage_verdict((7, 10), 1, "dotnet 8", 300.0)
    assert r["value"] == 70.0 and r["band"] == "Not Healthy"
    assert "suite exit 1" in r["details"]


def test_the_coverage_band_boundaries_follow_the_spec():
    def band(covered, valid):
        return csharp_trace._coverage_verdict((covered, valid), 0, "d", 300.0)["band"]
    assert band(95, 100) == "Healthy"        # above 90
    assert band(90, 100) == "Not Healthy"    # 90 exactly is not above 90
    assert band(60, 100) == "Not Healthy"    # 60 exactly is the floor
    assert band(59, 100) == "Slop"           # just under the floor


def test_a_timed_out_run_is_named_rather_than_scored():
    r = csharp_trace._coverage_verdict((38, 40), 124, "d", 300.0)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "timed out" in r["details"]


def test_a_run_that_wrote_no_cobertura_report_blames_the_suite_not_the_collector():
    # No report means the suite did not build or ran no tests, NOT that coverage is 0, and no
    # longer that the collector is unreferenced: this harness supplies the collector itself,
    # so a reader told to reference coverlet.collector would configure something that was
    # never missing.
    r = csharp_trace._coverage_verdict(None, 0, "d", 300.0)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "did not build or ran no tests" in r["details"]
    assert "needs coverlet.collector in the test project" not in r["details"]


def test_branches_valid_of_zero_is_absent_not_zero_percent_and_carries_its_remedy():
    # Nothing had a branch to cover, usually because the code under test sits in the test
    # assembly. 0.0 here would band Slop and read as measured-and-terrible.
    r = csharp_trace._coverage_verdict((0, 0), 0, "d", 300.0)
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
    assert csharp_trace._COVERLET_VERSION in csharp_trace._COVERLET_URL
    assert csharp_trace._COVERLET_SHA512.endswith("==")
    assert len(csharp_trace._COVERLET_SHA512) == 88, "a base64 sha512 is 88 characters"


def test_the_adapter_folder_is_the_one_every_host_can_load():
    # The package ships four framework folders. netstandard2.0 is chosen because the test
    # platform loads an adapter built for it under any host, so nothing has to guess which
    # framework the project targets. Verified against a net10.0 host on 2026-11-07: the
    # netstandard2.0 collector produced the same 2-of-4 report as the net10.0 one.
    assert csharp_trace._COVERLET_ADAPTER == "build/netstandard2.0"


def test_a_report_that_was_never_written_blames_the_suite_not_a_missing_package():
    # The reason had to change with the mechanism. "needs coverlet.collector in the test
    # project" would send a reader to add a package reference that was never the problem,
    # because this harness supplies the collector itself.
    r = csharp_trace._coverage_verdict(None, 0, "dotnet 9", 300.0)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "coverlet" in r["details"] and "supplied" in r["details"]
    assert "needs coverlet.collector" not in r["details"]


def test_the_measured_detail_names_the_coverlet_version_that_produced_it():
    # A number from one version of an instrument is not comparable with a number from
    # another, so the version travels with the number.
    r = csharp_trace._coverage_verdict((2, 4), 0, "dotnet 9", 300.0)
    assert r["value"] == 50.0
    assert csharp_trace._COVERLET_VERSION in r["details"]
