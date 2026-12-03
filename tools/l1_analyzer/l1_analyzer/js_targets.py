"""Where a JavaScript repository declares a suite, which runner will run it, and how that
runner is driven into a shuffled order.

A REPOSITORY IS A TREE OF MANIFESTS, not one manifest, and until 2026-11-11 the harness asked
the root package.json three questions and published its answers as the repository's. 58 of the
75 TypeScript rows of the Paper A panel were refused by those three answers: 22 said "no test
command in package.json (scripts.test)" about repositories whose suites are in `apps/` and
`packages/`, or in `client/` under no root manifest at all, and 36 said "detected no
recognized test runner" about repositories running vitest or jest in a package the root script
delegates to.

So there are three readings here and they are kept apart. `_declared` says WHERE a suite is
declared, in groups, strongest evidence first. `runner_of` says WHICH runner one of those
places will use, from its own manifest, the config beside it and what is installed near it.
`RUNNERS` says HOW each runner this harness can drive is asked for a shuffled order.

Split out of `js_trace` on 2026-11-11, when the second of those readings grew past what the
file could hold under this package's own god-file gate. The seam is the one the code already
had: this module decides what to measure and never runs anything, which is why nearly all of
it is pure and assertable on plain values, and `js_trace` runs it and reads what came back.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import TypedDict

from l1_analyzer import js_supply
from l1_analyzer.boundary import boundary

_NO_TEST_SCRIPT = "no test specified"


# The package manifest this module reads. It was written `dict`, the least precise mapping
# the language has, with a string key.
class Manifest(TypedDict, total=False):
    """The project manifest this module reads, holding only the fields it asks for.

    `total=False` because a real manifest carries dozens of fields and this reads four: the
    scripts table, the two dependency tables, and the engines table that says which node the
    project supports. Declaring the whole file would be a claim about somebody else's
    project."""

    scripts: dict[str, str]
    dependencies: dict[str, str]
    devDependencies: dict[str, str]
    # The runtimes the project says it supports. Read for `engines.node`, which is the
    # version pin npm itself enforces and the only one most projects write.
    engines: dict[str, str]


def _declares(pkg: Manifest, table: tuple[str, ...] | dict[str, _Drive]) -> str:
    """The runner from `table` this manifest names, in its dependencies or in any of its
    test scripts, and nothing when it names none.

    The text it reads is the test command AND THE SCRIPTS THAT COMMAND CALLS, because a test
    script often only calls npm again: socket.io's packages write `test` as
    `npm run compile && npm run test:default` and the mocha is in `test:default`, so twelve
    of its packages were reported as running no recognized runner.

    Only the scripts it calls. Reading every test-named script made tiptap's
    `test:release-scripts`, which runs `node --test` over three files in `.github`, the
    answer about a project whose suite is vitest, and turned a measured row into a refusal
    (2026-11-11)."""
    deps = {**(pkg.get("devDependencies") or {}), **(pkg.get("dependencies") or {})}
    text = _test_text(pkg)
    for name in table:
        if name.split()[0] in deps or name in text:
            return name
    return ""


# How far a test script's delegation is followed: `test` calls `test:unit`, which calls
# `test:node`. Two steps is every chain this harness has met in the panel.
_DELEGATION_DEPTH = 2


def _test_text(pkg: Manifest) -> str:
    """The test command, and the text of the scripts it calls, and the ones those call.

    A project's test command is often a list of other script names. Following them is how
    the runner is found without reading scripts the test command never runs."""
    scripts = pkg.get("scripts") or {}
    chosen, chosen_name = test_script_in(pkg)
    text, taken = chosen, {chosen_name}
    for _step in range(_DELEGATION_DEPTH):
        called = [name for name, value in scripts.items()
                  if name not in taken and value
                  and re.search(rf"\b{re.escape(name)}\b", text)]
        if not called:
            return text
        taken.update(called)
        text = text + " " + " ".join(scripts[name] for name in called)
    return text


# NODE'S RUNNER IS A FLAG, NOT A PROGRAM, so the literal string "node --test" finds it only
# where a project happens to write the two words together. tabby writes
# `node --import ./scripts/test-register.mjs --test "tabby-{terminal,electron}/test/*.test.ts"`
# and was reported as declaring no recognized runner.
_NODE_RUNNER_COMMAND = re.compile(r"\bnode\b[^&|;]*\s--test\b")

# The same runner as spelled INSIDE A SCRIPT, where the program is not the word `node`.
# siyuan's scripts/test.mjs writes
# `spawnSync(process.execPath, ["--import", "tsx", "--experimental-test-module-mocks",
# "--test", ...])`, so the command pattern above finds nothing: the word `node` never
# appears beside the flag.
#
# The flag has to be reached from a node binary within one statement, which is what keeps a
# wrapper that spawns `playwright test --test-dir` from being read as node's runner. Its
# limits are a statement boundary and 400 characters, so a file written without semicolons
# can still carry a `--test`-looking flag within reach of an unrelated `node:` import. The
# cost of that is a runner named wrongly on a project whose manifest named none at all.
_NODE_RUNNER_IN_A_SCRIPT = re.compile(
    r"(?:process\.execPath|\bexecPath\b|\bnode\b)[^;]{0,400}?--test\b", re.DOTALL)


def _runs_nodes_runner(pkg: Manifest, called: str) -> bool:
    """Whether this project's test command starts node's own test runner, in its own words
    or in the words of a file it runs.

    A TEST COMMAND THAT RUNS A SCRIPT NAMES NO RUNNER, and the script does. siyuan writes
    `node scripts/test.mjs`, and that file spawns
    `node --import tsx --experimental-test-module-mocks --test` over four globs. Read in the
    manifest alone, siyuan declared no runner this harness could shuffle, and its row said
    so about a project running node's own test runner (2026-11-12).

    `called` is the text of those files, read at the boundary by `called_text` and handed
    in, so this stays a decision over plain values. It is searched for node's runner only,
    and not for the runner names `_declares` looks up: a script's text mentions far more
    than it runs, and one `require("jest")` in a comment would rename the project's runner.
    Node's flag inside a `node` invocation is a command line and not a mention."""
    return (_NODE_RUNNER_COMMAND.search(_test_text(pkg)) is not None
            or _NODE_RUNNER_IN_A_SCRIPT.search(called) is not None)


def _detect_runner(pkg: Manifest, called: str) -> str | None:
    """The test runner this manifest names: a runner this harness can shuffle, a
    recognised-but-undrivable runner name, or None."""
    if _runs_nodes_runner(pkg, called):
        return NODE_RUNNER
    return _declares(pkg, RUNNERS) or _declares(pkg, _UNDRIVABLE) or None


# JEST'S FILE ORDER IS NOT ON ITS COMMAND LINE. `--seed` sets a seed a test can read and
# shuffles nothing; `--randomize` reorders the tests inside each file and leaves the files to
# jest's own sequencer. Measured 2026-11-11 on jest 26, 27, 28, 29 and 30: five single-test
# files ran in the same order under seeds 1, 2 and 3. So the sequencer `js_supply` writes is
# what makes a jest run shuffled at all, and `--randomize` is added on top where jest takes it
# (29 and up; 26, 27 and 28 exit on it with "Unrecognized option").
JEST_RANDOMIZE_FROM = 29

# NODE'S OWN RUNNER TAKES A SEED FROM NODE 24. Measured 2026-11-11 on node 18, 20, 22, 24 and
# 26: `--test-randomize --test-random-seed=N` is a bad option up to 22, accepted from 24, and
# shuffles the file order on 26. Four panel repositories run their suites through it -
# chrome-devtools-mcp, siyuan, tabby and claude-code-router - and the flags are accepted in
# NODE_OPTIONS from the same version, which is what lets this harness ask for the shuffle
# without reconstructing a command line of its own.
NODE_RANDOMIZE_FROM = 24

# The name this harness gives node's own runner, which is the one place a runner is a flag on
# a program rather than a program.
NODE_RUNNER = "node --test"

# The flags each runner is driven with, and what the result calls what was shuffled. A project
# on any other runner is reported n/a with the runner named, never a guessed score.
#
# node's runner is not in this table and is driven by `js_trace` as a named case: the project's
# own command runs unchanged, and the order arrives in NODE_OPTIONS. A lambda here would have
# to be handed the project's whole command line, which is not what the other two need.
_Drive = Callable[[int, Path | None, int | None], list[str]]

RUNNERS: dict[str, _Drive] = {
    "vitest": lambda seed, _sequencer, _major: [
        "npx", "--no-install", "vitest", "run",
        "--sequence.shuffle", f"--sequence.seed={seed}"],
    "jest": lambda seed, sequencer, major: [
        "npx", "--no-install", "jest", f"--seed={seed}", "--ci",
        *([f"--testSequencer={sequencer}"] if sequencer is not None else []),
        *(["--randomize"] if major is not None and major >= JEST_RANDOMIZE_FROM else [])],
}

# Runners this harness recognises and does not drive, named so a refusal says what the
# project actually runs. mocha orders files as it is given them and offers only `--sort`;
# ava and playwright parallelise files with no seed; karma and jasmine randomize by their own
# config rather than a flag; cypress and bun take neither.
#
# NODE'S OWN RUNNER IS THE EXCEPTION AND THE REFUSAL SAYS SO. Measured 2026-11-11 on node 18,
# 20, 22, 24 and 26: `--test-randomize --test-random-seed=N` is a bad option up to 22,
# accepted from 24, and shuffles on 26. Four panel repositories run their suites through it,
# so this is a gap in this harness and not a limit of theirs, and `_saw` in `js_trace` prints
# it that way rather than letting a row imply no shuffle exists.
#
# NAMING THE WALL IS THE POINT. "detected no recognized test runner" was the sentence on 36
# panel rows, and microsoft/playwright's test script is `playwright test`.
_UNDRIVABLE = ("mocha", "ava", "tape", "tap", "jasmine", NODE_RUNNER, "playwright",
               "cypress", "karma", "nightwatch", "uvu", "bun test", "bun run")


@boundary
def _package_json(repo: Path) -> Manifest | None:
    """The repository's own package.json, parsed, or nothing when it cannot be had.

    Declared the boundary rather than split: there is no decision here to lift out. It
    obtains bytes and hands back what they parse to, and the caller turns None into a
    refusal to measure.

    Read as UTF-8, which JSON is by definition. A bare `read_text()` decoded with the locale's
    code page, cp1252 on Windows, and a description carrying one undefined byte raised past
    this handler. A manifest that is not UTF-8 at all is unreadable, and says so as None."""
    try:
        return json.loads((repo / "package.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


# The script names a project runs its unit suite under, `test` first. `scripts.test` is the
# convention and not the rule: tabby declares `test:unit` and `test:ssh-term` and no `test`,
# and was reported as a repository that declares no tests. The browser and end-to-end names
# are left out deliberately - they need a server or a browser this harness does not stand up,
# and a refusal naming them would be more honest than a run that cannot work.
_TEST_SCRIPTS = ("test", "test:unit", "test:node", "test:ci", "test:all", "tests", "unit")


def test_script_in(pkg: Manifest) -> tuple[str, str]:
    """The script this project runs its suite with, and the name it gave it. Both empty when
    it declares none this reads: missing, empty, or the `npm init` placeholder that only
    prints an error."""
    scripts = pkg.get("scripts") or {}
    for name in _TEST_SCRIPTS:
        script = scripts.get(name) or ""
        if script.strip() and _NO_TEST_SCRIPT not in script:
            return script, name
    return "", ""


@boundary
def declares_dependencies(directory: Path) -> bool:
    """Whether the manifest here declares a dependency to install.

    A PROJECT WITH NO DEPENDENCIES NEEDS NO NODE_MODULES, and refusing it for not having one
    would be a finding about this harness. A suite on node's own runner with nothing but
    `@types/node` in it is a real shape, and `npm ci` in such a project exits 0 and creates
    nothing, which is indistinguishable from a failed install unless the manifest is read."""
    manifest = _package_json(directory) or {}
    return bool(manifest.get("dependencies") or manifest.get("devDependencies"))


def _test_command(pkg: Manifest) -> str | None:
    """The project's own test command, or None when it declares none this reads."""
    return test_script_in(pkg)[0] or None


# A path a test command runs rather than a runner it names. Script extensions only, so a
# glob of test files (`src/**/*.test.ts`) names nothing this can open and is skipped by the
# read rather than by a second rule.
_RUNS_A_FILE = re.compile(r"[\w./@-]+\.(?:[cm]?[jt]s|sh)\b")

# How many of them are opened, and how much of each is read. A runner is named in the
# command the script builds, which is at the top of a test wrapper, and a budget keeps a
# repository with a hundred matching paths from being read in full.
_CALLED_FILES = 4
_CALLED_CHARACTERS = 8000


@boundary
def called_text(directory: Path, pkg: Manifest) -> str:
    """The text of the local files this project's test command runs, or an empty string.

    Read because a command like siyuan's `node scripts/test.mjs` names its runner in the
    file and not in the manifest. Only files that exist are read, and a path that cannot be
    opened contributes nothing: this is evidence for naming a runner, so an absence is the
    same answer as a file that names none.

    INSIDE THE DIRECTORY ONLY. The path comes out of a stranger's manifest, so a command
    written `node ../../../../somewhere/x.js` would otherwise have this harness open a file
    on the auditor's machine. A leading or embedded `..` is refused at the boundary rather
    than resolved and checked afterwards."""
    found: list[str] = []
    for named in _RUNS_A_FILE.findall(_test_text(pkg))[:_CALLED_FILES]:
        if ".." in Path(named).parts or Path(named).is_absolute():
            continue
        try:
            found.append((directory / named).read_text(errors="replace")[:_CALLED_CHARACTERS])
        except OSError:
            continue
    return " ".join(found)


# --- Where this repository declares a suite --------------------------------
#
# How far below the root another manifest is looked for. Two levels is where every workspace
# layout this harness has met keeps its packages, and the globs the monorepos themselves
# write say the same: `apps/*`, `packages/*`, `tooling`.
_MANIFEST_DEPTH = 2

# Directories that are not the project: its installed dependencies, its version control, its
# build output, the tool caches. A manifest under any of them is somebody else's package, or
# a built copy of one the project already declares.
# Somebody else's package, a built copy of one the project already declares, or a
# demonstration of the project rather than the project: socket.io carries twelve packages and
# nine example applications, and the nine were nine of the seventeen targets this chose.
_NOT_THE_PROJECT = frozenset(
    ["node_modules", ".git", "dist", "build", "out", "lib", "coverage", "__pycache__", ".venv", "venv", "target", "example", "examples", "sample", "samples", "demo", "demos", "playground", "playgrounds", "sandbox", "template", "templates", "fixture", "fixtures", "__fixtures__", "third_party", "third-party", "vendor", "benchmark", "benchmarks", "website", "doc", "docs"])


@boundary
def _manifest_paths(repo: Path) -> list[Path]:
    """Every package.json this repository carries apart from the root one, in path order.

    A monorepo keeps its suites in its packages: appwrite's root declares two prettier
    scripts and its JavaScript lives under `apps/`. The tree is walked rather than the
    `workspaces` globs read, because a directory with a manifest is a package whether the
    root lists it or not: ionic-framework carries `packages/*/package.json` and declares no
    workspaces at all."""
    found: list[Path] = []
    for directory, subdirectories, files in os.walk(repo):
        here = Path(directory)
        deep = len(here.relative_to(repo).parts) >= _MANIFEST_DEPTH
        subdirectories[:] = [] if deep else [name for name in subdirectories
                                             if name not in _NOT_THE_PROJECT
                                             and not name.startswith(".")]
        if here != repo and "package.json" in files:
            found.append(here / "package.json")
    return sorted(found)


@boundary
def _names_in(directory: Path) -> list[str] | None:
    """What the directory holds, by name, or nothing when it cannot be listed.

    Nothing, rather than an empty list: a directory nobody could read and a directory
    holding no config file are two answers, and only the second is about the project."""
    try:
        return sorted(entry.name for entry in directory.iterdir())
    except OSError:
        return None


# A file named after the runner that reads it. A project declares its suite here and
# `scripts.test` is a convenience a monorepo often does not write: koala73/worldmonitor
# carries vitest in its dependencies and an empty test script.
_TEST_CONFIGS = (("vitest.config", "vitest"), ("vitest.workspace", "vitest"),
                 ("jest.config", "jest"))

# The build config vitest will also read. Weaker evidence than a file named after the runner,
# because the file is there to build the project, so it is asked last.
_BUILD_CONFIGS = (("vite.config", "vitest"),)


def config_runner(names: list[str], configs: tuple[tuple[str, str], ...]) -> tuple[str, str]:
    """The runner a config file in `names` names, and the file that named it. Both empty
    when none is there."""
    for stem, runner in configs:
        for name in names:
            if name.startswith(stem + "."):
                return runner, name
    return "", ""


class Target(TypedDict):
    """One directory whose suite this harness will run, and what said so. `found` reaches
    the details line: a number measured in `packages/schema` is not a number measured over
    the repository, and a reader has to be told which one they are reading."""
    directory: Path
    runner: str | None
    test_command: str | None
    found: str


class Package(TypedDict):
    """One manifest in the tree: where it is, what it says, what lies beside it, and which
    runner is installed where a run in its directory would look for one.

    All four are read at the boundary and handed over together, so the questions below stay
    pure and the whole table of them can be asserted on plain values. The listing and the
    installed runner were the two things a monorepo's inner package needed and a tuple of
    (path, manifest) could not carry."""
    path: Path
    manifest: Manifest
    names: list[str]
    installed: str
    # The text of the files its test command runs. See `called_text`: a command that runs a
    # script names its runner there and not in the manifest.
    called: str


def _target(directory: Path, pkg: Manifest, runner: str | None, found: str) -> Target:
    """One target, assembled. Every field named at every call site.

    `found` names the script when the suite is not under `scripts.test`, because a row
    reading "the root package.json" while `test:unit` is what ran tells its reader the
    project's main test command was measured when another one was."""
    script, name = test_script_in(pkg)
    return {"directory": directory, "runner": runner, "test_command": script or None,
            "found": found if name in ("", "test") else f"{found} (scripts.{name})"}


def runner_of(pkg: Manifest, names: list[str], installed: str,
              called: str) -> str | None:
    """The runner a target will actually use: what its own manifest declares, then a config
    file named after a runner lying beside it, then the runner installed where a run in that
    directory would find one.

    THREE SOURCES, because one was wrong for half the panel. Reading the manifest alone,
    36 of 75 TypeScript rows said "detected no recognized test runner", and 36 projects were
    running vitest or jest: styled-components' root script is
    `pnpm --filter styled-components test` and the jest is in the package that script names;
    supabase and immich declare no root test script at all and keep a vitest config in each
    app.

    A RUNNER THIS HARNESS CAN DRIVE IS ASKED FOR FROM EVERY SOURCE BEFORE ONE IT CANNOT.
    Reading the manifest first and stopping there named playwright for appwrite's console,
    which keeps a vitest config beside it, and the row went from a measured suite to a
    refusal. Among the runners it cannot drive, what the manifest declares beats what is
    installed - a package that declares mocha runs mocha, whatever else the monorepo
    installed at its root - and what is installed is asked last, because it is the weakest
    evidence: a root node_modules holds every runner any package in the tree asked for."""
    drivable = _declares(pkg, RUNNERS)
    if drivable:
        return drivable
    # Node's own runner is read from the command the project wrote, before any config file
    # beside it: a project whose test command starts `node --test` runs node's runner
    # whatever else lies in the directory, and this harness can shuffle it from node 24.
    if _runs_nodes_runner(pkg, called):
        return NODE_RUNNER
    beside, _named = config_runner(names, _TEST_CONFIGS + _BUILD_CONFIGS)
    return beside or _declares(pkg, _UNDRIVABLE) or installed or None


def _declared(repo: Path, pkg: Manifest, names: list[str], installed: str,
              called: str, others: list[Package]) -> list[list[Target]]:
    """Where this repository declares a suite, in groups, strongest evidence first.

    Pure: everything read from disk arrives as an argument, so the order these questions are
    asked in is assertable on plain values. Each later group is weaker evidence: the root
    test script, where most projects stop; a root config named after a runner, where the
    suite is declared to the runner and `scripts.test` was never written; the other
    manifests with test scripts of their own, which is the monorepo this harness used to
    call "no test command in package.json"; a root `vite.config.*` whose runner is there;
    and the other manifests with a runner's config beside them and no test script, which is
    how vuetify's packages and supabase's apps declare theirs.

    GROUPS rather than one list, because the two indicators want different slices of it and
    used to ask two different functions. L1.19 measures the strongest group and adds up what
    it gets: when the root script runs everything, measuring the packages underneath as well
    would spend the budget twice on the same code. L1.20 needs one directory whose runner it
    can shuffle, and it keeps reading down the groups until it finds one."""
    groups: list[list[Target]] = []
    if _test_command(pkg) is not None:
        groups.append([_target(repo, pkg, runner_of(pkg, names, installed, called),
                               "the root package.json")])
    runner, named = config_runner(names, _TEST_CONFIGS)
    if runner:
        groups.append([_target(repo, pkg, runner, named)])
    inside = [_inner(repo, one) for one in others
              if _test_command(one["manifest"]) is not None]
    if inside:
        groups.append(inside)
    runner, named = config_runner(names, _BUILD_CONFIGS)
    # The runner has to be DECLARED or INSTALLED here, never read from a config file: the
    # question is whether a `vite.config.ts` is evidence of a suite, and asking `runner_of`
    # would answer it with the same file. Every Vite project has that file, and on its own it
    # says the project is built with Vite, which is not a claim about tests.
    if runner and (_detect_runner(pkg, called) or installed) == runner:
        groups.append([_target(repo, pkg, runner, named)])
    configured = [_inner(repo, one) for one in others
                  if _test_command(one["manifest"]) is None
                  and config_runner(one["names"], _TEST_CONFIGS)[0]]
    if configured:
        groups.append(configured)
    return groups


def _inner(repo: Path, one: Package) -> Target:
    """One target for a manifest below the root, named by the path a reader can open."""
    return _target(one["path"].parent, one["manifest"],
                   runner_of(one["manifest"], one["names"], one["installed"],
                             one["called"]),
                   f"{one['path'].parent.relative_to(repo).as_posix()}/package.json")


def _targets(repo: Path, pkg: Manifest, names: list[str], installed: str, called: str,
             others: list[Package]) -> list[Target]:
    """The directories L1.19 will measure: the strongest group that declares a suite, and
    nothing when the repository declares none anywhere this looks."""
    groups = _declared(repo, pkg, names, installed, called, others)
    return groups[0] if groups else []


def shuffleable(runner: str | None) -> bool:
    """Whether this harness can ask that runner for a shuffled order at all. node's own
    runner is one of them from node 24, and whether THIS run gets a node that new is
    `js_trace`'s question, not this one's."""
    return runner in RUNNERS or runner == NODE_RUNNER


def _drivable(repo: Path, pkg: Manifest, names: list[str], installed: str, called: str,
              others: list[Package]) -> tuple[Target | None, list[Target]]:
    """The first target anywhere in the tree whose runner this harness can shuffle, and
    every target it looked at.

    Both, because the refusal has to name what WAS found. "detected no recognized test
    runner in the root package.json" was the sentence on 36 rows, and on most of them the
    tree had a runner two directories down that nobody had looked at."""
    looked = [target for group in _declared(repo, pkg, names, installed, called, others)
              for target in group]
    for target in looked:
        if shuffleable(target["runner"]):
            return target, looked
    return None, looked


def _other_manifests(repo: Path) -> list[Package]:
    """The repository's other manifests, each with what lies beside it. An unreadable one is
    left out: it declares nothing to run."""
    found: list[Package] = []
    for path in _manifest_paths(repo):
        manifest = _package_json(path.parent)
        if manifest is not None:
            # A directory this just read a manifest out of and cannot list is a filesystem
            # fault, not a project with no config files, and the empty list says the same
            # thing to the only question asked of it: does a runner's config lie beside this
            # manifest. The root's listing is kept apart, because there a failure to list is
            # a refusal to measure.
            found.append({"path": path, "manifest": manifest,
                          "names": _names_in(path.parent) or [],
                          "installed": _installed_runner(repo, path.parent),
                          "called": called_text(path.parent, manifest)})
    return found


@boundary
def _installed_runner(repo: Path, directory: Path) -> str:
    """The runner this harness can drive that is installed where a run in `directory` would
    find one, nearest first, or nothing.

    `node_modules/.bin` is the question npx asks and the directory every package manager
    puts in front of PATH before running a script, so a program there is a program the
    project's own test command could call."""
    for programs in js_supply.bin_paths(repo, directory):
        for runner in RUNNERS:
            if (programs / runner).exists():
                return runner
    return ""
