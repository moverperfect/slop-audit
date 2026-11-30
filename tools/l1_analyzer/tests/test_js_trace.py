"""The JS/TS runtime harness (L1.19 c8 branch coverage, L1.20 shuffled-order determinism),
tested at the points where it is a pure function of its input, a real function of the real
filesystem, or a real function of the real environment.

What this file used to contain, and why it does not: eleven tests built on `_cover_run` and
`_det_stub`, which replaced `_node` and `_run_untrusted` so that a fake wrote
`coverage-summary.json` and the module then read it back. The assertion was that the module
can parse a file the test had written moments earlier, and the vitest and jest summary strings
it matched on were the test author's, not the runner's. If vitest changed its wording or c8
changed its summary schema, all eleven stayed green while the harness broke in the field.

The claims those tests defended are real: the bands, the c8-missing n/a, the no-summary n/a,
the zero-branches n/a and the per-seed failure surfacing. They went unproved for as long as
`decision_space_coverage` probed node, probed c8, ran the wrap, opened a temp directory, read
the summary and decided the band inside one function, because a fake was then the only way in.
`_coverage_verdict(branches, returncode, runtime, 300.0)` and `_determinism_verdict(per_seed, runner,
runtime, 300.0, 1)` are now the decisions on their own, taking plain values and doing no I/O, and the
tests at the end of this file assert them as `f(input) == expected`.

What is new here: the pure helpers those tests reached only indirectly are now asserted
directly, so the runner detection, the test-command reading, the installed-version reading,
the ran-marker and the failure summary are proved on their own terms.
"""

import json
import os
import shutil
from pathlib import Path

import pytest
from l1_analyzer import js_supply, js_targets, js_trace, node_host, node_version

_NEEDS_NODE = pytest.mark.skipif(shutil.which("node") is None,
                                 reason="needs a real node on PATH; a stubbed one proves nothing")

# A project that pins no node version, and a machine with nothing to offer it: the whole of
# what the PATH builder and the runtime line read out of a choice.
_NO_PIN: node_version.Choice = {"directory": None, "version": "", "pin": "", "source": "",
                                "why": "the project pins no node version"}


def _write_pkg(tmp_path, scripts: dict, dev: dict) -> None:
    """Write a real package.json. Both arguments are required: a default here would hide
    which shape each test used, and the shape is the input under test."""
    (tmp_path / "package.json").write_text(json.dumps({"scripts": scripts,
                                                       "devDependencies": dev}))


def _manifest(path, scripts: dict, dev: dict) -> None:
    """Write one package.json at `path`, creating its directory. Both tables are required:
    which shape a test used is the input under test."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"scripts": scripts, "devDependencies": dev}))


def _package(path, manifest: dict) -> js_targets.Package:
    """One manifest in the tree as the pure questions receive it: the path it was read from,
    what it says, what lies beside it, and which runner is installed near it. Every field is
    named at every call site, because which shape a test used is the input under test."""
    return {"path": path, "manifest": manifest, "names": ["package.json"],
            "installed": "", "called": ""}


def _no_modules(repo, targets) -> str:
    """Why none of these targets can run, in the words the row would carry."""
    return js_supply.uninstalled(repo, [one["directory"] for one in targets],
                                 [one["found"] for one in targets])


def _measured(covered: int, total: int, lines: tuple[int, int] | None) -> js_trace.Measured:
    """One package's finished run. Every field named at every call site."""
    return {"ok": True, "branches": {"covered": covered, "total": total, "pct": 0.0},
            "lines": lines, "returncode": 0, "how": "vitest v8 coverage", "said": ""}


def _target(directory) -> js_targets.Target:
    """One target this harness would measure, as the budget rule receives it."""
    return {"directory": directory, "runner": "vitest", "test_command": "vitest run",
            "found": f"{directory.name}/package.json"}


def test_l20_na_when_runner_not_drivable(tmp_path):
    (tmp_path / "node_modules").mkdir()
    _write_pkg(tmp_path, {"test": "mocha"}, {"mocha": "^10.0.0"})
    r = js_trace.test_determinism(tmp_path, 5, 30, runtime_override=None)
    assert r["band"] == "n/a"
    assert "order-randomizing runner" in r["details"] and "mocha" in r["details"]


@pytest.mark.parametrize("major,expect", [
    (30, " and tests within each file by --randomize"),
    (29, " and tests within each file by --randomize"),
    (26, "jest 26 refuses --randomize"),
    (None, "could not be read"),
])
def test_what_a_jest_row_says_was_shuffled(major, expect):
    """jest 26 to 28 exit on `--randomize` with "Unrecognized option" and 29 and 30 take it,
    so one jest row has shuffled its files and another has shuffled its files AND the tests
    inside them. A row that said only "shuffled-order jest runs" would be claiming the
    second on a project that got the first (measured 2026-11-11 on all five versions)."""
    said = js_trace._shuffled_by("jest", major, "jest's installed package.json could not be read")
    assert "files ordered by the sequencer this harness supplied" in said
    assert expect in said


def test_a_vitest_row_claims_no_sequencer():
    # vitest shuffles its own order, and naming a jest sequencer on a vitest row would be a
    # claim about an instrument that never ran.
    assert js_trace._shuffled_by("vitest", None, "") == ""


def test_l19_names_every_place_it_looked_for_a_suite(tmp_path):
    (tmp_path / "node_modules").mkdir()
    _write_pkg(tmp_path, {"lint": "eslint ."}, {"prettier": "^3.0.0"})
    details = js_trace.decision_space_coverage(tmp_path, 30, runtime_override=None)["details"]
    assert "declares no test command" in details
    assert "no vitest or jest config lies at the root" in details
    assert "the tree holds no other package.json" in details


def test_the_other_manifests_are_named_and_not_counted(tmp_path):
    """"none of the 2 other package.json in the tree" is a number the reader cannot check.

    KeygraphHQ/shannon's row said exactly that, and whether those two are packages with
    suites or a pair of config stubs is the whole question its reader has. The opposite case
    reads worse: anthropics/claude-code said "none of the 0 other package.json", in a
    repository that holds no package.json at all.
    """
    (tmp_path / "node_modules").mkdir()
    _write_pkg(tmp_path, {"lint": "eslint ."}, {"prettier": "^3.0.0"})
    for where in ("gitnexus", "gitnexus-web"):
        _manifest(tmp_path / where / "package.json", {"build": "tsc"}, {})
    details = js_trace.decision_space_coverage(tmp_path, 30, runtime_override=None)["details"]
    assert "gitnexus/package.json" in details and "gitnexus-web/package.json" in details
    assert "0 other package.json" not in details


def _c8_branches(covered: int, total: int) -> dict:
    """The `total.branches` object a coverage summary carries. Every field is named at every
    call site: a default here would hide which number the band actually read.

    No `pct`. The report writes one and the verdict stopped reading it on 2026-09-23, when
    this language joined the shared verdict the other seven use: the share is computed from
    the counts, so a report whose own percentage disagreed with its own counts could no longer
    publish the percentage."""
    return {"total": total, "covered": covered, "skipped": total - covered}


_CLEAN = (0, "Test Files  1 passed (1)\nTests  12 passed (12)")
_FAILED = (1, "Test Files  1 failed (1)\nTests  2 failed | 10 passed (12)")

def test_a_finished_run_yields_the_branch_share_the_runner_measured():
    r = js_trace._coverage_verdict(_c8_branches(38, 40), 0, "v22.3.0 via nvm", 300.0,
                                   "c8 branch counters (V8)", "", None, a_test_ran=True)
    assert r["value"] == 95.0 and r["band"] == "Healthy"
    assert "38/40 decision branches exercised by tests" in r["details"]
    assert "c8 branch counters (V8)" in r["details"]
    assert "suite passed" in r["details"] and "v22.3.0 via nvm" in r["details"]


def test_the_line_names_whatever_actually_measured_the_run():
    """Three routes reach this verdict and only one of them is c8. The sentence said c8
    whatever had run, which is a claim about the measurement rather than about the code."""
    r = js_trace._coverage_verdict(_c8_branches(1, 2), 0, "v22.3.0", 300.0,
                                   "vitest v8 coverage", "", None, a_test_ran=True)
    assert "vitest v8 coverage" in r["details"]
    assert "c8" not in r["details"]


@pytest.mark.parametrize("covered,total,returncode,value,band,says", [
    # A non-zero exit means the suite ran and some tests failed. The branches they took are
    # real, so this is a measurement, and the exit is named so the reader knows the shape.
    pytest.param(7, 10, 1, 70.0, "Not Healthy", "suite exit 1",
                 id="a-failing-but-valid-run-is-still-measured"),
    # Zero branches is an absence, not a zero per cent: a tree with nothing to cover has not
    # been measured badly, it has not been measured.
    pytest.param(0, 0, 0, "n/a", "n/a", "no enumerable decision branches",
                 id="zero-countable-branches-is-absent-not-zero-per-cent"),
])
def test_the_verdict_reads_each_shape_of_finished_run(covered, total, returncode, value,
                                                      band, says):
    r = js_trace._coverage_verdict(_c8_branches(covered, total), returncode, "v22.3.0", 300.0,
                                   "c8 branch counters (V8)", "", None, a_test_ran=True)
    assert r["value"] == value and r["band"] == band
    assert says in r["details"]


@pytest.mark.parametrize("covered,total,band", [
    (1, 1, "Healthy"),
    (9001, 10000, "Healthy"),
    (9, 10, "Not Healthy"),        # exactly 90 is not above 90
    (6, 10, "Not Healthy"),        # exactly 60 is the floor of the middle band
    (5999, 10000, "Slop"),
    (0, 2, "Slop"),                # a measured zero: branches exist and none were taken
])
def test_the_coverage_bands_are_decided_at_the_exact_edges(covered, total, band):
    r = js_trace._coverage_verdict(_c8_branches(covered, total), 0, "node", 300.0,
                                   "c8 branch counters (V8)", "", None, a_test_ran=True)
    assert r["band"] == band


def test_a_timed_out_run_is_named_rather_than_scored():
    # Decided before any total is read: a killed run wrote no summary, so there is nothing to
    # hand over but an empty object, and the verdict must reach its answer without it.
    r = js_trace._coverage_verdict(None, 124, "node", 300.0, "c8 branch counters (V8)", "", None, a_test_ran=True)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "timed out" in r["details"]


def test_every_run_clean_is_the_full_score_and_healthy():
    r = js_trace._determinism_verdict([_CLEAN] * 5, "vitest", "v22.3.0", 300.0, 1)
    assert r["value"] == "5/5" and r["band"] == "Healthy"
    assert "5 of 5 shuffled-order vitest runs passed cleanly" in r["details"]
    assert "v22.3.0" in r["details"]


def test_one_run_short_is_not_healthy_and_two_short_is_slop():
    one = js_trace._determinism_verdict([_CLEAN] * 4 + [_FAILED], "vitest", "node", 300.0, 1)
    assert one["value"] == "4/5" and one["band"] == "Not Healthy"
    two = js_trace._determinism_verdict([_CLEAN] * 3 + [_FAILED] * 2, "vitest", "node", 300.0, 1)
    assert two["value"] == "3/5" and two["band"] == "Slop"


def test_a_failing_seed_is_named_with_the_line_that_says_why():
    r = js_trace._determinism_verdict([_CLEAN, _CLEAN, _FAILED, _CLEAN, _CLEAN], "vitest", "node", 300.0, 1)
    assert r["value"] == "4/5"
    assert "seed 3: Test Files  1 failed (1)" in r["details"]


def test_at_most_three_failing_seeds_are_named():
    r = js_trace._determinism_verdict([_FAILED] * 5, "vitest", "node", 300.0, 1)
    assert r["value"] == "0/5" and r["band"] == "Slop"
    assert r["details"].count("seed ") == 3


def test_a_seed_that_timed_out_stops_the_count_and_names_that_seed():
    r = js_trace._determinism_verdict([_CLEAN, _CLEAN, (124, "")], "vitest", "node", 300.0, 1)
    assert r["band"] == "n/a" and r["value"] == "n/a"
    assert "seed 3" in r["details"] and "timed out" in r["details"]


def test_a_seed_whose_runner_executed_no_suite_is_not_a_failing_run():
    # The not-run guard. npm failing to find the runner is a broken project, not a flaky one,
    # and counting it as a failing run reports it as non-determinism.
    r = js_trace._determinism_verdict([(1, "npm error could not determine executable")], "vitest", "v22.3.0", 300.0, 1)
    assert r["band"] == "n/a" and "did not run" in r["details"]
    assert "seed 1" in r["details"] and "vitest" in r["details"] and "v22.3.0" in r["details"]


def test_no_runs_at_all_is_absent_not_a_clean_sweep():
    # Zero clean out of zero runs satisfies `passing == runs`, which is how a measure that ran
    # nothing issues itself a clean bill. It is the absence of a measurement.
    r = js_trace._determinism_verdict([], "vitest", "node", 300.0, 1)
    assert r["band"] == "n/a" and r["value"] == "n/a"


def test_the_c8_route_names_the_program_this_harness_installed(tmp_path):
    # `npx --no-install c8` is what printed "npx canceled due to missing packages" on four
    # panel rows: npx was asked to resolve a tool out of the project, and the project never
    # had it.
    build, how = js_trace.c8_route("yarn jest --ci", js_supply.c8_program(tmp_path))
    command = build(tmp_path / "reports", tmp_path / "counters")
    assert command[0] == str(tmp_path / "node_modules" / js_supply.SUPPLY_DIR
                             / "node_modules" / ".bin" / "c8")
    # Through a shell, because a test script is shell: socket.io's packages write
    # `npm run compile && npm run test:default`, and splitting that into words hands npm
    # `run compile && npm run ...` as arguments to `npm run`.
    assert command[-3:] == ["bash", "-c", "yarn jest --ci"]
    assert "npx" not in command and how == "c8 branch counters (V8)"


def test_vitest_is_asked_for_a_report_even_when_a_test_fails(tmp_path):
    # vitest's coverage.reportOnFailure is false by default, so one failing test in portainer's
    # 320 files left nothing to read and the row said "coverage produced no data".
    build, _how = js_trace._COVERAGE_ROUTES["vitest"]
    assert "--coverage.reportOnFailure" in build(tmp_path, tmp_path)


def test_a_target_with_neither_a_runner_nor_a_command_is_refused(tmp_path):
    # c8 wraps a command and there is none to wrap. Reached with an empty command line, c8
    # exits cleanly over no files and the report says the project has no branches.
    target: js_targets.Target = {"directory": tmp_path, "runner": None,
                               "test_command": None, "found": "apps/console/package.json"}
    answer = js_trace._measure(tmp_path, target, _NO_PIN, tmp_path / "scratch", 30,
                               wrap_in_c8=False)
    assert answer["ok"] is False
    assert "no test command to wrap" in answer["why"]
    assert "apps/console/package.json" in answer["why"]


def test_the_branches_of_every_package_are_added_up():
    # A monorepo is several runs and the indicator publishes one share, so the share is
    # computed from the summed counts rather than averaged over packages: a package with four
    # branches does not weigh as much as one with four hundred.
    assert js_trace.totalled([_measured(3, 4, None), _measured(97, 396, None)]) == \
        {"covered": 100, "total": 400, "pct": 25.0}


def test_a_sum_over_no_branches_is_not_a_division():
    assert js_trace.totalled([_measured(0, 0, None)])["pct"] == 0.0


def test_the_lines_are_summed_only_from_the_packages_that_reported_them():
    assert js_trace._summed_lines([_measured(1, 2, (10, 20)), _measured(1, 2, None)]) == (10, 20)
    assert js_trace._summed_lines([_measured(1, 2, None)]) is None


def test_a_suite_not_run_the_projects_way_says_so(tmp_path):
    # quill's test script is `run-s test:*`, which runs vitest twice with two configs of its
    # own. Driving vitest directly measures something real and it is not that suite, so the
    # line names the command that produced the number.
    assert js_trace._instead_of("vitest", "run-s test:*") == \
        ", driven as vitest rather than by the project's own `run-s test:*`"


@pytest.mark.parametrize("test_cmd", ["vitest", "vitest run", "jest", None])
def test_a_project_whose_script_is_the_runner_needs_no_note(test_cmd):
    # A note on every result is one a reader learns to skip. `vitest run --coverage` IS what
    # a project running `vitest run` does.
    runner = "jest" if test_cmd and test_cmd.startswith("jest") else "vitest"
    assert js_trace._instead_of(runner, test_cmd) == ""


def test_the_path_a_run_gets_keeps_this_machines_own(tmp_path, monkeypatch):
    # Prepended, not replaced: without the machine's PATH there is no node to run anything.
    monkeypatch.setenv("PATH", "/usr/bin")
    assert js_trace._run_env(tmp_path, tmp_path, _NO_PIN)["PATH"] == \
        f"{tmp_path / 'node_modules' / '.bin'}{os.pathsep}/usr/bin"


def test_the_pinned_node_comes_before_the_projects_own_programs(tmp_path, monkeypatch):
    # A node_modules/.bin shim is a script that runs whatever `node` it finds, so the version
    # has to be in front of it or the shim picks the machine's.
    monkeypatch.setenv("PATH", "/usr/bin")
    choice: node_version.Choice = {"directory": tmp_path / "v26" / "bin",
                                   "version": "v26.13.0", "pin": "26",
                                   "source": "engines.node", "why": ""}
    assert js_trace._run_env(tmp_path, tmp_path, choice)["PATH"] == os.pathsep.join(
        [str(tmp_path / "v26" / "bin"), str(tmp_path / "node_modules" / ".bin"), "/usr/bin"])


def test_a_pin_this_machine_cannot_meet_adds_nothing_to_the_path(tmp_path, monkeypatch):
    # And the row says so, rather than implying the project's own runtime measured it.
    monkeypatch.setenv("PATH", "/usr/bin")
    unmet: node_version.Choice = {"directory": None, "version": "", "pin": ">=26",
                                  "source": "engines.node",
                                  "why": "no node this machine has installed satisfies "
                                         "engines.node '>=26'"}
    assert js_trace._run_env(tmp_path, tmp_path, unmet)["PATH"] == \
        f"{tmp_path / 'node_modules' / '.bin'}{os.pathsep}/usr/bin"


def test_a_budget_measures_as_many_packages_as_it_can_pay_for(tmp_path):
    # A target given thirty seconds is a timeout this harness arranged. The row says how many
    # of the declared suites the budget reached, so the share is never read as the whole.
    #
    # WHICH TARGETS, and not only how many. A count is a proxy for this contract and agrees
    # with it while the slice is right: `affordable` promises the FIRST n, in the order the
    # tree declared them, so a version that kept the last five or shuffled them would pass a
    # length assertion and measure a different set of packages. Two tests of mine were caught
    # asserting a proxy on 2026-11-12, both by somebody else, and this was the third.
    targets = [_target(tmp_path / f"p{number}") for number in range(30)]
    assert js_trace.affordable(targets, 900.0) == targets[:5]
    assert js_trace.affordable(targets, 3600.0) == targets[:20]
    # And never none: one target measured over its whole budget beats a refusal.
    assert js_trace.affordable(targets, 30.0) == targets[:1]


def test_l19_na_without_node(monkeypatch, tmp_path):
    # An empty PATH is a real machine state: shutil.which genuinely finds no node.
    monkeypatch.setenv("PATH", "")
    assert js_trace.decision_space_coverage(tmp_path, 30, runtime_override=None)["band"] == "n/a"


def test_suite_ran_detects_execution():
    assert js_trace._suite_ran("vitest", "Test Files  1 passed (1)")
    assert js_trace._suite_ran("jest", "Tests:       3 passed, 3 total")
    assert not js_trace._suite_ran("vitest", "npm error could not determine executable")


def test_failure_summary_names_a_reason_rather_than_a_bare_score():
    out = "RUN  v2.0.0\nTest Files  1 failed (3)\nTests  2 failed | 10 passed (12)"
    assert js_trace._failure_summary(out) == "Test Files  1 failed (3)"


def test_failure_summary_falls_back_to_the_first_line():
    assert js_trace._failure_summary("something broke\nsecond line") == "something broke"


def test_nvm_dir_detects_nvm_sh(monkeypatch, tmp_path):
    monkeypatch.setenv("NVM_DIR", str(tmp_path / "nvm"))
    assert node_host._nvm_dir() is None                      # no nvm.sh yet
    (tmp_path / "nvm").mkdir()
    (tmp_path / "nvm" / "nvm.sh").write_text("")
    assert node_host._nvm_dir() == tmp_path / "nvm"


def test_wrap_sources_nvm_and_preserves_the_command(monkeypatch, tmp_path):
    # A real NVM_DIR holding a real nvm.sh, not a replaced _nvm_dir. The env var and the file
    # are the whole of what _nvm_dir reads, so this reaches the same branch honestly.
    nvm = tmp_path / ".nvm"
    nvm.mkdir()
    (nvm / "nvm.sh").write_text("")
    monkeypatch.setenv("NVM_DIR", str(nvm))
    wrapped = js_trace._wrap(tmp_path, ["npx", "c8", "--version"])
    assert wrapped[0:2] == ["bash", "-c"]
    assert "nvm.sh" in wrapped[2] and "nvm use" in wrapped[2] and 'exec "$@"' in wrapped[2]
    assert wrapped[3] == "nvm" and wrapped[4:] == ["npx", "c8", "--version"]   # command preserved


def test_wrap_is_a_noop_without_nvm(monkeypatch, tmp_path):
    monkeypatch.setenv("NVM_DIR", str(tmp_path / "absent"))   # no nvm.sh under it
    assert js_trace._wrap(tmp_path, ["node", "--version"]) == ["node", "--version"]


def test_a_root_with_no_manifest_is_not_a_project_with_no_tests(tmp_path):
    """AdGuardHome, appsmith, mattermost, siyuan and claude-code carry no package.json at the
    top at all. "no readable package.json in the repo" is a sentence about a repository that
    has one, with a suite in it, two directories down."""
    _manifest(tmp_path / "client" / "package.json", {"test": "vitest run"},
              {"vitest": "^2.0.0"})
    answer = js_trace._toolchain(tmp_path)
    assert answer["ok"] is True
    assert answer["manifest"] == {}
    assert answer["root_said"] == "the repository root carries no package.json"
    targets = js_targets._targets(tmp_path, answer["manifest"], answer["names"],
                                answer["installed"], answer["called"],
                                answer["others"])
    assert [one["found"] for one in targets] == ["client/package.json"]


def test_a_root_with_no_manifest_and_nothing_below_it_is_refused(tmp_path):
    answer = js_trace._toolchain(tmp_path)
    assert answer["ok"] is False
    assert "no readable package.json" in answer["refusal"]["details"]


def test_a_tree_with_no_shuffleable_runner_names_every_place_it_looked(tmp_path):
    root = {"scripts": {"test": "lerna exec yarn test"}, "devDependencies": {}}
    others = [_package(tmp_path / "packages" / "one" / "package.json",
                       {"scripts": {"test": "mocha"}, "devDependencies": {"mocha": "^10"}})]
    answer: js_trace.Resolved = {"ok": True, "manifest": root, "names": ["package.json"],
                                 "installed": "", "called": "", "others": others,
                                 "root_said": "the root package.json declares no test "
                                              "command (scripts.test)"}
    target, looked = js_targets._drivable(tmp_path, root, ["package.json"], "", "", others)
    assert target is None
    said = js_trace._nothing_to_shuffle(tmp_path, answer, looked)
    # The command, not "no runner": `lerna exec yarn test` is a fact about the project and
    # "no recognized test runner" is a fact about this harness's vocabulary.
    assert "`lerna exec yarn test` in the root package.json" in said
    assert "names no runner this harness can shuffle" in said
    assert "mocha in packages/one/package.json" in said


@pytest.mark.parametrize("running,refused", [
    ("v26.13.0", False),
    ("v24.22.2", False),
    ("v22.23.4", True),
    ("v18.20.8", True),
    ("an unknown node runtime", True),
])
def test_nodes_own_runner_is_shuffled_from_node_24(running, refused):
    """Measured 2026-11-11 on node 18, 20, 22, 24 and 26: `--test-randomize` is "bad option"
    up to 22, accepted from 24, and shuffles the file order on 26. Four panel repositories
    run their suites through node's runner, so the refusal has to name the version that ran
    rather than the project."""
    said = js_trace._too_old_to_shuffle(running)
    assert bool(said) is refused
    if refused:
        assert running in said and "--test-randomize" in said or "reported" in said


def test_nodes_own_runner_is_driven_by_the_projects_own_command():
    """The closest this indicator gets to the suite as published: the project's command runs
    unchanged and only the order is altered, because node takes those flags in NODE_OPTIONS
    from the same version that takes them on the command line."""
    command, ordering = js_trace._shuffled_run(js_targets.NODE_RUNNER, 3, None, None,
                                               "npm run build && node scripts/test.js")
    assert command == ["bash", "-c", "npm run build && node scripts/test.js"]
    assert ordering == {"NODE_OPTIONS": "--test-randomize --test-random-seed=3"}
    # And the row says that is what happened, rather than claiming a runner was driven.
    assert "NODE_OPTIONS" in js_trace._shuffled_by(js_targets.NODE_RUNNER, None, "")
    assert js_trace._instead_of(js_targets.NODE_RUNNER, "node scripts/test.mjs") == ""


def test_a_node_run_that_failed_tests_is_not_a_broken_build():
    """node writes `ℹ fail 2` where vitest writes `2 failed`, so its count needs its own
    spelling or every failing node run is recorded as a build that broke."""
    clean = (0, "ℹ tests 12\nℹ pass 12\nℹ fail 0\n")
    failing = (1, "ℹ tests 12\nℹ pass 10\nℹ fail 2\n")
    result = js_trace._determinism_verdict([clean, clean, failing], js_targets.NODE_RUNNER,
                                           "v26.13.0", 300.0, 1)
    assert result["value"] == "2/3"
    assert "fail 2" in result["details"]


@pytest.mark.parametrize("test_cmd,noted", [
    ("vitest", False),
    ("vitest run", False),
    ("jest", False),
    # Arguments are a different command: react-hook-form's own config excludes the
    # playwright specs under `e2e/`, and a bare jest discovered them and failed them.
    ("jest --config ./scripts/jest/jest.config.js", True),
    ("vitest run --hideSkippedTests", True),
    ("run-s test:*", True),
])
def test_a_command_this_harness_did_not_run_is_named(test_cmd, noted):
    runner = "jest" if test_cmd.startswith("jest") else "vitest"
    said = js_trace._instead_of(runner, test_cmd)
    assert bool(said) is noted
    if noted:
        assert test_cmd[:40] in said


@pytest.mark.parametrize("test_cmd,expected", [
    # react-hook-form: a bare jest discovered the playwright specs its config excludes.
    ("jest --config ./scripts/jest/jest.config.js",
     ["--config", "./scripts/jest/jest.config.js"]),
    ("jest --config=.jest.ts", ["--config=.jest.ts"]),
    ("vitest run -c vitest.unit.config.ts", ["-c", "vitest.unit.config.ts"]),
    # Everything else is about how the project reads its own output, and `--watch` would
    # never return.
    ("vitest run --hideSkippedTests", []),
    ("jest --watch", []),
    ("vitest", []),
    (None, []),
])
def test_the_projects_own_suite_flags_are_passed_through(test_cmd, expected):
    assert js_trace.suite_flags(test_cmd) == expected


def test_a_passing_test_whose_name_says_fail_is_not_the_failure():
    """portainer's row quoted `✓ should show error notification when download fails 313ms`
    as its evidence of a failing run, in three of five seeds: a passing test whose name
    contains the word. The runner's own summary count is what a failure looks like."""
    output = ("\x1b[32m✓\x1b[39m should show error notification when download fails 313ms\n"
              " FAIL  app/react/components/Table.test.tsx\n"
              "Tests  2 failed | 318 passed (320)\n")
    said = js_trace._failure_summary(output)
    assert said == "Tests  2 failed | 318 passed (320)"
    assert "\x1b" not in said


def test_the_failed_file_is_named_when_the_runner_printed_no_count():
    output = "\x1b[31m FAIL \x1b[39m app/react/components/Table.test.tsx\nsome other line\n"
    assert js_trace._failure_summary(output) == "FAIL  app/react/components/Table.test.tsx"


def test_the_colour_a_runner_writes_comes_off_before_a_row_carries_it():
    # A published row carrying \u001b[32m is unreadable, and three portainer seeds carried it.
    assert js_trace.plain("\x1b[32m✓\x1b[39m passed") == "✓ passed"


def test_a_c8_number_from_a_run_with_no_test_summary_says_so():
    """chrome-devtools-mcp's test command is `npm run build && node scripts/test.js`, the
    build is a gn/ninja Chromium build, and gn is not on this machine. The build died, c8
    counted the build script, and the row read 43.8% and Slop over 16 branches about a
    project whose suite never started."""
    said = js_trace._unwitnessed(None, 1, "gn: command not found\nnpm ERR! code 127\n")
    assert "no test runner's own summary appeared" in said
    # A suite that ran and failed its tests is a measurement, and says nothing extra.
    assert js_trace._unwitnessed(None, 1, "Tests  2 failed | 10 passed (12)\n") == ""
    assert js_trace._unwitnessed(None, 1, "ℹ tests 12\nℹ fail 2\n") == ""
    # And a clean exit, or a runner this harness drove itself, needs no warning either.
    assert js_trace._unwitnessed(None, 0, "anything") == ""
    assert js_trace._unwitnessed("vitest", 1, "nothing") == ""


def test_a_report_with_no_file_in_it_is_not_a_tree_with_no_branches():
    """react-hook-form's own config runs 1,924 tests and neither of jest's coverage providers
    reports a single file, because its `@swc/jest` transform does not instrument. The row
    said "no enumerable decision branches found in the measured tree", which reads as a fact
    about their code and is a fact about the instrument."""
    assert js_trace._files_in({"total": {"branches": {"total": 0}}}) == 0
    assert js_trace._files_in({"total": {}, "src/a.ts": {}, "src/b.ts": {}}) == 2
    assert js_trace._files_in("not a summary") == 0


# --- A band is a claim about the whole suite -------------------------------


def test_a_repair_pass_count_carries_no_band():
    """PANEL_SEEDS=1 asks only whether the suite executes. 1 of 1 would grade Healthy on the
    published rule, and a reader scanning a column of bands would see a determinism verdict
    where no determinism was measured."""
    verdict = js_trace._determinism_verdict([(0, "Test Files  3 passed")], "vitest",
                                            "v22.23.4", 600.0, 1)
    assert verdict["value"] == "1/1"
    assert verdict["band"] == "n/a"
    assert "1 of the published 5 randomized runs" in verdict["details"]


def test_five_clean_runs_of_one_package_in_a_monorepo_carry_no_band():
    """This indicator affords five runs of one package, and the other declarations never
    ran. 5 of 5 over one of forty reads in a column exactly like 5 of 5 over forty."""
    runs = [(0, "Test Files  3 passed")] * 5
    verdict = js_trace._determinism_verdict(runs, "vitest", "v22.23.4", 600.0, 40)
    assert verdict["value"] == "5/5"
    assert verdict["band"] == "n/a"
    assert "one of the 40 places in this tree that declare a suite was shuffled" \
        in verdict["details"]


def test_five_clean_runs_of_the_only_declared_suite_keep_their_band():
    """The ordinary repository declares its suite in one place and has it measured there.
    Nothing is lost, so nothing is withheld."""
    runs = [(0, "Test Files  3 passed")] * 5
    verdict = js_trace._determinism_verdict(runs, "vitest", "v22.23.4", 600.0, 1)
    assert verdict["value"] == "5/5" and verdict["band"] == "Healthy"


def test_a_refusal_is_left_alone():
    """A run that never executed a suite has no count to grade and says why already."""
    verdict = js_trace._determinism_verdict([(1, "command not found")], "vitest",
                                            "v22.23.4", 600.0, 9)
    assert verdict["value"] == "n/a"
    assert "no band, because" not in verdict["details"]


def test_unbanded_says_every_reason_at_once():
    both = js_trace.unbanded({"value": "1/1", "band": "Healthy", "details": "1 of 1 ran"},
                             js_trace._why_unbanded(1, 7))
    assert both["band"] == "n/a"
    assert "randomized runs were made" in both["details"]
    assert "7 places in this tree" in both["details"]


# --- One repository, one runtime ------------------------------------------


def _resolved(manifest, others=()) -> js_trace.Resolved:
    """A repository as `_toolchain` hands it over, with nothing installed and nothing
    called. Every field named, because which shape a test used is the input under test."""
    return {"ok": True, "manifest": manifest, "names": ["package.json"], "installed": "",
            "called": "", "others": list(others),
            "root_said": "the root package.json declares no test command (scripts.test)"}


# This machine's five nodes, as node_version.installs() reports them, handed in rather than
# patched: the package has a test that refuses a test replacing a name inside the module it
# exercises, and it caught two of mine today before this one.
_FIVE_NODES = [("v26.13.0", Path("/fnm/26/bin")), ("v24.22.2", Path("/fnm/24/bin")),
               ("v22.23.4", Path("/fnm/22/bin")), ("v20.20.2", Path("/fnm/20/bin")),
               ("v18.20.8", Path("/fnm/18/bin"))]


def test_both_indicators_take_the_same_node_for_one_repository(tmp_path):
    """L1.20 began raising an unpinned project to a node that can shuffle, so node's own
    runner could be ordered, while L1.19 kept the ambient node: on bigvps that was 24.22.2
    against 22.23.4 on 2026-11-12. Two numbers on one row from two runtimes, each naming its
    own, is the install-and-measurement asymmetry one level in."""
    nodes_own = _resolved({"scripts": {"test": "node --test src/*.test.js"},
                           "devDependencies": {}})
    choice = js_trace.node_choice(tmp_path, nodes_own, _FIVE_NODES)
    assert choice["version"] == "v24.22.2"
    assert "takes --test-randomize from node 24" in choice["why"]


def test_a_tree_with_no_node_runner_is_left_on_its_own_pin(tmp_path):
    vitest = _resolved({"scripts": {"test": "vitest run"},
                        "devDependencies": {"vitest": "^2.0.0"}})
    assert js_trace.node_choice(tmp_path, vitest, _FIVE_NODES)["directory"] is None


def test_a_pinned_project_keeps_its_pin_even_when_it_cannot_shuffle(tmp_path):
    """The pin is a fact about how the project ships, and the refusal that follows it is the
    project's. Only an unpinned project is moved."""
    pinned = _resolved({"scripts": {"test": "node --test src/*.test.js"},
                        "engines": {"node": "18"}, "devDependencies": {}})
    choice = js_trace.node_choice(tmp_path, pinned, _FIVE_NODES)
    assert choice["version"] == "v18.20.8" and choice["pin"] == "18"


def test_a_declared_runner_that_is_not_installed_is_not_driven(tmp_path):
    """remotion-dev/remotion declares vitest in packages/convert and runs `bun test test`.

    `npx --no-install vitest run` printed "sh: 1: vitest: not found" and the row read "the
    suite did not run", which is a sentence about their project for a program this harness
    could not find. videojs/video.js went the same way from the root, and
    Crosstalk-Solutions/project-nomad from `admin`, where npx tried to fetch vitest@5.1.0 off
    the registry instead. Three rows on 2026-11-12, one decision.
    """
    target: js_targets.Target = {"directory": tmp_path, "runner": "vitest",
                                 "test_command": "bun test test",
                                 "found": "packages/convert/package.json"}
    assert js_trace._driven(tmp_path, target) is None

    # And with vitest where a run there would load it, the runner route is the right one: the
    # fix must not take the c8 route away from every vitest project.
    (tmp_path / "node_modules" / "vitest").mkdir(parents=True)
    (tmp_path / "node_modules" / "vitest" / "package.json").write_text('{"version": "2.1.9"}')
    assert js_trace._driven(tmp_path, target) == "vitest"


def test_an_undrivable_runner_was_never_driven_anyway(tmp_path):
    """mocha is wrapped in c8 whether or not it is installed: this harness drives vitest and
    jest and nothing else, so the installed question is not asked of the others."""
    target: js_targets.Target = {"directory": tmp_path, "runner": "mocha",
                                 "test_command": "mocha test/index.ts",
                                 "found": "packages/engine.io/package.json"}
    assert js_trace._driven(tmp_path, target) is None


def test_the_packages_below_a_root_script_are_where_else_to_look(tmp_path):
    """socket.io's root test script is `npm run format:check && npm run compile && ...`.

    Wrapped in c8 the format check exited non-zero, no test ran, and the row said so while
    twelve packages declaring mocha sat unmeasured one directory down. pi is the same shape
    with fourteen. The first attempt is the root; this names the second.
    """
    root = {"scripts": {"test": "npm run format:check && npm run compile"},
            "devDependencies": {"mocha": "^10"}}
    _write_pkg(tmp_path, root["scripts"], root["devDependencies"])
    for where in ("packages/engine.io", "packages/socket.io"):
        _manifest(tmp_path / where / "package.json", {"test": "mocha test/index.ts"},
                  {"mocha": "^10"})
    answer = js_trace._toolchain(tmp_path)
    assert answer["ok"] is True
    tried = js_trace._measurable(tmp_path, answer["manifest"], answer)
    assert [one["found"] for one in tried] == ["the root package.json"]
    elsewhere = js_trace._other_places(tmp_path, answer["manifest"], answer, tried)
    assert sorted(one["found"] for one in elsewhere) == [
        "packages/engine.io/package.json", "packages/socket.io/package.json"]


def test_a_tree_with_nowhere_else_to_look_says_so(tmp_path):
    """And a repository that declares its suite in one place gets one attempt, not two: the
    budget is halved only when there is somewhere to spend the other half."""
    _write_pkg(tmp_path, {"test": "vitest run"}, {"vitest": "^2.0.0"})
    answer = js_trace._toolchain(tmp_path)
    tried = js_trace._measurable(tmp_path, answer["manifest"], answer)
    assert js_trace._other_places(tmp_path, answer["manifest"], answer, tried) == []


def test_the_c8_retry_counts_the_project_command_in_one_process(tmp_path):
    """react-hook-form runs 1,924 passing tests and jest reports coverage over no file.

    Its `@swc/jest` transform does not instrument, and neither of jest's providers reports
    anything (measured 2026-11-11), so the row read "no enumerable decision branches found in
    the measured tree" about a project with a working suite. c8 counts what the node process
    executes, so the retry wraps the project's own command and adds `--runInBand`, which runs
    every test jest would otherwise fork workers for, in order, in one process.
    """
    target: js_targets.Target = {"directory": tmp_path, "runner": "jest",
                                 "test_command": "jest --config ./scripts/jest/jest.config.js",
                                 "found": "the root package.json"}
    # The route is the caller's to choose, and with the retry asked for, the runner is not
    # driven even though it is installed.
    (tmp_path / "node_modules" / "jest").mkdir(parents=True)
    (tmp_path / "node_modules" / "jest" / "package.json").write_text('{"version": "29.7.0"}')
    assert js_trace._driven(tmp_path, target) == "jest"

    build, how = js_trace.c8_route(target["test_command"] + " --runInBand",
                                   js_supply.c8_program(tmp_path))
    assert build(tmp_path / "reports", tmp_path / "counters")[-1].endswith("--runInBand")
    assert how == "c8 branch counters (V8)"
