"""Where a repository declares a suite, which runner each place will use, and how each
runner this harness can drive is asked for a shuffled order.

Moved here with the code on 2026-11-11, when `js_trace` grew past this package's own
god-file gate. Every test in this file is a pure function of plain values or a real function
of a real filesystem, which is what the module's shape is for: deciding what to measure
touches nothing, so none of it needs a suite to run or a runner to be installed.

Each odd-looking input is a real repository. styled-components' root test script is
`pnpm --filter styled-components test`; socket.io carries twelve packages and nine example
applications; AdGuardHome, appsmith and mattermost carry no package.json at the root at all.
"""

import json
import shutil

import pytest
from l1_analyzer import js_supply, js_targets, js_trace, node_version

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
    """Why none of these targets can run, in the words the row would carry. The runner each
    one will use goes in beside its directory, because what has to be reachable is the
    program that runner is, not merely some node_modules."""
    return js_supply.uninstalled(repo, [one["directory"] for one in targets],
                                 [one["runner"] for one in targets],
                                 [one["found"] for one in targets])


def _measured(covered: int, total: int, lines: tuple[int, int] | None) -> js_trace.Measured:
    """One package's finished run. Every field named at every call site."""
    return {"ok": True, "branches": {"covered": covered, "total": total, "pct": 0.0},
            "lines": lines, "returncode": 0, "how": "vitest v8 coverage", "said": ""}


def _target(directory) -> js_targets.Target:
    """One target this harness would measure, as the budget rule receives it."""
    return {"directory": directory, "runner": "vitest", "test_command": "vitest run",
            "found": f"{directory.name}/package.json"}


def test_an_uninstalled_project_is_named_by_the_suite_that_cannot_run(tmp_path):
    _write_pkg(tmp_path, {"test": "vitest run"}, {"vitest": "^2.0.0"})
    targets = js_targets._targets(tmp_path, js_targets._package_json(tmp_path),
                                ["package.json"], "", "", [])
    assert "holds the runner it needs" in _no_modules(tmp_path, targets)
    # EXISTING IS NOT INSTALLED: `pnpm install` with no manifest to read leaves an empty one
    # behind and exits 0, which is what AdGuardHome's row was measured against.
    (tmp_path / "node_modules").mkdir()
    assert "holds the runner it needs" in _no_modules(tmp_path, targets)
    # A DIRECTORY IS NOT AN INSTALLED PACKAGE. node resolves a name by reading the
    # package.json inside it, so the installed runner is written the way an install writes
    # it. This mattered on abhigyanpatwari/GitNexus, whose root node_modules held plenty and
    # not the vitest its two packages declare.
    (tmp_path / "node_modules" / "vitest").mkdir()
    assert "holds the runner it needs" in _no_modules(tmp_path, targets)
    (tmp_path / "node_modules" / "vitest" / "package.json").write_text('{"version": "2.0.0"}')
    assert _no_modules(tmp_path, targets) == ""


def test_the_node_modules_asked_about_is_the_suites_own(tmp_path):
    """AdGuardHome keeps its JavaScript in `client/`, appsmith in `app/client/`, mattermost
    in `webapp/`, and the install that matters happens there. Six panel rows read
    "dependencies not installed (node_modules missing)" about repositories whose
    dependencies were installed, two directories down from where this looked."""
    _manifest(tmp_path / "client" / "package.json", {"test": "vitest run"},
              {"vitest": "^2.0.0"})
    (tmp_path / "client" / "node_modules" / "vitest").mkdir(parents=True)
    (tmp_path / "client" / "node_modules" / "vitest" / "package.json").write_text(
        '{"version": "2.0.0"}')
    refusal = _no_modules(tmp_path, js_targets._targets(
        tmp_path, {}, ["client"], "", "", js_targets._other_manifests(tmp_path)))
    assert refusal == ""


def test_the_projects_own_programs_come_first_on_the_path(tmp_path):
    # reactive-resume's test script is `turbo run test`, and turbo exists only in its
    # node_modules/.bin. npx used to put that directory on PATH; calling the installed c8 by
    # its own path does not, and c8 exits 0 when the command it was asked to wrap is not
    # there, so the row read "coverage produced no data (exit 0)" (measured 2026-11-11).
    inside = tmp_path / "packages" / "schema"
    assert js_supply.bin_paths(tmp_path, inside) == [
        inside / "node_modules" / ".bin",
        tmp_path / "packages" / "node_modules" / ".bin",
        tmp_path / "node_modules" / ".bin",
    ]
    assert js_supply.bin_paths(tmp_path, tmp_path) == [tmp_path / "node_modules" / ".bin"]


def test_vitest_is_driven_with_its_own_shuffle_and_a_seed_per_run():
    assert js_targets.RUNNERS["vitest"](3, None, None) == [
        "npx", "--no-install", "vitest", "run", "--sequence.shuffle", "--sequence.seed=3"]


def test_jest_is_driven_with_the_sequencer_this_harness_wrote(tmp_path):
    # `--seed` alone shuffles nothing, so the sequencer is what makes the run shuffled at all.
    command = js_targets.RUNNERS["jest"](3, tmp_path / "sequencer.cjs", 30)
    assert f"--testSequencer={tmp_path / 'sequencer.cjs'}" in command
    assert "--seed=3" in command and "--randomize" in command


def test_jest_before_29_is_driven_without_the_flag_it_would_exit_on(tmp_path):
    # 26, 27 and 28 exit with "Unrecognized option \"randomize\"", which would be counted as
    # a suite that did not run.
    command = js_targets.RUNNERS["jest"](1, tmp_path / "sequencer.cjs", 28)
    assert "--randomize" not in command
    assert f"--testSequencer={tmp_path / 'sequencer.cjs'}" in command


def test_a_demonstration_of_the_project_is_not_the_project(tmp_path):
    """socket.io carries twelve packages and nine example applications, and the nine were
    nine of the seventeen targets this harness chose: a React Native example's jest was the
    runner it named for a project whose own packages all run mocha. chrome-devtools-mcp
    vendors the whole of devtools-frontend under `third_party`."""
    _manifest(tmp_path / "packages" / "core" / "package.json", {"test": "mocha"}, {})
    for elsewhere in ("examples", "third_party", "website", "docs", "fixtures", "benchmark"):
        _manifest(tmp_path / elsewhere / "app" / "package.json", {"test": "jest"}, {})
    found = js_targets._manifest_paths(tmp_path)
    assert [path.parent.name for path in found] == ["core"]


def test_package_json_is_none_when_absent_or_malformed(tmp_path):
    assert js_targets._package_json(tmp_path) is None
    (tmp_path / "package.json").write_text("{not json")
    assert js_targets._package_json(tmp_path) is None


def test_package_json_reads_a_real_file(tmp_path):
    _write_pkg(tmp_path, {"test": "vitest run"}, {"vitest": "^2.0.0"})
    assert js_targets._package_json(tmp_path)["scripts"]["test"] == "vitest run"


def test_the_other_manifests_in_the_tree_are_found(tmp_path):
    _manifest(tmp_path / "package.json", {}, {})
    _manifest(tmp_path / "apps" / "web" / "package.json", {"test": "vitest run"}, {})
    _manifest(tmp_path / "packages" / "schema" / "package.json", {"test": "jest"}, {})
    found = js_targets._manifest_paths(tmp_path)
    # Path order, so a monorepo's packages are measured in the same order on every machine.
    assert [path.parent.name for path in found] == ["web", "schema"]
    assert tmp_path / "package.json" not in found          # the root is the caller's own


def test_an_installed_dependencys_manifest_is_not_the_projects(tmp_path):
    # node_modules holds thousands of manifests and none of them is this project's package.
    _manifest(tmp_path / "package.json", {}, {})
    _manifest(tmp_path / "node_modules" / "vitest" / "package.json", {"test": "x"}, {})
    _manifest(tmp_path / "dist" / "web" / "package.json", {"test": "x"}, {})
    assert js_targets._manifest_paths(tmp_path) == []


def test_a_manifest_too_deep_to_be_a_workspace_package_is_not_read(tmp_path):
    # `apps/*` and `packages/*` is what the monorepos themselves declare; a manifest three
    # levels down is a fixture or an example, and running its suite is not measuring the
    # project.
    _manifest(tmp_path / "package.json", {}, {})
    _manifest(tmp_path / "packages" / "web" / "fixtures" / "package.json", {"test": "x"}, {})
    assert js_targets._manifest_paths(tmp_path) == []


@pytest.mark.parametrize("names,expected", [
    (["vitest.config.ts", "package.json"], ("vitest", "vitest.config.ts")),
    (["jest.config.js"], ("jest", "jest.config.js")),
    (["vitest.workspace.ts"], ("vitest", "vitest.workspace.ts")),
    (["package.json", "README.md"], ("", "")),
    # The name has to be the whole stem: a project's own `vitest.config.helpers.ts` is read
    # BY the config, and `vitesse.config.ts` is another tool entirely.
    (["vitesse.config.ts"], ("", "")),
])
def test_a_config_file_names_the_runner_that_reads_it(names, expected):
    assert js_targets.config_runner(names, js_targets._TEST_CONFIGS) == expected


def test_the_root_script_is_asked_first(tmp_path):
    pkg = {"scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "^2.0.0"}}
    targets = js_targets._targets(tmp_path, pkg, ["vitest.config.ts"], "", "", [])
    assert len(targets) == 1
    assert targets[0]["directory"] == tmp_path and targets[0]["runner"] == "vitest"
    assert targets[0]["test_command"] == "vitest run"
    assert targets[0]["found"] == "the root package.json"


def test_a_root_config_declares_the_suite_when_no_script_does(tmp_path):
    # koala73/worldmonitor carries vitest, three vitest config files and no test script. The
    # suite is declared to the runner; `scripts.test` is a convenience nobody wrote.
    pkg = {"scripts": {}, "devDependencies": {"vitest": "^3.0.0"}}
    targets = js_targets._targets(tmp_path, pkg, ["vitest.config.mts", "package.json"],
                                "", "", [])
    assert len(targets) == 1
    assert targets[0]["runner"] == "vitest" and targets[0]["test_command"] is None
    assert targets[0]["found"] == "vitest.config.mts"


def test_the_packages_of_a_monorepo_are_each_a_target(tmp_path):
    root = {"scripts": {}, "devDependencies": {}}
    others = [
        _package(tmp_path / "apps" / "web" / "package.json",
                 {"scripts": {"test": "vitest run"},
                  "devDependencies": {"vitest": "^2.0.0"}}),
        _package(tmp_path / "packages" / "schema" / "package.json",
                 {"scripts": {"test": "jest"}, "devDependencies": {"jest": "^30.0.0"}}),
        _package(tmp_path / "packages" / "config" / "package.json",
                 {"scripts": {"build": "tsc"}, "devDependencies": {}}),
    ]
    targets = js_targets._targets(tmp_path, root, ["package.json"], "", "", others)
    assert [one["found"] for one in targets] == ["apps/web/package.json",
                                                 "packages/schema/package.json"]
    assert [one["runner"] for one in targets] == ["vitest", "jest"]
    assert targets[0]["directory"] == tmp_path / "apps" / "web"


def test_a_build_config_is_the_last_question_asked(tmp_path):
    # vitest reads vite.config.ts too, but that file is there to build the project, so it is
    # weaker evidence than a package that declares its own suite.
    pkg = {"scripts": {}, "devDependencies": {"vitest": "^2.0.0"}}
    inside = [_package(tmp_path / "packages" / "one" / "package.json",
                       {"scripts": {"test": "vitest run"}, "devDependencies": {}})]
    assert js_targets._targets(tmp_path, pkg, ["vite.config.ts"], "", "", inside)[0]["found"] == \
        "packages/one/package.json"
    assert js_targets._targets(tmp_path, pkg, ["vite.config.ts"], "", "", [])[0]["found"] == \
        "vite.config.ts"


def test_a_build_config_without_a_runner_declares_nothing(tmp_path):
    # Every Vite project has this file. On its own it says the project is built with Vite,
    # which is not a claim about tests.
    pkg = {"scripts": {}, "devDependencies": {"vite": "^5.0.0"}}
    assert js_targets._targets(tmp_path, pkg, ["vite.config.ts"], "", "", []) == []


def test_a_project_that_declares_no_tests_anywhere_yields_no_target(tmp_path):
    # appwrite: two prettier scripts at the root, PHP packages under packages/, and one
    # workspace package whose test command is playwright. Reported as a finding about the
    # project, after all four questions, rather than as the root manifest's silence.
    pkg = {"scripts": {"lint:compose": "prettier --check docker-compose.yml"},
           "devDependencies": {"prettier": "^3.9.0"}}
    assert js_targets._targets(tmp_path, pkg,
                               ["package.json", "composer.json"], "", "", []) == []


def test_a_declared_runner_beats_one_that_is_merely_installed():
    """A package that declares mocha runs mocha, whatever else the monorepo installed at its
    root. A vitest config lying beside it is a different matter: that is a suite somebody
    wrote, and since neither mocha nor playwright can be shuffled, driving it is the
    difference between a measurement and a refusal."""
    pkg = {"devDependencies": {"mocha": "^10.0.0"}, "scripts": {"test": "mocha"}}
    assert js_targets.runner_of(pkg, ["package.json"], "vitest", "") == "mocha"
    assert js_targets.runner_of(pkg, ["vitest.config.ts"], "vitest", "") == "vitest"


def test_a_config_beside_the_manifest_names_the_runner_when_the_manifest_does_not():
    # supabase and immich declare no root test script at all and keep a vitest config in each
    # app. The file is the declaration.
    assert js_targets.runner_of({}, ["vitest.config.ts"], "", "") == "vitest"


def test_the_installed_runner_is_the_last_question_asked():
    # Weakest evidence, because a root node_modules holds every runner any package in the
    # tree asked for. It is still evidence: it is the program the project's own test command
    # would resolve.
    assert js_targets.runner_of({}, ["package.json"], "jest", "") == "jest"
    assert js_targets.runner_of({}, ["package.json"], "", "") is None


def test_the_installed_runner_is_read_from_the_directories_a_run_would_search(tmp_path):
    # node_modules/.bin is the question npx asks and the directory every package manager puts
    # in front of PATH, so a program there is a program the test command could call.
    inside = tmp_path / "packages" / "schema"
    inside.mkdir(parents=True)
    assert js_targets._installed_runner(tmp_path, inside) == ""
    (tmp_path / "node_modules" / ".bin").mkdir(parents=True)
    (tmp_path / "node_modules" / ".bin" / "vitest").write_text("#!/bin/sh\n")
    assert js_targets._installed_runner(tmp_path, inside) == "vitest"


def test_determinism_keeps_reading_down_the_tree_until_it_finds_a_runner_it_can_shuffle(tmp_path):
    """THE CAUSE OF 36 ROWS. The root declares a test script that delegates to a package, so
    the first question answered and the answer carried no runner. Nothing looked further."""
    root = {"scripts": {"test": "pnpm --filter web test"}, "devDependencies": {}}
    others = [_package(tmp_path / "apps" / "web" / "package.json",
                       {"scripts": {"test": "vitest run"},
                        "devDependencies": {"vitest": "^2.0.0"}})]
    target, looked = js_targets._drivable(tmp_path, root, ["package.json"], "", "", others)
    assert target is not None
    assert target["runner"] == "vitest" and target["found"] == "apps/web/package.json"
    # And it says it read the root first, so the refusal can name everywhere it looked.
    assert [one["found"] for one in looked] == ["the root package.json",
                                               "apps/web/package.json"]


@pytest.mark.parametrize("script", ["", "   ", "echo \"Error: no test specified\" && exit 1"])
def test_test_command_is_none_for_no_real_script(script):
    # missing, empty, or the npm init placeholder that only prints an error.
    assert js_targets._test_command({"scripts": {"test": script}}) is None


def test_test_command_returns_the_project_script():
    assert js_targets._test_command({"scripts": {"test": "vitest run"}}) == "vitest run"


@pytest.mark.parametrize("pkg,expected", [
    ({"devDependencies": {"vitest": "^2.0.0"}, "scripts": {}}, "vitest"),
    ({"devDependencies": {"jest": "^30.0.0"}, "scripts": {}}, "jest"),
    ({"devDependencies": {}, "scripts": {"test": "vitest run"}}, "vitest"),
    ({"devDependencies": {"mocha": "^10.0.0"}, "scripts": {}}, "mocha"),
    ({"devDependencies": {}, "scripts": {"test": "echo hi"}}, None),
])
def test_detect_runner_reads_deps_and_script(pkg, expected):
    assert js_targets._detect_runner(pkg, "") == expected


def test_detect_runner_prefers_a_drivable_runner_over_an_undrivable_one():
    # A project carrying both must be driven by the one whose order can be shuffled.
    pkg = {"devDependencies": {"mocha": "^10.0.0", "vitest": "^2.0.0"}, "scripts": {}}
    assert js_targets._detect_runner(pkg, "") == "vitest"


def test_an_unreadable_directory_is_not_an_empty_one(tmp_path):
    # Returning [] would report a project with no runner config, which is a finding, for a
    # directory nobody could read, which is not.
    assert js_targets._names_in(tmp_path / "absent") is None
    assert js_targets._names_in(tmp_path) == []


def test_a_test_script_that_only_calls_npm_again_is_followed():
    """socket.io's packages write `test` as `npm run compile && npm run test:default`, and
    the mocha is in `test:default`. Twelve of its packages were reported as running no
    recognized runner."""
    pkg = {"scripts": {"test": "npm run compile && npm run test:default",
                       "test:default": "mocha --bail --exit", "compile": "tsc"}}
    assert js_targets._detect_runner(pkg, "") == "mocha"


def test_a_test_script_the_test_command_never_calls_is_not_read():
    """tiptap's suite is `vp test`, and its `test:release-scripts` runs `node --test` over
    three files in `.github`. Reading every test-named script named node's runner and turned
    a measured row into a refusal."""
    pkg = {"scripts": {"test": "vp run -r build && vp run test:unit",
                       "test:unit": "vp test",
                       "test:release-scripts": "node --test .github/scripts/*.test.mjs"},
           "devDependencies": {}}
    assert js_targets._detect_runner(pkg, "") is None
    # And the vitest its node_modules holds is then what the target is driven as.
    assert js_targets.runner_of(pkg, ["package.json"], "vitest", "") == "vitest"


def test_a_runner_this_harness_can_drive_is_asked_for_from_every_source_first():
    """appwrite's console declares `test = playwright test` and keeps a vitest it installed
    but never calls. Among the runners it cannot drive, what the project declares wins over
    what is merely installed: the declared suite is the suite."""
    pkg = {"scripts": {"test": "playwright test"}, "devDependencies": {}}
    assert js_targets.runner_of(pkg, ["package.json"], "vitest", "") == "playwright"
    assert js_targets.runner_of(pkg, ["vitest.config.ts"], "", "") == "vitest"


def test_a_suite_declared_under_another_script_name_is_still_a_suite():
    """tabby declares `test:unit` and `test:ssh-term` and no `test`, and was reported as a
    repository that declares no tests at all."""
    pkg = {"scripts": {"test:unit": "node --test tabby-terminal/test/*.test.ts"},
           "devDependencies": {}}
    assert js_targets._test_command(pkg) == "node --test tabby-terminal/test/*.test.ts"
    assert js_targets.test_script_in(pkg)[1] == "test:unit"


def test_the_script_that_ran_is_named_when_it_is_not_the_test_script(tmp_path):
    # A row reading "the root package.json" while `test:unit` is what ran tells its reader
    # the project's main test command was measured when another one was.
    pkg = {"scripts": {"test:unit": "vitest run"}, "devDependencies": {"vitest": "^2.0.0"}}
    target = js_targets._targets(tmp_path, pkg, ["package.json"], "", "", [])[0]
    assert target["found"] == "the root package.json (scripts.test:unit)"


def test_a_project_with_no_dependencies_needs_no_install(tmp_path):
    """`npm ci` in such a project exits 0 and creates no node_modules, which looks exactly
    like a failed install. Refusing it would be a finding about this harness."""
    _manifest(tmp_path / "package.json", {"test": "node --test"}, {})
    assert js_targets.declares_dependencies(tmp_path) is False
    _manifest(tmp_path / "package.json", {"test": "vitest"}, {"vitest": "^2.0.0"})
    assert js_targets.declares_dependencies(tmp_path) is True


@pytest.mark.parametrize("script,runner", [
    # tabby, which was reported as declaring no recognized runner.
    ('node --import ./scripts/test-register.mjs --test "tabby-{terminal}/test/*.test.ts"',
     js_targets.NODE_RUNNER),
    ("node --test", js_targets.NODE_RUNNER),
    ("node --test --test-concurrency=1 test/**/*.test.ts", js_targets.NODE_RUNNER),
    # A script this harness cannot see into: node's runner may be in there and nothing on
    # the command line says so, so the refusal quotes the command instead of guessing.
    ("node scripts/test.mjs", None),
    ("npm run build && node scripts/test.js", None),
])
def test_nodes_own_runner_is_a_flag_rather_than_a_program(script, runner):
    assert js_targets._detect_runner({"scripts": {"test": script}}, "") == runner


def test_the_command_the_project_wrote_beats_a_config_lying_beside_it():
    """A project whose test command starts node's own runner runs node's runner, whatever
    else is in the directory. earendil-works/pi writes
    `node --import ./src/source.ts --test ...` and keeps a vitest too."""
    pkg = {"scripts": {"test": "node --import ./src/source.ts --test test/*.test.ts"}}
    assert js_targets.runner_of(pkg, ["vitest.config.ts"], "vitest", "") == js_targets.NODE_RUNNER


# --- A runner named in a file the test command runs -------------------------


def test_a_test_command_that_runs_a_script_names_its_runner_in_the_script(tmp_path):
    """siyuan's test command is `node scripts/test.mjs`, and that file spawns
    `node --import tsx --experimental-test-module-mocks --test` over four globs. Read in the
    manifest alone it declares no runner this harness can shuffle, and its row said so about
    a project running node's own test runner (2026-11-12)."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "test.mjs").write_text(
        'import {spawnSync} from "node:child_process";\n'
        'spawnSync(process.execPath, ["--import", "tsx", "--test", "src/**/*.test.ts"]);\n')
    pkg: js_targets.Manifest = {"scripts": {"test": "node scripts/test.mjs"},
                                "devDependencies": {}}
    called = js_targets.called_text(tmp_path, pkg)
    assert "--test" in called
    assert js_targets.runner_of(pkg, ["package.json"], "", called) == js_targets.NODE_RUNNER
    assert js_targets._detect_runner(pkg, called) == js_targets.NODE_RUNNER
    # And the manifest on its own still says nothing, so the file is what changed the answer.
    assert js_targets.runner_of(pkg, ["package.json"], "", "") is None


def test_a_script_this_harness_cannot_open_names_nothing(tmp_path):
    """An absence is the same answer as a file that names no runner: this text is evidence
    FOR a runner, never against one."""
    pkg: js_targets.Manifest = {"scripts": {"test": "node scripts/gone.mjs"},
                                "devDependencies": {}}
    assert js_targets.called_text(tmp_path, pkg) == ""
    assert js_targets.runner_of(pkg, ["package.json"], "", "") is None


def test_a_glob_of_test_files_is_not_a_script_to_open(tmp_path):
    """`node --test "src/**/*.test.ts"` names its runner already and the glob is not a file.
    Reading it would be a read per test file in the repository."""
    pkg: js_targets.Manifest = {"scripts": {"test": 'node --test "src/**/*.test.ts"'},
                                "devDependencies": {}}
    assert js_targets.called_text(tmp_path, pkg) == ""
    assert js_targets.runner_of(pkg, ["package.json"], "", "") == js_targets.NODE_RUNNER


def test_a_script_that_merely_mentions_a_runner_does_not_rename_the_project(tmp_path):
    """The called text is searched for node's own runner and for nothing else. A script's
    text mentions far more than it runs, and one `require("jest")` in it would otherwise
    rename the runner of a project that has never installed jest."""
    (tmp_path / "run.mjs").write_text('// jest and vitest were considered and rejected\n')
    pkg: js_targets.Manifest = {"scripts": {"test": "node run.mjs"},
                                "devDependencies": {"mocha": "^10.0.0"}}
    called = js_targets.called_text(tmp_path, pkg)
    assert "jest" in called
    assert js_targets.runner_of(pkg, ["package.json"], "", called) == "mocha"


def test_a_wrapper_that_spawns_another_runner_is_not_nodes_own(tmp_path):
    """The flag has to be reached from a node binary within one statement. A wrapper that
    spawns playwright with a `--test-dir` of its own names playwright, which this harness
    cannot shuffle, and saying node's runner would promise a shuffle that never happened."""
    (tmp_path / "run.mjs").write_text(
        'import {spawnSync} from "node:child_process";\n'
        'spawnSync("playwright", ["test", "--test-dir", "e2e"]);\n')
    pkg: js_targets.Manifest = {"scripts": {"test": "node run.mjs"},
                                "devDependencies": {"playwright": "^1.0.0"}}
    called = js_targets.called_text(tmp_path, pkg)
    assert "--test-dir" in called
    assert js_targets.runner_of(pkg, ["package.json"], "", called) == "playwright"


def test_a_script_outside_the_directory_is_not_opened(tmp_path):
    """The path comes out of a stranger's manifest. A command written
    `node ../outside.mjs` would otherwise have this harness open a file on the auditor's
    machine, and the only question asked of that file is whether it says `--test`."""
    (tmp_path.parent / "outside.mjs").write_text('spawnSync(process.execPath, ["--test"])\n')
    inside = tmp_path / "pkg"
    inside.mkdir()
    pkg: js_targets.Manifest = {"scripts": {"test": "node ../outside.mjs"},
                                "devDependencies": {}}
    assert js_targets.called_text(inside, pkg) == ""
