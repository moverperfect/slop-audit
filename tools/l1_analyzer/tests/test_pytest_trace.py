"""The Python runtime harness (L1.19 decision-space coverage, L1.20 seed determinism),
tested at the points where it is a pure function of its input or a real function of the real
filesystem.

What this file used to contain, and why it does not: six tests that replaced `_run_untrusted`
with `lambda *a, **k: CompletedProcess([], rc, stdout, "")` and asserted the band that came
back. Because the fake ignored its arguments, the harness could have invoked pytest with the
wrong flags, against the wrong interpreter, in the wrong directory, and every one of them
would still have passed. A seventh replaced `subprocess.run` outright to assert which
executable was passed, which checks the call rather than the result, and restated a fact
`test_interpreter_selects_the_named_python_over_the_default` already proves without a fake.

The claim those tests were written to defend is real and important: exit codes 2, 3, 4, 5 and
124 must produce n/a with a reason, never a 0.0 that reads as measured-and-terrible coverage.
The claim is now proved by nothing. The reason is module shape: `decision_space_coverage`
runs the suite, opens a temp directory, shells out a second time for `coverage json`, reads
the report and decides the band inside one function, so the exit-code table can only be
reached through a fake. Extracting
`_coverage_verdict(returncode: int, totals: dict, provenance: str, 300.0) -> L1Result` turns all six
into `assert f(input) == expected`. That extraction is filed as separate work.
"""

import sys

from l1_analyzer import harness, incomplete, pytest_collection, pytest_trace

# --- the refusals that need no fake -------------------------------------------

def test_l19_is_na_without_a_python_target(tmp_path):
    result = pytest_trace.decision_space_coverage(tmp_path, "rust", 5, python_executable=None)
    assert result["band"] == "n/a"


# --- pure parsing -------------------------------------------------------------

def test_pytest_summary_reads_the_last_counts_line():
    out = "collected 1222 items\n....\n3 failed, 1219 passed in 10.0s\n"
    assert pytest_trace._pytest_summary(out) == "3 failed, 1219 passed in 10.0s"
    assert pytest_trace._pytest_summary("no counts here") == "no summary line"


def test_interpreter_selects_the_named_python_over_the_default():
    # None (the named Nothing) resolves to the analyzer's own interpreter; a path is used verbatim.
    assert harness._interpreter(None) == sys.executable
    assert harness._interpreter("/opt/persistum/.venv/bin/python") == "/opt/persistum/.venv/bin/python"


# --- directory-insensitive interpreter detection, against a real filesystem ----

def test_detect_target_interpreter_finds_a_repo_venv(tmp_path):
    assert harness.detect_target_interpreter(tmp_path) is None
    venv = tmp_path / ".venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "python").write_text("")   # existence is all detection needs
    assert harness.detect_target_interpreter(tmp_path) == str(venv / "python")


def test_resolve_interpreter_precedence(tmp_path):
    # 1. an explicit override wins over everything.
    exe, prov = pytest_trace.resolve_interpreter(tmp_path, "/x/py")
    assert exe == "/x/py" and "--python" in prov
    # 2. else the target repo's own venv (this is what makes the audit dir-insensitive).
    venv = tmp_path / ".venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "python").write_text("")
    exe, prov = pytest_trace.resolve_interpreter(tmp_path, None)
    assert exe == str(venv / "python") and "target venv" in prov
    # 3. else the analyzer's own interpreter (a repo with no venv).
    exe, prov = pytest_trace.resolve_interpreter(tmp_path / "no-venv-here", None)
    assert exe == sys.executable and "analyzer" in prov


# --- explicit shim resolution -------------------------------------------------

def test_resolve_via_shim_none_when_no_manager(monkeypatch, tmp_path):
    # An empty PATH is a real machine state, not a fake: shutil.which genuinely finds no
    # version manager, so every shim is genuinely skipped and the ambient fallback is the
    # real answer. The previous version of this test replaced shutil.which itself, which
    # proved only that the module calls the function the test had just written.
    monkeypatch.setenv("PATH", "")
    assert harness.resolve_via_shim(tmp_path, "ruby", 5) == (None, "")


# --- the L1.19 verdict, extracted so it can be asserted without faking a run ----
#
# Written before `_coverage_verdict` exists. The six tests deleted in the fixture sweep
# proved this table only through a replaced `_run_untrusted`, which meant the harness could
# have invoked pytest with the wrong flags against the wrong interpreter and every one would
# still have passed. The claim they defended is real and is restated here as a value.

def test_a_completed_run_yields_the_covered_share_and_its_band():
    totals = {"num_branches": 40, "covered_branches": 38}
    r = pytest_trace._coverage_verdict(0, totals, "the analyzer's own interpreter", 300.0, "", None, 0)
    assert r["value"] == 95.0 and r["band"] == "Healthy"
    assert "38/40 decision branches" in r["details"]


def test_a_failing_but_valid_run_is_still_measured():
    # exit 1 means tests ran and some failed, which is a real coverage reading.
    r = pytest_trace._coverage_verdict(1, {"num_branches": 10, "covered_branches": 7}, "p", 300.0, "", None, 0)
    assert r["value"] == 70.0 and r["band"] == "Not Healthy"
    assert "suite exit 1" in r["details"]


def test_the_band_boundaries_follow_the_spec():
    def band(c, n):
        return pytest_trace._coverage_verdict(0, {"num_branches": n, "covered_branches": c}, "p", 300.0, "", None, 0)["band"]
    assert band(95, 100) == "Healthy"        # above 90
    assert band(90, 100) == "Not Healthy"    # 90 exactly is not above 90
    assert band(60, 100) == "Not Healthy"    # 60 exactly is the floor
    assert band(59, 100) == "Slop"


def test_a_timeout_is_named_rather_than_scored():
    r = pytest_trace._coverage_verdict(124, {}, "p", 300.0, "", None, 0)
    assert r["band"] == "n/a" and "timed out" in r["details"]


def test_each_invalid_exit_code_names_its_own_reason():
    reasons = {2: "interrupted", 3: "internal error", 4: "usage or collection error",
               5: "collected no tests"}
    for code, phrase in reasons.items():
        r = pytest_trace._coverage_verdict(code, {"num_branches": 9, "covered_branches": 9}, "p", 300.0, "", None, 0)
        assert r["band"] == "n/a", f"exit {code} must not be scored"
        assert phrase in r["details"], f"exit {code} must say {phrase!r}"


def test_an_unrecognised_exit_code_reports_the_code_rather_than_another_rows_reason():
    # The miss is a named case: it prints the actual code. It must not borrow the wording of
    # a code somebody did write a row for.
    #
    # 99 RATHER THAN 137, since 2026-11-13. This case used 137 as its example of a code
    # nobody had written a row for, and 137 is SIGKILL reported through a shell, which is now
    # named as this machine stopping the run. An example that stops being an example is how a
    # test comes to pass for a reason it was not written for.
    r = pytest_trace._coverage_verdict(99, {"num_branches": 9, "covered_branches": 9}, "p", 300.0, "", None, 0)
    assert r["band"] == "n/a" and "99" in r["details"]
    assert "collected no tests" not in r["details"]


def test_a_run_this_machine_killed_is_named_as_ours_in_every_form():
    """A suite the host killed is owed a real measurement, and a reader told only that it
    failed will file it against the project. SIGKILL arrives as -9 when Python ran the
    process and as 137 when a shell reported it; SIGTERM is -15 or 143. All four are the
    same fact and none of them is pytest's code.

    The JVM lane found what the absence costs. A 9.5 GB test JVM was killed by the kernel's
    OOM killer at 07:37 on a 92 GB machine four lanes were sharing, after 112 minutes, and
    Bazel prints FAILED for a killed target exactly as for one whose assertions failed. That
    driver first scored it 0 of 1 clean runs, which is our contention recorded as
    JetBrains/intellij-community's flakiness.
    """
    for code in (-9, 137, -15, 143):
        said = pytest_trace.killed_by_this_host(code)
        assert said is not None, code
        assert "our limit and not this project's answer" in said
        r = pytest_trace._coverage_verdict(
            code, {"num_branches": 9, "covered_branches": 9}, "p", 300.0, "", None, 0)
        assert r["band"] == "n/a"
        assert "this machine stopped the run" in r["details"], (code, r["details"])


def test_an_ordinary_failure_is_not_called_a_kill():
    for code in (0, 1, 2, 3, 4, 5, 99):
        assert pytest_trace.killed_by_this_host(code) is None, code


def test_zero_enumerable_branches_is_absent_not_zero_percent():
    # It refuses rather than returning n/a. Both reach the reader as n/a, because
    # `indicators._measure` turns the refusal into one; the difference is that the absence
    # cannot be handed on as a value by a caller who forgets to look at the band.
    import pytest as _pytest
    from l1_analyzer.incomplete import IncompleteCode
    with _pytest.raises(IncompleteCode, match="no enumerable decision branches"):
        pytest_trace._coverage_verdict(0, {"num_branches": 0, "covered_branches": 0}, "p", 300.0, "", None, 0)


# --------------------------------------------------------------------------------------
# pytest abandons the whole session over one unimportable module, so a project with 200
# working test modules and 2 broken ones produced no coverage at all. Twelve Python rows of
# the Paper A panel refused that way. The run continues now, and the row has to say how much
# of the suite never loaded, because a share over the modules that imported is not a share
# over the suite.
# --------------------------------------------------------------------------------------

def test_the_count_of_modules_that_did_not_import_is_read_from_pytest():
    assert pytest_trace.collection_losses(
        "!!!!!!! Interrupted: 8 errors during collection !!!!!!!") == 8
    assert pytest_trace.collection_losses("36 warnings, 8 errors in 49.58s") == 8
    assert pytest_trace.collection_losses("264 errors in 252.68s") == 264


def test_a_module_that_would_not_import_is_counted_and_a_failed_fixture_is_not():
    """khoj-ai/khoj needs a database this machine has not got. Every module imported, 176
    tests errored in their fixtures, and the row said 176 modules did not import."""
    said = ("ERROR tests/test_a.py - ModuleNotFoundError: No module named 'msgspec'\n"
            "ERROR tests/test_b.py\n"
            "ERROR tests/test_c.py::Case::test_one - fixture 'db' not found\n"
            "ERROR tests/test_c.py::Case::test_two - fixture 'db' not found\n"
            "2 failed, 176 errors in 12.00s\n")
    assert pytest_trace.collection_losses(said) == 2


def test_one_module_named_twice_is_one_module():
    said = ("ERROR tests/test_a.py - ImportError\n"
            "ERROR tests/test_a.py - ImportError\n")
    assert pytest_trace.collection_losses(said) == 1


def test_a_clean_collection_loses_nothing():
    assert pytest_trace.collection_losses("120 passed in 3.2s") == 0
    assert pytest_trace.collection_losses("") == 0


def test_a_share_over_part_of_a_suite_says_so():
    got = pytest_trace._coverage_verdict(
        0, {"num_branches": 100, "covered_branches": 40}, "cpython 3.13", 300.0, "",
        (900, 1500), 8)
    assert got["value"] == 40.0
    assert "8 test module(s) did not import" in got["details"]
    assert "over the modules that did" in got["details"]


def test_a_share_over_the_whole_suite_stays_silent_about_it():
    got = pytest_trace._coverage_verdict(
        0, {"num_branches": 100, "covered_branches": 40}, "cpython 3.13", 300.0, "",
        (900, 1500), 0)
    assert "did not import" not in got["details"]


def test_the_never_ran_refusal_proves_the_wall_even_when_the_reader_ignores_it():
    """`why_it_did_not_run` names the wall and the tally proves it. Go and JavaScript pass
    readers that discard the output, and C# did until 2026-11-11, so eleven of its 22 rows
    said only "no test project built or executed" against five unrelated walls."""
    words = {"unit": "run", "timed_out": "a run timed out", "no_runs": "no runs were made",
             "describe": "runs passed cleanly", "build_failed": "the build did not"}
    got = harness.determinism_tally(
        iter([(1, "Determining projects to restore...\nerror NETSDK1100: no runtime")]),
        words,
        lambda _out: False,
        lambda out: out.splitlines()[0],
        lambda _returncode, _output: "no test project built or executed",
        lambda _out: False, timeout_seconds=300.0)
    assert "no test project built or executed" in got["details"]
    assert "NETSDK1100" in got["details"], got["details"]


def test_a_tool_that_printed_nothing_adds_no_empty_proof():
    """A refusal reading "...: " is worse than the refusal alone."""
    words = {"unit": "run", "timed_out": "a run timed out", "no_runs": "no runs were made",
             "describe": "runs passed cleanly", "build_failed": "the build did not"}
    got = harness.determinism_tally(
        iter([(1, "")]), words, lambda _out: False, lambda out: out,
        lambda _returncode, _output: "nothing ran", lambda _out: False,
        timeout_seconds=300.0)
    assert got["details"].endswith("determinism not measured")


# --------------------------------------------------------------------------------------
# One suite, invoked one way. L1.19 learned --continue-on-collection-errors,
# --import-mode=importlib and --no-cov; L1.20 was given none of them, because the flags were
# written out in two places. mingrammer/diagrams read 84.3 per cent coverage and refused
# determinism at seed 2 with "Interrupted: 1 error during collection" on 2026-11-11.
#
# Proved by running a real repository, not by reading the argument list. A fixture with one
# unimportable module is the exact shape that separated the two: pytest abandons the session
# over it unless told not to, and a harness that forgot the flag cannot reach a verdict here
# at all.
# --------------------------------------------------------------------------------------

def _repo_with_one_unimportable_module(root):
    (root / "m.py").write_text(
        "def classify(x):\n    if x < 0:\n        return 'n'\n    return 'p'\n")
    (root / "test_m.py").write_text(
        "from m import classify\n"
        "def test_neg():\n    assert classify(-1) == 'n'\n"
        "def test_pos():\n    assert classify(1) == 'p'\n")
    (root / "test_broken.py").write_text("import a_module_nobody_installed\n")
    return root


def test_l19_measures_the_modules_that_imported_and_says_how_many_did_not(tmp_path):
    got = pytest_trace.decision_space_coverage(
        _repo_with_one_unimportable_module(tmp_path), "python", 120.0, python_executable=None)
    assert got["band"] != "n/a", got["details"]
    assert "1 test module(s) did not import" in got["details"]


def test_l20_counts_the_runs_it_made_over_the_modules_that_imported(tmp_path):
    """Without the shared flags this returns "the run was interrupted" and no number. With them
    the suite runs, every test passes, and pytest still exits 1 over the module it could not
    import. The exit code is our own flag speaking, so the runs count and the sentence says how
    much of the suite they covered."""
    got = pytest_trace.test_determinism(
        _repo_with_one_unimportable_module(tmp_path), "python", 2, 120.0,
        python_executable=None)
    assert got["value"] == "2/2", got["details"]
    assert "1 test module(s) did not import" in got["details"]
    # Said once. The band sentence gives the reason and `uncollected_note` gives the count, and
    # both used to give the count.
    assert got["details"].count("test module(s) did not import") == 1, got["details"]
    assert got["band"] == "n/a"
    assert "cannot run as published" not in got["details"]
    assert "the run was interrupted" not in got["details"]


def test_l20_still_refuses_a_run_that_fails_with_nothing_failing_and_nothing_uncollected(
        tmp_path):
    """The other half of exit 1. Every test passed, pytest named no module it could not import,
    and the run still failed, which is a suite that cannot be run as published."""
    (tmp_path / "test_m.py").write_text("def test_ok():\n    assert True\n")
    (tmp_path / "conftest.py").write_text(
        "def pytest_sessionfinish(session, exitstatus):\n    session.exitstatus = 1\n")
    got = pytest_trace.test_determinism(tmp_path, "python", 2, 120.0, python_executable=None)
    assert got["band"] == "n/a"
    assert "cannot run as published" in got["details"], got["details"]


def test_the_shared_arguments_carry_no_cov_only_where_the_plugin_is_installed():
    assert "--no-cov" in pytest_trace.pytest_arguments(True)
    assert "--no-cov" not in pytest_trace.pytest_arguments(False)
    for flag in ("-q", "-p", "no:cacheprovider", "--continue-on-collection-errors"):
        assert flag in pytest_trace.pytest_arguments(False)
    # `--import-mode` is deliberately absent, and this line is the guard on that. It was
    # fixed at importlib here, which cost shareAI-lab/learn-claude-code six tests and
    # manufactured the one collection error its row reported as the project's. The mode is
    # chosen from the run's own evidence now; see
    # tests/test_the_import_mode_is_chosen_by_the_run.py.
    assert not any(flag.startswith("--import-mode")
                   for flag in pytest_trace.pytest_arguments(False))


def test_a_failing_test_is_counted_and_a_non_zero_exit_with_none_is_not():
    assert pytest_trace.tests_failed("3 failed, 1219 passed in 10.0s") == 3
    assert pytest_trace.tests_failed("40 passed, 1 error in 8.14s") == 0
    assert pytest_trace.tests_failed("") == 0


# --------------------------------------------------------------------------------------
# One vanished file used to cost the whole coverage report. coverage.py stops on the first
# source it cannot re-read and writes nothing, so a suite that creates a module and deletes
# it again reported "coverage produced no data" - and the row quoted a line of pytest
# progress dots, because the reporting step's own explanation was captured and dropped.
# --------------------------------------------------------------------------------------

def test_a_suite_that_deletes_a_module_it_imported_is_still_measured(tmp_path):
    (tmp_path / "m.py").write_text(
        "def classify(x):\n    if x < 0:\n        return 'n'\n    return 'p'\n")
    (tmp_path / "test_m.py").write_text(
        "import importlib\nimport pathlib\nimport sys\n"
        "from m import classify\n"
        "def test_a_generated_module_runs_and_is_then_removed():\n"
        "    here = pathlib.Path(__file__).parent\n"
        "    made = here / 'generated_module.py'\n"
        "    made.write_text('def answer():\\n    return 1\\n')\n"
        "    sys.path.insert(0, str(here))\n"
        "    assert importlib.import_module('generated_module').answer() == 1\n"
        "    made.unlink()\n"
        "def test_neg():\n    assert classify(-1) == 'n'\n"
        "def test_pos():\n    assert classify(1) == 'p'\n")
    got = pytest_trace.decision_space_coverage(tmp_path, "python", 120.0, python_executable=None)
    assert got["band"] != "n/a", got["details"]
    assert "decision branches exercised by tests" in got["details"]


# --------------------------------------------------------------------------------------
# A count without a cause. "78 test module(s) did not import" separates none of the two
# things a reader has to tell apart: a suite that needs a GPU this machine has not got, and
# a suite whose dependencies we failed to install. coqui-ai/TTS said "No module named
# 'torch'" 23 times on 2026-11-11 and its row read 0.0 per cent and said nothing about it.
# --------------------------------------------------------------------------------------

def test_the_packages_pytest_could_not_find_are_named_most_mentioned_first():
    output = ("E   ModuleNotFoundError: No module named 'torch'\n" * 3
              + "E   ModuleNotFoundError: No module named 'anyascii'\n")
    assert pytest_collection.missing_imports(output) == ["torch (3)", "anyascii (1)"]


def test_a_dotted_module_is_named_by_its_package():
    """google.genai and google.auth are one `pip install`, not two unrelated gaps."""
    output = ("No module named 'google.genai'\nNo module named 'google.auth'\n")
    assert pytest_collection.missing_imports(output) == ["google (2)"]


def test_an_import_that_failed_for_another_reason_names_no_package():
    assert pytest_collection.missing_imports(
        "E   AssertionError: CUDA_HOME is not set") == []


def test_a_whole_suite_that_loaded_gets_no_note():
    assert pytest_trace.uncollected_note(0, "anything", "so this share is partial") == ""


def test_a_partial_suite_names_the_count_the_consequence_and_the_packages():
    got = pytest_trace.uncollected_note(
        8, "No module named 'msgspec'\n" * 8, "so this share is partial")
    assert "8 test module(s) did not import" in got
    assert "so this share is partial" in got
    assert "msgspec (8)" in got


def test_a_partial_suite_whose_reason_is_not_a_missing_package_says_only_the_count():
    got = pytest_trace.uncollected_note(2, "RuntimeError: no CUDA device", "so it is partial")
    assert got == "; 2 test module(s) did not import, so it is partial"


# --------------------------------------------------------------------------------------
# A project is allowed to read the command line itself, and one in the panel does. 3b1b/manim
# hands sys.argv to its own argparse in conftest, so pytest's flags came back as
# "__main__.py: error: unrecognized arguments: --continue-on-collection-errors
# --import-mode=importlib", argparse raised SystemExit and pytest reported an internal error.
# The suite was fine. The invocation was ours.
# --------------------------------------------------------------------------------------

def test_the_flags_a_project_refused_are_read_back_from_its_own_message():
    said = ("__main__.py: error: unrecognized arguments: "
            "--continue-on-collection-errors --import-mode=importlib --randomly-seed=1")
    arguments = ["-q", "-p", "no:cacheprovider", "--continue-on-collection-errors",
                 "--import-mode=importlib", "--randomly-seed=1"]
    assert pytest_trace.refused_arguments(said, arguments) == [
        "--continue-on-collection-errors", "--import-mode=importlib", "--randomly-seed=1"]


def test_an_old_pytest_refusing_one_option_names_only_that_one():
    said = "pytest: error: no such option: --import-mode"
    assert pytest_trace.refused_arguments(
        said, ["-q", "--import-mode=importlib"]) == []
    assert pytest_trace.refused_arguments(
        said, ["-q", "--import-mode"]) == ["--import-mode"]


def test_an_ordinary_failure_refuses_nothing_so_nothing_is_retried():
    assert pytest_trace.refused_arguments(
        "3 failed, 1219 passed in 10.0s", ["-q", "--import-mode=importlib"]) == []
    assert pytest_trace.refused_arguments("", ["-q"]) == []


def test_a_flag_the_project_added_itself_is_not_ours_to_drop():
    said = "error: unrecognized arguments: --their-own-flag"
    assert pytest_trace.refused_arguments(said, ["-q", "--import-mode=importlib"]) == []


def test_the_provenance_says_which_flags_were_dropped_and_stays_silent_otherwise():
    assert pytest_trace.ran_without([]) == ""
    assert "--import-mode=importlib" in pytest_trace.ran_without(["--import-mode=importlib"])
    assert "refused" in pytest_trace.ran_without(["--import-mode=importlib"])


def test_a_suite_that_reads_stdin_while_importing_is_run_again_with_capture_off():
    said = ("ERROR tests/test_agent.py - io.UnsupportedOperation: redirected stdin is "
            "pseudofile, has no fileno()")
    added, provenance = pytest_trace.repaired_arguments(
        said, ["-q", "--import-mode=importlib"], [])
    assert added == ["-s"]
    assert "-s" in provenance
    assert "stdin" in provenance


def test_an_argument_already_in_the_command_line_is_not_added_twice():
    said = "io.UnsupportedOperation: redirected stdin is pseudofile, has no fileno()"
    assert pytest_trace.repaired_arguments(said, ["-q", "-s"], []) == ([], "")


def test_an_ordinary_run_needs_no_argument_added_so_nothing_is_rerun():
    assert pytest_trace.repaired_arguments(
        "3 failed, 1219 passed in 10.0s", ["-q"], []) == ([], "")
    assert pytest_trace.repaired_arguments("", ["-q"], []) == ([], "")


def test_dropping_leaves_every_other_argument_in_place():
    assert pytest_trace.without(["-q", "-p", "no:cacheprovider", "--import-mode=importlib"],
                                ["--import-mode=importlib"]) == ["-q", "-p", "no:cacheprovider"]


def test_a_conftest_that_parses_argv_is_measured_on_the_second_attempt(tmp_path):
    """The real shape, run for real: a conftest that rejects any argument it does not know.
    Without the retry this is pytest exit 3 and no number at all."""
    (tmp_path / "m.py").write_text(
        "def classify(x):\n    if x < 0:\n        return 'n'\n    return 'p'\n")
    (tmp_path / "conftest.py").write_text(
        "import argparse\nimport sys\n"
        "_known = {'-q', '-p', 'no:cacheprovider', '--no-cov'}\n"
        "_parser = argparse.ArgumentParser()\n"
        "_parser.add_argument('-q', action='store_true')\n"
        "_parser.add_argument('-p', action='append', default=[])\n"
        "_parser.parse_args([a for a in sys.argv[1:] if a in _known])\n"
        "_unknown = [a for a in sys.argv[1:] if a not in _known]\n"
        "if _unknown:\n"
        "    sys.stderr.write('__main__.py: error: unrecognized arguments: '\n"
        "                     + ' '.join(_unknown) + '\\n')\n"
        "    raise SystemExit(4)\n")
    (tmp_path / "test_m.py").write_text(
        "from m import classify\n"
        "def test_neg():\n    assert classify(-1) == 'n'\n"
        "def test_pos():\n    assert classify(1) == 'p'\n")
    got = pytest_trace.decision_space_coverage(tmp_path, "python", 120.0, python_executable=None)
    assert got["band"] != "n/a", got["details"]
    assert "run again without" in got["details"], got["details"]
    # The flag this conftest refuses is one we actually pass. It read
    # `--import-mode=importlib` until 2026-11-13, when that flag left the fixed list, and the
    # refusal a project makes can only name an argument the project was given.
    assert "--continue-on-collection-errors" in got["details"]


def test_a_run_killed_from_outside_is_not_read_as_the_project_s_fault():
    """The research host runs several measurements at once and reached a load average of 247
    on 2026-11-11. A killed run returns a negative code and says nothing about the suite."""
    got = pytest_trace._coverage_verdict(-15, {}, "p", 300.0, "", None, 0)
    assert got["band"] == "n/a"
    # The signal's NAME now, and a sentence saying the cause is ours. This asserted
    # "killed by signal 15", which is true and says nothing about who killed it, and the same
    # kill reported through a shell as 143 fell through to "pytest exit 143". See
    # `killed_by_this_host`: one sentence for all four spellings.
    assert "SIGTERM" in got["details"]
    assert "our limit and not this project's answer" in got["details"]
    assert "pytest exit" not in got["details"]


def test_errors_that_are_all_failed_fixtures_count_no_modules_at_all():
    """khoj-ai/khoj, measured twice on 2026-11-11. Every module imported, 176 tests wanted a
    database, and the counts line said 176. Reading "no modules listed" as "nothing listed"
    fell back to that line and printed the same wrong number."""
    said = ("ERROR tests/test_a.py::Case::test_one - fixture 'db' not found\n"
            "ERROR tests/test_a.py::Case::test_two - fixture 'db' not found\n"
            "176 errors in 12.00s\n")
    assert pytest_trace.collection_losses(said) == 0
    assert pytest_trace.uncollected_note(
        pytest_trace.collection_losses(said), said, "so it is partial") == ""


def test_dropping_an_option_drops_the_value_it_carries():
    """`-p` and `no:cacheprovider` are one argument in two words. Leaving the second behind
    hands pytest a test path that does not exist, so the repair causes the next failure."""
    assert pytest_trace.without(
        ["-q", "-p", "no:cacheprovider", "--import-mode=importlib"], ["-p"]) == [
            "-q", "--import-mode=importlib"]


def test_dropping_a_flag_that_carries_nothing_keeps_what_follows_it():
    assert pytest_trace.without(
        ["-q", "-p", "no:cacheprovider"], ["-q"]) == ["-p", "no:cacheprovider"]


def test_a_script_named_like_a_test_sends_the_retry_to_the_projects_own_suite(tmp_path):
    """OpenBMB/VoxCPM ships scripts/test_pick_runtime_dtype.py, which calls sys.exit while
    pytest imports it, and seven real test modules in tests/. Both of its rows said only
    "pytest hit an internal error"."""
    said = "INTERNALERROR>     sys.exit(0 if passed == total else 1)\nSystemExit: 0"
    assert pytest_trace.repaired_arguments(said, ["-q"], []) == ([], "")
    added, provenance = pytest_trace.repaired_arguments(said, ["-q"], ["tests"])
    assert added == ["tests"]
    assert "tests/ alone" in provenance
    # The folder list is read off the tree by `collectable_folders`, which is the half this
    # test used to prove by making the directory. It is proved there now.
    (tmp_path / "tests").mkdir()
    assert pytest_trace.collectable_folders(tmp_path) == ["tests"]


def test_the_tests_that_never_started_are_counted_apart_from_the_modules(tmp_path):
    """khoj-ai/khoj: 176 tests wanted a database this host has not got, every module imported,
    and the row read 0.5 per cent with nothing beside it to say so."""
    said = ("ERROR tests/test_a.py::Case::test_b\n"
            "ERROR tests/test_a.py::Case::test_c\n"
            "ERROR tests/test_b.py\n")
    assert pytest_trace.setup_losses(said) == 2
    assert pytest_trace.collection_losses(said) == 1
    assert "2 test(s) errored before running" in pytest_trace.errored_note(2)
    assert pytest_trace.errored_note(0) == ""


def test_the_registered_runs_stand_unless_a_repair_pass_asks_for_fewer(monkeypatch):
    """The panel of record leaves PANEL_SEEDS unset and makes the registered five. A repair pass
    sets it to one, because there the question is only whether the suite executes."""
    monkeypatch.delenv("PANEL_SEEDS", raising=False)
    assert min(5, pytest_trace.panel_seeds()) == 5
    monkeypatch.setenv("PANEL_SEEDS", "1")
    assert min(5, pytest_trace.panel_seeds()) == 1


def test_a_repair_pass_cannot_ask_for_more_runs_than_the_registration(monkeypatch):
    monkeypatch.setenv("PANEL_SEEDS", "9")
    assert min(5, pytest_trace.panel_seeds()) == 5


def test_a_seed_count_that_is_not_a_count_is_refused(monkeypatch):
    monkeypatch.setenv("PANEL_SEEDS", "some")
    try:
        min(5, pytest_trace.panel_seeds())
    except incomplete.IncompleteCode as refusal:
        assert "PANEL_SEEDS" in str(refusal)
    else:
        raise AssertionError("a value that is not a count was accepted")


def test_a_run_shorter_than_the_registration_gets_no_band():
    """One clean run out of one satisfies "every run passed" and would band Healthy off a fifth
    of the evidence."""
    assert pytest_trace.determinism_band(1, 1) == "n/a"
    assert pytest_trace.determinism_band(5, 5) == "Healthy"


def test_a_project_that_refuses_a_whole_tree_run_is_collected_one_folder_at_a_time(tmp_path):
    """K-Dense-AI/scientific-agent-skills refuses in its own conftest and names the invocation
    it wants. The trigger is what the run did, not which repository it was."""
    (tmp_path / "tests").mkdir()
    for name in ("alpha", "beta"):
        (tmp_path / "tests" / name).mkdir()
    refused = "ERROR: cannot collect 155 skills in one process"
    assert pytest_trace.collection_targets(tmp_path, refused) == ["tests/alpha", "tests/beta"]
    # A run that executed tests is collected as a whole, which is every ordinary repository.
    assert pytest_trace.collection_targets(tmp_path, "2 failed, 2719 passed in 209s") == []


def test_one_folder_is_still_a_folder(tmp_path):
    """A floor of two was a bound of ours. The rule is whether the project keeps its tests in
    folders, not whether it keeps them in more than one, or a project that refuses a whole-tree
    collection and has one folder is left carrying our number as its own refusal."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "only").mkdir()
    assert pytest_trace.collection_targets(tmp_path, "boom") == ["tests/only"]


def test_a_test_directory_with_no_folders_in_it_is_not_split(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("def test_a():\n    assert True\n")
    assert pytest_trace.collection_targets(tmp_path, "boom") == []


def test_a_run_made_of_many_takes_the_worst_code_that_means_no_run():
    assert pytest_trace.worst([0, 0, 0]) == 0
    assert pytest_trace.worst([0, 1, 0]) == 1
    # 1 RATHER THAN 3, since 2026-11-13. A part that could not run on its own terms is set
    # aside and disclosed, the way a module that does not import already is, so long as some
    # part ran: one folder of K-Dense-AI/scientific-agent-skills' 157 exits 3, and it was
    # discarding the coverage of the 74 that held tests and ran. A failing test is a
    # measurement and outranks it. See
    # test_one_crashing_part_does_not_discard_the_parts_that_ran.py.
    assert pytest_trace.worst([0, 1, 3]) == 1
    assert pytest_trace.worst([3, 3]) == 3
    assert pytest_trace.worst([]) == 4


def test_the_provenance_says_how_many_folders_and_which_failed():
    # `a_workspace` is stated rather than defaulted, and the signature carries no default,
    # so a caller that forgot it would have silently published the conftest sentence over a
    # uv workspace. See test_a_workspace_is_measured_in_its_members.py.
    said = pytest_trace.over_folders(["tests/a", "tests/b"], ["tests/b"], a_workspace=False,
                                     empty=0, crashed=[])
    assert "2 of them" in said
    assert "tests/b" in said
    assert "conftest" in said


def test_a_refused_flag_is_dropped_before_the_suite_is_split_into_folders(tmp_path):
    """Order matters between the two repairs. A project that refuses one of our flags must be
    run again without it; splitting its suite into folders first would pay for one refusal per
    folder and never reach the retry. 3b1b/manim refuses our flags and has folders under
    tests/, so it is both shapes at once."""
    (tmp_path / "m.py").write_text(
        "def classify(x):\n    if x < 0:\n        return 'n'\n    return 'p'\n")
    (tmp_path / "conftest.py").write_text(
        "import sys\n"
        "_known = {'-q', '-p', 'no:cacheprovider', '--no-cov'}\n"
        "_unknown = [a for a in sys.argv[1:] if a not in _known]\n"
        "if _unknown:\n"
        "    sys.stderr.write('__main__.py: error: unrecognized arguments: '\n"
        "                     + ' '.join(_unknown) + '\\n')\n"
        "    raise SystemExit(4)\n")
    tests = tmp_path / "tests"
    tests.mkdir()
    for name in ("alpha", "beta"):
        (tests / name).mkdir()
        (tests / name / f"test_{name}.py").write_text(
            "import sys\nsys.path.insert(0, '.')\n"
            "from m import classify\n"
            f"def test_{name}():\n    assert classify(1) == 'p'\n")
    got = pytest_trace.decision_space_coverage(tmp_path, "python", 180.0, python_executable=None)
    assert got["band"] != "n/a", got["details"]
    assert "run again without" in got["details"], got["details"]
    assert "one folder at a time" not in got["details"], got["details"]


def test_the_repair_bound_is_stated_when_it_is_reached(tmp_path):
    """One repair was the old bound and a project can need two. The real shape, run for real: a
    conftest that refuses a different one of our flags on each run, so the harness repairs its
    own invocation until it reaches the bound it set, and the row then says the bound was ours
    rather than carrying the project's refusal as an answer."""
    (tmp_path / "m.py").write_text(
        "def classify(x):\n    if x < 0:\n        return 'n'\n    return 'p'\n")
    # BOTH SHAPES IN ONE PROJECT, which is the real one the bound was written for: 3b1b/manim
    # refuses our flags AND reads stdin while importing, and `_MOST_REPAIRS` names it.
    # Refusals alone can no longer reach a bound of three, and that is a fact about our
    # invocation rather than about this test: we pass `-q`, `-p no:cacheprovider` and
    # `--continue-on-collection-errors`, and dropping `-p` takes its value with it, so three
    # refusals exhaust the command line. (`--import-mode=importlib` was the fourth until
    # 2026-11-13, when it moved out of the fixed list.) So this conftest refuses while it has
    # an argument to refuse, and then reads stdin, which asks for `-s` and leaves the run
    # after the last repair still wanting one.
    (tmp_path / "conftest.py").write_text(
        "import sys\n"
        "if len(sys.argv) > 1:\n"
        "    sys.stderr.write('__main__.py: error: unrecognized arguments: '\n"
        "                     + sys.argv[1] + '\\n')\n"
        "    raise SystemExit(4)\n"
        "sys.stdin.read()\n")
    (tmp_path / "test_m.py").write_text(
        "from m import classify\n"
        "def test_pos():\n    assert classify(1) == 'p'\n")
    got = pytest_trace.decision_space_coverage(tmp_path, "python", 180.0, python_executable=None)
    assert "repaired its own invocation" in got["details"], got["details"]
    assert str(pytest_trace._MOST_REPAIRS) in got["details"]
    assert "our bound" in got["details"]


def test_a_run_that_needed_no_repair_says_nothing_about_the_bound(tmp_path):
    (tmp_path / "m.py").write_text(
        "def classify(x):\n    if x < 0:\n        return 'n'\n    return 'p'\n")
    (tmp_path / "test_m.py").write_text(
        "from m import classify\n"
        "def test_pos():\n    assert classify(1) == 'p'\n")
    got = pytest_trace.decision_space_coverage(tmp_path, "python", 180.0, python_executable=None)
    assert "repaired its own invocation" not in got["details"], got["details"]


def test_bytecode_is_not_a_folder_of_tests(tmp_path):
    """`tests/__pycache__` cost one pytest invocation that found nothing and then reported
    itself as a folder whose tests did not pass. One underscore is kept, because
    K-Dense-AI/scientific-agent-skills asks us to collect its own tests/_contract and
    tests/_meta."""
    (tmp_path / "tests").mkdir()
    for name in ("alpha", "_contract", "__pycache__", ".cache"):
        (tmp_path / "tests" / name).mkdir()
    assert pytest_trace.collection_targets(tmp_path, "boom") == [
        "tests/_contract", "tests/alpha"]


def test_every_row_says_how_long_its_runs_took():
    """coqui-ai/TTS needs 20,997 seconds for one randomized run, measured unbounded on
    2026-11-12, and its rows said only "timed out" and "it was allowed 3600s": a reader met our
    stopwatch and could not tell it from a fact about TTS. A row that failed carried the figure
    inside the counts line already; a row that passed carried nothing."""
    real = "42 failed, 182 passed, 49 warnings, 34 errors in 20996.72s (5:49:56)"
    assert pytest_trace.seconds_taken(real) == 20996.72
    assert "20996.7s" in pytest_trace.took(pytest_trace.seconds_taken(real))
    assert pytest_trace.seconds_taken("2 passed in 0.31s") == 0.31
    assert "0.3s" in pytest_trace.took(0.31)


def test_a_run_pytest_did_not_time_says_nothing_about_duration():
    assert pytest_trace.seconds_taken("ERROR: cannot collect 155 skills") is None
    assert pytest_trace.took(None) == ""


def test_the_duration_reaches_a_clean_row(tmp_path):
    """The reading most likely to be compared against its neighbours is a clean one, and that
    was the row carrying no duration at all."""
    (tmp_path / "m.py").write_text("def classify(x):\n    return 'p' if x else 'n'\n")
    (tmp_path / "test_m.py").write_text(
        "from m import classify\ndef test_pos():\n    assert classify(1) == 'p'\n")
    got = pytest_trace.test_determinism(tmp_path, "python", 1, 120.0, python_executable=None)
    assert got["value"] == "1/1", got["details"]
    assert "the longest run took" in got["details"], got["details"]
