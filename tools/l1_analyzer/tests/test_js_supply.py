"""What the JS harness installs into a project's tree, and where it puts it.

These tests moved out of test_js_trace.py on 2026-11-11 with the code they cover: the jest
sequencer took js_trace past this package's own god-file gate, so the supply machinery became
its own module.

`run` is handed to `supply` rather than reached for, which is what lets these assert the paths
that install NOTHING without a network and without replacing a name inside the package. A
run that must not happen is a run that raises.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from l1_analyzer import js_supply


def _never(command: list[str], _seconds: float) -> subprocess.CompletedProcess[str]:
    """A run that must not happen. Every test below is a path where this harness installs
    nothing, and a fake that quietly returned success would prove the opposite."""
    raise AssertionError(f"nothing should have been installed, and {command} was")


# --- the coverage tool is supplied by the harness, not required of the project -------------

def test_jest_needs_nothing_supplied(tmp_path):
    # jest carries istanbul coverage in the box, so nothing is installed for it and there is
    # nothing to report about not installing it.
    assert js_supply.SUPPLIED["jest"] is None
    assert js_supply.supply(tmp_path, tmp_path, "jest", _never, 60.0) == (None, "")


def test_the_wrapper_tool_is_version_pinned():
    # c8 wraps any command, so it is independent of the project's runner and an instrument
    # whose version moves between repositories is not one instrument.
    assert js_supply._C8_VERSION.count(".") == 2


def test_the_vitest_provider_is_not_pinned():
    # @vitest/coverage-v8 declares one exact vitest version as its peer dependency, so a
    # pinned provider would refuse to load on every project not on that release.
    assert js_supply.SUPPLIED["vitest"] == "@vitest/coverage-v8"
    assert "@" not in js_supply.SUPPLIED["vitest"].removeprefix("@")


def test_a_vitest_project_with_no_vitest_on_disk_says_so_rather_than_nothing(tmp_path):
    # The route was chosen by reading the project's own manifest and vitest is not installed.
    # Reported as a reason, because otherwise the run fails minutes later with a sentence
    # about coverage and the cause is never named.
    put_in, unsupplied = js_supply.supply(tmp_path, tmp_path, "vitest", _never, 60.0)
    assert put_in is None
    assert "vitest is not installed" in unsupplied


def test_the_version_is_decided_from_the_manifest_text():
    # Pure, and the read is its caller's, which is how the rest of this harness is built.
    assert js_supply.version_in('{"name": "vitest", "version": "3.2.7"}') == ("3.2.7", "")


def test_every_unreadable_manifest_names_what_was_wrong_with_it():
    # The reason travels with the absence, the way it does in major_in. An empty string alone
    # would report success for a manifest nobody could read.
    assert js_supply.version_in("not json at all")[1] == \
        "its installed package.json is not valid JSON"
    assert js_supply.version_in('{"name": "vitest"}')[1] == \
        "its installed package.json declares no version"
    assert js_supply.version_in("[]")[1] == \
        "its installed package.json declares no version"
    assert "not written as text" in js_supply.version_in('{"version": 3}')[1]
    assert all(js_supply.version_in(text)[0] == "" for text in
               ("not json", '{"name": "vitest"}', "[]", '{"version": 3}'))


def test_a_scoped_package_is_read_at_its_own_path(tmp_path):
    # A scoped name is a directory inside a directory, and it begins with the same character
    # that separates a name from its version spec.
    package = tmp_path / "node_modules" / "@vitest" / "coverage-v8"
    package.mkdir(parents=True)
    (package / "package.json").write_text('{"version": "3.2.7"}')
    text = js_supply.file_text(package / "package.json")
    assert text is not None and js_supply.version_in(text) == ("3.2.7", "")


def test_a_provider_already_installed_is_left_alone(tmp_path):
    # Installing over it would replace a provider the project chose with one this harness
    # picked, and the version that produced the number would stop being the version named.
    package = tmp_path / "node_modules" / "@vitest" / "coverage-v8"
    package.mkdir(parents=True)
    (package / "package.json").write_text('{"version": "2.0.0"}')
    assert js_supply.supply(tmp_path, tmp_path, "vitest", _never, 60.0) == (None, "")


# --- the installed version, read from the target's own node_modules -----------

def test_installed_major_reads_the_copy_the_suite_will_load(tmp_path):
    package = tmp_path / "node_modules" / "jest"
    package.mkdir(parents=True)
    (package / "package.json").write_text(json.dumps({"version": "29.7.0"}))
    assert js_supply.installed_major(tmp_path, tmp_path, "jest") == (29, "")


def test_a_package_installed_above_the_suite_is_still_the_one_it_loads(tmp_path):
    """node resolves a name by walking up from the importing file, and so does this:
    styled-components' jest is in `packages/styled-components/node_modules` and its row said
    "jest's installed package.json could not be read"."""
    inner = tmp_path / "packages" / "one"
    inner.mkdir(parents=True)
    package = tmp_path / "node_modules" / "jest"
    package.mkdir(parents=True)
    (package / "package.json").write_text(json.dumps({"version": "30.1.0"}))
    assert js_supply.installed_major(tmp_path, inner, "jest") == (30, "")


def test_installed_major_is_unknown_with_a_reason_when_it_cannot_be_read(tmp_path):
    """Unknown is its own answer. A caller's guard read `major is not None and major < 30`,
    so a version nobody could read PROCEEDED to drive a flag that may not exist."""
    major, why = js_supply.installed_major(tmp_path, tmp_path, "jest")
    assert major is None and "could not be read" in why
    package = tmp_path / "node_modules" / "jest"
    package.mkdir(parents=True)
    (package / "package.json").write_text("{not json")
    major, why = js_supply.installed_major(tmp_path, tmp_path, "jest")
    assert major is None and "valid JSON" in why


# --- the tool is installed where npm can install it ----------------------------------------
#
# `npm install --no-save <spec>` in the project itself asks npm to reconcile somebody else's
# dependency tree, and npm will not: a pnpm layout crashes its arborist and a yarn `patch:`
# dependency is a protocol it refuses outright. Both reproduced 2026-11-11.

def test_the_supply_directory_has_a_manifest_of_its_own(tmp_path):
    # The manifest is the whole point: with one, npm installs into this directory; without
    # one, npm walks up looking for a project and finds the audited repository.
    prefix = js_supply._make_supply_dir(tmp_path)
    assert prefix == tmp_path / "node_modules" / js_supply.SUPPLY_DIR
    assert json.loads((prefix / "package.json").read_text())["private"] is True


def test_the_provider_is_linked_from_inside_the_projects_node_modules(tmp_path):
    # Node resolves an imported name by walking up from the importing file's real path, so
    # the link has to live under the project's node_modules for the project's vitest to be on
    # that walk, and point inside this harness's directory for the provider's own
    # dependencies to be. A link to a provider outside the repository raises
    # ERR_MODULE_NOT_FOUND (measured 2026-11-11).
    (tmp_path / "node_modules" / js_supply.SUPPLY_DIR / "node_modules" / "@vitest"
     / "coverage-v8").mkdir(parents=True)
    assert js_supply._link_into(tmp_path / "node_modules", tmp_path,
                                "@vitest/coverage-v8") == ""
    link = tmp_path / "node_modules" / "@vitest" / "coverage-v8"
    assert link.is_symlink() and not os.path.isabs(os.readlink(link))
    assert link.resolve() == (tmp_path / "node_modules" / js_supply.SUPPLY_DIR
                              / "node_modules" / "@vitest" / "coverage-v8").resolve()


def test_a_link_left_by_an_earlier_run_is_replaced(tmp_path):
    (tmp_path / "node_modules" / js_supply.SUPPLY_DIR / "node_modules" / "c8").mkdir(parents=True)
    (tmp_path / "node_modules").mkdir(exist_ok=True)
    (tmp_path / "node_modules" / "c8").symlink_to(tmp_path / "gone")
    assert js_supply._link_into(tmp_path / "node_modules", tmp_path, "c8") == ""
    assert (tmp_path / "node_modules" / "c8").resolve().is_dir()


# --- the jest sequencer --------------------------------------------------------------------
#
# NOTHING ON JEST'S COMMAND LINE SHUFFLES ITS FILE ORDER. Measured 2026-11-11 on jest 26, 27,
# 28, 29 and 30: five single-test files ran in the same order under `--seed=1`, `--seed=2` and
# `--seed=3`, and 26, 27 and 28 exit on `--randomize` with "Unrecognized option". So L1.20
# asked jest five times for the same order, and the panel's two jest rows were scored on it.

def test_the_sequencer_is_written_where_jest_can_load_it(tmp_path):
    where = js_supply.sequencer(tmp_path)
    assert where == (tmp_path / "node_modules" / js_supply.SUPPLY_DIR
                     / "slop-audit-sequencer.cjs")
    assert where.is_file()


def test_the_sequencer_is_commonjs_and_exports_the_four_methods_jest_calls(tmp_path):
    # jest requires the module and calls sort, shard, allFailedTests and cacheResults on what
    # it gets. Written out rather than inherited from @jest/test-sequencer, which would be
    # another package to install and another version to match the project's.
    source = js_supply.sequencer(tmp_path).read_text()
    assert "module.exports" in source
    for method in ("sort(", "shard(", "allFailedTests(", "cacheResults("):
        assert method in source
    assert js_supply.SEED_VARIABLE in source


def test_the_sequencer_reads_its_seed_from_the_environment(tmp_path):
    # `--testSequencer` takes a path and jest passes it no arguments of ours, so the seed has
    # to arrive another way or every run gets the same order and the measurement is void.
    assert "process.env" in js_supply.sequencer(tmp_path).read_text()


_NEEDS_NODE = pytest.mark.skipif(shutil.which("node") is None,
                                 reason="needs a real node to load the real sequencer")


def _order(where, seed: int, count: int) -> list[str]:
    """The order the real sequencer puts `count` test files in, under `seed`, read by running
    the real file under the real node. A fake sequencer here would assert the test author's
    JavaScript rather than the file jest is handed."""
    tests = json.dumps([{"path": f"/t/{number}.test.js"} for number in range(count)])
    done = subprocess.run(
        ["node", "-e", (f"const S=require({str(where)!r});"
                        f"console.log(JSON.stringify(new S().sort({tests}).map(t=>t.path)))")],
        capture_output=True, text=True, timeout=60, check=False,
        env={**os.environ, js_supply.SEED_VARIABLE: str(seed)})
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@_NEEDS_NODE
def test_the_sequencer_really_reorders_and_keeps_every_file(tmp_path):
    where = js_supply.sequencer(tmp_path)
    first, second = _order(where, 1, 8), _order(where, 2, 8)
    assert sorted(first) == sorted(second)           # a shuffle loses no test file
    assert first != second                           # and two seeds are two orders
    assert first != sorted(first)                    # and neither is the order it was given


@_NEEDS_NODE
def test_one_seed_is_one_order(tmp_path):
    # The seed is what makes a failing run reproducible. Two runs at one seed that disagree
    # would make a determinism score unrepeatable by anyone reading the row.
    where = js_supply.sequencer(tmp_path)
    assert _order(where, 7, 12) == _order(where, 7, 12)


# --- the project's own dependencies, installed from the project's own lockfile --------------
#
# Eleven of the 75 TypeScript repositories reached the harness with nothing installed: the
# panel's driver runs one install at the repository root, and AdGuardHome keeps its JavaScript
# in `client/`, appsmith in `app/client/`, mattermost in `webapp/`. `pnpm install` at a root
# with no manifest creates an empty node_modules and exits 0, so the row then said the
# dependencies were missing while the suite failed for want of its runner.

def _ran(record: list, code: int, said: str):
    """A run that records what it was asked to do and answers with a fixed result. Handed in,
    so these assert which command the lockfile chose without a network."""
    def run(command, _seconds):
        record.append(command)
        return subprocess.CompletedProcess(command, code, said, "")
    return run


@pytest.mark.parametrize("lockfile,expected", [
    # pnpm carries one flag the others do not: pnpm 12 fails the install over a
    # dependency's own build script, and the pre-approval it asks for lives in the
    # project's manifest. See `_PNPM`.
    ("pnpm-lock.yaml", ["pnpm", "install", "--no-frozen-lockfile",
                        "--config.dangerouslyAllowAllBuilds=true"]),
    ("yarn.lock", ["yarn", "install"]),
    ("package-lock.json", ["npm", "ci"]),
    ("npm-shrinkwrap.json", ["npm", "ci"]),
])
def test_the_lockfile_the_project_ships_chooses_the_install(tmp_path, lockfile, expected):
    (tmp_path / lockfile).write_text("")
    (tmp_path / "node_modules" / "vitest").mkdir(parents=True)   # the install's result
    asked: list = []
    put_in, refused = js_supply.install_declared(tmp_path, _ran(asked, 0, ""), 60.0)
    assert asked == [expected]
    assert put_in == " ".join(expected) and refused == ""


def test_a_project_with_no_lockfile_is_installed_by_npm(tmp_path):
    (tmp_path / "node_modules" / "vitest").mkdir(parents=True)
    asked: list = []
    put_in, _refused = js_supply.install_declared(tmp_path, _ran(asked, 0, ""), 60.0)
    assert asked == [js_supply._LAST_RESORT] and put_in.startswith("npm install")


def test_a_lockfile_that_has_drifted_is_followed_by_one_last_resort(tmp_path):
    # `npm ci` refuses a lockfile out of step with the manifest, and the project's own
    # dependencies are still installable.
    (tmp_path / "package-lock.json").write_text("")
    asked: list = []
    put_in, refused = js_supply.install_declared(tmp_path, _ran(asked, 1, "EUSAGE"), 60.0)
    assert asked == [["npm", "ci"], js_supply._LAST_RESORT]
    assert put_in == "" and refused.count("exit 1") == 2 and "EUSAGE" in refused


def test_an_install_that_exits_clean_and_puts_nothing_there_is_not_an_install(tmp_path):
    # `pnpm install` at a root with no manifest exits 0 and creates an empty directory.
    (tmp_path / "pnpm-lock.yaml").write_text("")
    (tmp_path / "node_modules").mkdir()
    put_in, refused = js_supply.install_declared(tmp_path, _ran([], 0, "Done"), 60.0)
    assert put_in == "" and "exit 0" in refused


def test_a_directory_holding_something_is_installed_and_an_empty_one_is_not(tmp_path):
    assert js_supply.installed_anything(tmp_path) is False
    (tmp_path / "node_modules").mkdir()
    assert js_supply.installed_anything(tmp_path) is False
    (tmp_path / "node_modules" / "vitest").mkdir()
    assert js_supply.installed_anything(tmp_path) is True


def test_the_provider_is_resolved_against_the_directory_the_suite_runs_in(tmp_path):
    """AdGuardHome's whole JavaScript project is `client/`, and its row read "vitest is not
    installed" with 695 packages in `client/node_modules`, vitest among them. The version
    that decides which provider to install is the vitest a run THERE would load."""
    inner = tmp_path / "client"
    vitest = inner / "node_modules" / "vitest"
    vitest.mkdir(parents=True)
    (vitest / "package.json").write_text(json.dumps({"version": "5.1.0"}))
    assert js_supply.installed_at(tmp_path, inner, "vitest") == inner / "node_modules"
    assert js_supply.installed_at(tmp_path, tmp_path, "vitest") is None
    # And the provider goes INSIDE the node_modules that holds that vitest, because a
    # supplied package resolves its own imports from where it was installed and the
    # provider's own import is `vitest`. Installed at the repository root and linked into
    # `client/`, it raises "Cannot find package 'vitest' imported from
    # <repo>/node_modules/.slop-audit-coverage/..." - measured 2026-11-12, and it is what
    # AdGuardHome's row reported as no coverage at all beside five clean shuffled runs.
    (js_supply.supply_dir(inner) / "node_modules" / "@vitest"
     / "coverage-v8").mkdir(parents=True)
    (js_supply.supply_dir(inner) / "node_modules" / "@vitest" / "coverage-v8"
     / "package.json").write_text('{"version": "5.1.0"}')
    spec, unsupplied = js_supply.supply(tmp_path, inner, "vitest", _never, 60.0)
    assert unsupplied == "" and spec == "@vitest/coverage-v8@5.1.0"
    link = inner / "node_modules" / "@vitest" / "coverage-v8"
    assert link.is_symlink()
    # The link's real path stays under the suite's own node_modules, so walking up from it
    # reaches the vitest that will load it.
    assert link.resolve().is_relative_to(inner / "node_modules")


def test_a_root_install_does_not_answer_for_a_package_that_declares_its_own(tmp_path):
    """abhigyanpatwari/GitNexus carries three manifests: the root's, which the driver
    installed with `npm ci`, and `gitnexus/` and `gitnexus-web/`, which declare vitest and
    are not workspaces of it. A root node_modules therefore existed, the old question
    answered "installed", no install ran where the suites are, and the row read "vitest is
    not installed in gitnexus/node_modules or any node_modules above it" about a project
    that declares it."""
    (tmp_path / "node_modules" / "typescript").mkdir(parents=True)
    (tmp_path / "node_modules" / "typescript" / "package.json").write_text('{"version": "5"}')
    inner = tmp_path / "gitnexus"
    inner.mkdir()
    refusal = js_supply.uninstalled(tmp_path, [inner], ["vitest"],
                                    ["gitnexus/package.json"])
    assert "holds the runner it needs" in refusal
    assert "gitnexus/package.json" in refusal
    # And once its own vitest is there, nothing is owed.
    (inner / "node_modules" / "vitest").mkdir(parents=True)
    (inner / "node_modules" / "vitest" / "package.json").write_text('{"version": "2.0.0"}')
    assert js_supply.uninstalled(tmp_path, [inner], ["vitest"],
                                 ["gitnexus/package.json"]) == ""


def test_a_runner_that_is_not_a_program_is_asked_the_weaker_question(tmp_path):
    """node's own runner is a flag on the node binary, and a target with no runner is
    measured by wrapping whatever command it declares. Neither has a program to resolve, so
    for those the only question available is whether anything is installed at all."""
    (tmp_path / "node_modules" / "tsx").mkdir(parents=True)
    (tmp_path / "node_modules" / "tsx" / "package.json").write_text('{"version": "4"}')
    for runner in (None, "node --test"):
        assert js_supply.uninstalled(tmp_path, [tmp_path], [runner],
                                     ["the root package.json"]) == ""


def test_the_runner_list_is_required_and_matched_to_the_directories(tmp_path):
    """A caller that forgot the runners would be back to asking the weaker question and
    would get the same silence, so the two lists are zipped strictly."""
    import pytest as _pytest
    with _pytest.raises(ValueError):
        js_supply.uninstalled(tmp_path, [tmp_path, tmp_path / "a"], ["vitest"],
                              ["one", "two"])


def test_the_place_it_looked_is_a_path_a_reader_can_open(tmp_path):
    """remotion-dev/remotion's row read "vitest is not installed in convert/node_modules"
    about `packages/convert`, and that repository has no `convert` at its root. The message
    printed a basename, so it named a directory that does not exist and cost a diagnosis on
    2026-11-12. Relative to the checkout, because an absolute path names a temporary folder
    that will not exist by the time the row is read."""
    inner = tmp_path / "packages" / "convert"
    inner.mkdir(parents=True)
    assert js_supply.where_it_looked(tmp_path, inner) == "packages/convert/node_modules"
    assert js_supply.where_it_looked(tmp_path, tmp_path) == "./node_modules"
    # A directory outside the checkout has no path relative to it, and the absolute one is
    # then the only honest name for it.
    assert js_supply.where_it_looked(tmp_path, Path("/elsewhere")) == "/elsewhere/node_modules"


def test_a_manifest_that_parses_to_something_other_than_an_object_names_no_manager():
    """The fourth absence `manager_named` answers, and the one its suppression comment used
    to describe wrongly.

    The comment read the caught `AttributeError` as the unparseable manifest. Text that is
    not JSON raises `JSONDecodeError`, so the `AttributeError` can only come from `.get`
    after `json.loads` has succeeded and handed back a number, a string or a list. Both
    exceptions are asserted here, by the path that raises each, because a reader auditing
    that suppression has to be able to tell which case it covers."""
    assert json.loads("5") == 5
    with pytest.raises(AttributeError):
        json.loads("5").get("packageManager")
    with pytest.raises(json.JSONDecodeError):
        json.loads("{not json")

    for parses_but_is_not_an_object in ("5", '"pnpm"', "[1, 2]", "null", "true"):
        assert js_supply.manager_named(parses_but_is_not_an_object) == ""
    assert js_supply.manager_named("{not json") == ""
    assert js_supply.manager_named('{"packageManager": 7}') == ""
    assert js_supply.manager_named("{}") == ""


def test_a_manifest_that_names_a_manager_still_answers_with_its_name():
    """Asserted beside the absences so that widening the catch cannot quietly swallow the
    one input the function exists for."""
    assert js_supply.manager_named('{"packageManager": "pnpm@9.1.0"}') == "pnpm"
    assert js_supply.manager_named('{"packageManager": " yarn@4.2.2 "}') == "yarn"
