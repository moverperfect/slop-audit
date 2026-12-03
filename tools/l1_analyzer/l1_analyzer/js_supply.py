"""What this harness installs into a JavaScript project's tree, so a suite can be measured.

A project is measured as it ships, which means this harness brings its own instruments: c8
for the projects it wraps, vitest's own v8 provider for the projects vitest runs, and a test
sequencer for jest, whose file order nothing on its command line will shuffle. None of it is
asked of the project's maintainers and none of it is written into the project's own files:
every piece goes into one directory inside the project's `node_modules`, which every scanner
in this package already excludes, and every result names what was supplied.

What it ALSO installs, since 2026-11-11, is the project's own dependencies, from the lockfile
the project ships for exactly that purpose, when the suite's own directory has none. Eleven
of the 75 TypeScript repositories in the Paper A panel reached the harness with nothing
installed and twelve more rows said their dependencies were missing, because the panel's
driver runs one install at the repository root and AdGuardHome keeps its JavaScript in
`client/`, appsmith in `app/client/` and mattermost in `webapp/`. Nothing is added to what
the project declares and the row names the command that ran.

Split out of `js_trace` on 2026-11-11, when the jest sequencer made that file too long to
pass this package's own god-file gate. The seam is the one the code already had: `js_trace`
decides WHAT to measure and reads WHAT A RUN WROTE, and everything about putting a tool where
the project's own runner can find it was already a block of its own in that file.

`run` is handed in rather than reached for. This module has no opinion about which node runs
npm or what PATH it gets - that is `js_trace`'s and `node_version`'s - and a module that
reached for them would be a second place where the version a project pins is decided.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable
from pathlib import Path

from l1_analyzer import disclosure
from l1_analyzer.boundary import boundary

# One untrusted command, run however the caller runs them, for however long it allows.
Run = Callable[[list[str], float], subprocess.CompletedProcess[str]]

# The coverage tool each route needs, supplied by this harness rather than required of the
# project. Until 2026-11-07 every route ran `npx --no-install`, and a project without the tool
# was refused with "needs c8 for coverage (npm i -D c8)", which is advice to the project's
# maintainers and not a measurement. The registered definition asks for branch-level tracing
# and says nothing about who installs it.
#
# c8 is version-pinned, because it wraps any command and an instrument whose version moves
# between repositories is not one instrument.
_C8_VERSION = "12.0.0"

# vitest's provider CANNOT be pinned, and that is a fact about vitest rather than a choice
# here. @vitest/coverage-v8 declares its peer dependency as one exact vitest version, so a
# pinned provider would refuse to load on every project not on that release. The provider
# therefore tracks whatever vitest the project installed, and the details line names the
# version that produced each number.
_VITEST_PROVIDER = "@vitest/coverage-v8"

# jest needs nothing supplied for coverage: it carries istanbul in the box.
SUPPLIED: dict[str, str | None] = {"vitest": _VITEST_PROVIDER, "jest": None}

# Where the tool this harness supplies is installed: a package of this harness's own, with
# a manifest of its own, inside the project's node_modules.
#
# NPM CANNOT INSTALL INTO SOMEBODY ELSE'S TREE, which is why the directory exists. Until
# 2026-11-11 the tool went in with `npm install --no-save <spec>` in the repository itself,
# which asks npm to reconcile the whole project. It will not: in a pnpm project its arborist
# dies on the symlinked layout ("Cannot read properties of null (reading 'edgesOut')"), and
# in a yarn project it rejects the manifest outright, because `patch:mitt@npm%3A3.0.1` is a
# protocol npm never heard of (EUNSUPPORTEDPROTOCOL). Reproduced 2026-11-11 on
# reactive-resume and lossless-cut: four panel rows read "npx canceled due to missing
# packages" and four more "Cannot find dependency '@vitest/coverage-v8'". Under `--prefix`
# with our own manifest npm never opens the project's.
SUPPLY_DIR = ".slop-audit-coverage"
_SUPPLY_MANIFEST = '{"name": "slop-audit-coverage", "private": true, "version": "1.0.0"}'


@boundary
def file_text(path: Path) -> str | None:
    """One file's text, or nothing when it cannot be read.

    Named for what it does, not for the first thing it read: installed manifests, which is
    how a version is known, and coverage reports, which is how a run's numbers are. The
    absence of either is its caller's decision, and a second function with this body could
    only disagree with this one. It lives in this module because both readers - this one and
    `js_trace` - can import it here without either importing the other."""
    try:
        return path.read_text()
    except OSError:
        return None


def supply_dir(beside: Path) -> Path:
    """Where this harness's own packages live: inside `beside`'s node_modules, which every
    scanner here excludes, so nothing supplied is measured as the project's code.

    `beside` IS NOT ALWAYS THE REPOSITORY ROOT, and the argument was named `repo` while it
    decided where a package's own dependencies would be resolved from. A package installed
    here has its real path here, and Node resolves a name by walking up from a real path, so
    whatever lies above this directory is what the supplied package can import. c8 is called
    by its own path and imports nothing of the project's, so it goes at the root; vitest's
    coverage provider imports `vitest` itself, so it has to go inside the node_modules that
    holds the vitest which will load it.

    Measured 2026-11-12 on a two-line tree: a provider under `<repo>/node_modules`, linked
    into `client/node_modules`, raises "Cannot find package 'vitest' imported from
    <repo>/node_modules/.slop-audit-coverage/..."; the same provider under
    `client/node_modules` loads. That is AdguardTeam/AdGuardHome's row, which reported five
    clean shuffled vitest runs and no coverage at all."""
    return beside / "node_modules" / SUPPLY_DIR


def c8_program(repo: Path) -> Path:
    """The c8 this harness installed, by path: the same program in every repository."""
    return supply_dir(repo) / "node_modules" / ".bin" / "c8"


def version_in(text: str) -> tuple[str, str]:
    """The version an installed package.json declares, and why it is unknown.

    Pure, and the read is its caller's, which is how the rest of this harness is built: a
    decider that touches nothing can be exercised on text alone, and the declared reader
    beside it can be exercised on a file.

    The reason travels with the absence, the way it does in `major_in`. Returning an empty
    string alone would report success for a manifest nobody could read, and the caller would
    then install nothing and the run would fail several minutes later with a sentence about
    coverage rather than about the manifest."""
    try:
        version = json.loads(text)["version"]
    except json.JSONDecodeError:
        return "", "its installed package.json is not valid JSON"
    except (KeyError, TypeError):
        return "", "its installed package.json declares no version"
    if not isinstance(version, str):
        return "", f"its installed version {version!r} is not written as text"
    return version, ""


def major_in(text: str, package: str) -> tuple[int | None, str]:
    """The major version an installed package.json declares, and why it is unknown.

    Every reason names the package and what was wrong with it, because a caller's guard
    once read `if major is not None and major < 30` and a version nobody could read
    PROCEEDED to the measurement."""
    try:
        version = json.loads(text)["version"]
    except json.JSONDecodeError:
        return None, f"{package}'s installed package.json is not valid JSON"
    except KeyError:
        return None, f"{package}'s installed package.json declares no version"
    try:
        return int(str(version).lstrip("^~=v").split(".", 1)[0]), ""
    except ValueError:
        return None, f"{package}'s installed version {version!r} has no readable major number"


def installed_major(repo: Path, directory: Path, package: str) -> tuple[int | None, str]:
    """The installed major version of a package, as a run in `directory` would resolve it,
    and why it is unknown.

    Directory-insensitive: it reads the copy the suite will load, searching the directory's
    own node_modules first and then its ancestors', which is the order node resolves names
    in. The repository root alone was the question until 2026-11-11, and styled-components'
    jest is in `packages/styled-components/node_modules`: its row said "jest's installed
    package.json could not be read" about a jest that was installed.

    The reason travels with the absence, because a caller guarding on
    `if major is not None and major < 30` lets a version nobody could read PROCEED to the
    measurement. Unknown has to be its own answer, or an assumption is measured as a fact."""
    for programs in bin_paths(repo, directory):
        text = file_text(programs.parent / package / "package.json")
        if text is not None:
            return major_in(text, package)
    return None, (f"{package}'s installed package.json could not be read in "
                  f"{where_it_looked(repo, directory)} or any node_modules above it")


@boundary
def _make_supply_dir(beside: Path) -> Path | None:
    """This harness's own package directory with its own manifest, or nothing. See
    `supply_dir` for why the directory it goes beside is the caller's choice."""
    prefix = supply_dir(beside)
    try:
        prefix.mkdir(parents=True, exist_ok=True)
        (prefix / "package.json").write_text(_SUPPLY_MANIFEST)
    except OSError:
        return None
    return prefix


def where_it_looked(repo: Path, directory: Path) -> str:
    """The node_modules a run in `directory` would search, named by a path a reader can open.

    A BASENAME IS NOT A PLACE. These messages printed `directory.name`, so
    remotion-dev/remotion's row read "vitest is not installed in convert/node_modules" about
    `packages/convert`, and the repository has no `convert` at its root. I spent a diagnosis
    on 2026-11-12 looking for a directory that does not exist, and a reader of the published
    row would have spent the same. The path is relative to the checkout, because an absolute
    one names a temporary folder that will not exist when the row is read."""
    try:
        inside = directory.relative_to(repo).as_posix()
    # honest-code-allow: L1.21.8 - a directory outside the checkout has no path relative to it, and the absolute path is then the only honest name for it
    except ValueError:
        return f"{directory.as_posix()}/node_modules"
    return f"{inside or '.'}/node_modules"


@boundary
def installed_at(repo: Path, directory: Path, package: str) -> Path | None:
    """The node_modules a run in `directory` would load `package` from, or nothing when none
    of them holds it.

    The directory, not the package: the caller wants to know WHERE, so it can read the
    version beside it and put a link in the same place. node resolves a name by walking up
    from the importing file, and so does this."""
    for programs in bin_paths(repo, directory):
        if (programs.parent / package / "package.json").exists():
            return programs.parent
    return None


@boundary
def _link_into(modules: Path, beside: Path, package: str) -> str:
    """Point the project's node_modules at the package this harness installed, and say what
    stopped it.

    vitest imports its coverage provider by name, and Node resolves a name by walking up
    from the importing file's real path. So the provider must be reachable under the
    project's node_modules, or the project's vitest is not on that walk, and its real path
    must stay inside this harness's directory, or its own dependencies are not. A relative
    symlink is both. Measured 2026-11-11: from outside the repository it raises
    ERR_MODULE_NOT_FOUND; from inside, it measures the suite.

    `modules` is the node_modules that holds the vitest which will import it, which is not
    always the repository root: AdGuardHome's whole JavaScript project is `client/`. And
    `beside` is the directory the provider was installed under, which has to be that same
    one: see `supply_dir`."""
    link = modules / package
    try:
        link.parent.mkdir(parents=True, exist_ok=True)
        link.unlink(missing_ok=True)
        link.symlink_to(os.path.relpath(supply_dir(beside) / "node_modules" / package,
                                        link.parent))
    except OSError as refused:
        return f"{package} could not be linked into node_modules: {refused}"
    return ""


def supply(repo: Path, directory: Path, runner: str | None, run: Run,
           timeout_seconds: float) -> tuple[str | None, str]:
    """What this harness installed for this route, and why it installed nothing. Both empty
    when the route needs nothing. A reason here is fatal to the route rather than a note
    beside the number: until 2026-11-11 the run proceeded without the tool and spent the
    whole timeout reaching the runner's complaint about a missing dependency.

    `directory` is where the suite will run, and the vitest whose version decides the
    provider is the one a run THERE would load. The repository root was the only place this
    looked until 2026-11-11, and AdGuardHome's row read "vitest is not installed" with 695
    packages in `client/node_modules`, vitest among them."""
    # The bare name and the version spec are kept apart on purpose. A scoped package starts
    # with @, so splitting its spec on @ to recover the name yields an empty string, and the
    # check for "is it already installed" would then look up the wrong package and install
    # over a provider that was already there.
    # ruff asks for `SUPPLIED.get(runner, "c8")` here and the type checker refuses it: the
    # runner is `str | None` and the table's keys are `str`, which the membership test narrows
    # and `get` does not. An implicit default is also the input side of a silent failure, and
    # this one would read a missing key and a key mapped to None as the same answer.
    package = SUPPLIED[runner] if runner in SUPPLIED else "c8"  # noqa: SIM401
    if package is None:
        return None, ""
    modules = repo / "node_modules"
    if package == _VITEST_PROVIDER:
        if installed_at(repo, directory, package) is not None:
            return None, ""
        holds_vitest = installed_at(repo, directory, "vitest")
        if holds_vitest is None:
            # The route was chosen by reading the project's own manifest, and vitest is not
            # installed anywhere a run in this directory would find it. The run is about to
            # fail for that, which is the reason to report.
            return None, ("vitest is not installed in "
                          f"{where_it_looked(repo, directory)} or any node_modules above "
                          "it, so its provider's version is unknown")
        modules = holds_vitest
        declared = file_text(holds_vitest / "vitest" / "package.json")
        if declared is None:
            return None, "vitest's installed package.json could not be read"
        version, unknown = version_in(declared)
        if unknown:
            return None, f"vitest's version could not be read: {unknown}"
        spec = f"{package}@{version}"
    else:
        spec = f"{package}@{_C8_VERSION}"
    # Beside the vitest that will import the provider, and at the root for c8. The whole
    # argument is in `supply_dir`: a supplied package resolves its own imports from where it
    # was installed, and the provider's own import is `vitest`.
    beside = modules.parent if package == _VITEST_PROVIDER else repo
    prefix = _make_supply_dir(beside)
    if prefix is None:
        return None, f"{SUPPLY_DIR} could not be created under the project's node_modules"
    # Installed once per repository, not once per package: a monorepo is several targets
    # asking for the same tool, and a second install spends the budget to reach a file that
    # is already on disk.
    if file_text(prefix / "node_modules" / package / "package.json") is None:
        unsupplied = _install(repo, prefix, package, spec, run, timeout_seconds)
        if unsupplied:
            return None, unsupplied
    # Only the provider is linked. c8 is a program this harness calls by its own path, so
    # nothing in the project ever has to resolve it, and a link would be a name nobody reads.
    if package != _VITEST_PROVIDER:
        return spec, ""
    unlinked = _link_into(modules, beside, package)
    return (None, unlinked) if unlinked else (spec, "")


def _install(repo: Path, prefix: Path, package: str, spec: str, run: Run,
             timeout_seconds: float) -> str:
    """Install one package into this harness's own directory, and say why it is not there.

    `--prefix` with our own manifest keeps npm out of the project's tree, and
    `--legacy-peer-deps` keeps it out of the package's own peer graph: npm 10.9.9 crashes in
    its peer-set loader on @vitest/coverage-v8 in an empty directory (2026-11-11)."""
    put = run(["npm", "install", f"--prefix={prefix.as_posix()}", "--no-audit", "--no-fund",
               "--legacy-peer-deps", spec], timeout_seconds)
    if put.returncode != 0:
        said = disclosure.tail(put.stdout, put.stderr) or "it printed nothing"
        return f"installing {spec} failed: {said}"
    # Installed without complaint and still absent is npm having put it somewhere else, and
    # saying so beats letting the run fail later over a missing dependency.
    if file_text(prefix / "node_modules" / package / "package.json") is None:
        return (f"{spec} installed without error and is not in "
                f"{SUPPLY_DIR}/node_modules/{package}")
    return ""


def bin_paths(repo: Path, directory: Path) -> list[Path]:
    """The project's own `node_modules/.bin` directories for a run in `directory`, nearest
    first, ending at the repository root.

    npm, yarn and pnpm all put these in front of PATH before running a script, every
    ancestor's included, which is how a package in a monorepo finds a program installed at
    the workspace root."""
    directories = []
    here = directory
    while True:
        directories.append(here / "node_modules" / ".bin")
        if here == repo or here == here.parent:
            return directories
        here = here.parent


def uninstalled(repo: Path, directories: list[Path], runners: list[str | None],
                named: list[str]) -> str:
    """Why no target can run, when none of them can reach what it needs, and nothing when at
    least one can.

    Asked of the target's own directory and its ancestors, which is where a package manager
    puts them, and asked whether the directory HOLDS anything: `pnpm install` with no
    manifest to read creates an empty node_modules and exits 0. The root alone was the
    question until 2026-11-11, and twelve panel rows read "dependencies not installed
    (node_modules missing)" about repositories that keep their JavaScript, and their
    node_modules, in a subdirectory.

    THE QUESTION IS WHETHER THIS TARGET'S RUNNER IS THERE, NOT WHETHER ANY NODE_MODULES IS.
    abhigyanpatwari/GitNexus carries three manifests: the root's, which the driver installed
    with `npm ci`, and `gitnexus/` and `gitnexus-web/`, which declare vitest and are not
    workspaces of it. A root node_modules therefore existed, this answered "installed", no
    install ran where the suites are, and the row read "vitest is not installed in
    gitnexus/node_modules or any node_modules above it" about a project that declares it
    (2026-11-12). Holding something and holding the program the suite needs are different
    facts, and only the second one lets a suite run.

    `runners` is the runner each target will use, in the same order as `directories`, and it
    is required rather than defaulted: a caller that forgot it would be back to asking the
    weaker question and would get the same silence. A target whose runner is None, or node's
    own, has no program to resolve, so for those the old question is the only one there
    is."""
    for directory, runner in zip(directories, runners, strict=True):
        holds_something = any(installed_anything(programs.parent.parent)
                              for programs in bin_paths(repo, directory))
        if not holds_something:
            continue
        if runner is None or runner not in RESOLVABLE:
            # Nothing to look for: node's own runner is a flag on the node binary, and a
            # target with no runner is measured by wrapping whatever command it declares.
            return ""
        if installed_at(repo, directory, runner) is not None:
            return ""
    where = ", ".join(named[:3])
    return (f"no node_modules above the suite declared in {where} holds the runner it "
            "needs")


# The runners that are a program a run has to resolve by name, so their absence is something
# an install can fix. node's own runner is not among them: it is a flag on the node binary.
#
# Public, because js_trace asks the same question before it chooses a route: a runner this
# harness drives but cannot resolve from the directory the suite runs in is one it must not
# drive. It was private while this module was the only reader, and the name is part of the
# interface the moment a second one needs it.
RESOLVABLE = ("vitest", "jest", "mocha")


@boundary
def install_in(repo: Path, directory: Path) -> Path:
    """Where to run the install for a suite in `directory`: the nearest directory at or above
    it carrying both a manifest and a lockfile, and the suite's own directory when none does.

    A workspace is installed from its root, where the lockfile is, because that is the unit
    the project's own lockfile describes. Installing a workspace package on its own gets a
    tree the project never published."""
    for programs in bin_paths(repo, directory):
        here = programs.parent.parent
        if (here / "package.json").exists() and lockfile_in(here):
            return here
    return directory


# --- The project's own dependencies -----------------------------------------
#
# A SUITE CANNOT RUN WITHOUT WHAT THE PROJECT DECLARED, and eleven of the 75 TypeScript
# repositories in the panel reached the harness with nothing installed: the panel's driver
# runs one install at the repository root, and AdGuardHome keeps its JavaScript in `client/`,
# appsmith in `app/client/` and mattermost in `webapp/`, so the root install had no manifest
# to read and left an empty node_modules behind. Twelve more rows read "dependencies not
# installed (node_modules missing)" with the dependencies installed one directory away.
#
# Installing them here is the project's own act, from the lockfile the project ships for
# exactly this purpose, and every row that needed it says which command ran. Nothing is
# added to the project's manifests and nothing is pinned differently from what it declares.
#
# PNPM 12 FAILS AN INSTALL OVER A DEPENDENCY'S OWN BUILD SCRIPT, which is why its command
# carries a flag the other three do not. Measured on bigvps 2026-11-12 with a three-line
# manifest naming esbuild: `pnpm install` exits with "Ignored build scripts:
# esbuild@0.25.0 ... Run pnpm approve-builds", a prompt nobody can answer in a batch run.
# Running a dependency's postinstall is what npm, yarn and the project's own CI already do.
# The pre-approval pnpm wants lives in the project's own manifest, so the alternative is
# editing somebody else's package.json.
_PNPM = ["pnpm", "install", "--no-frozen-lockfile",
         "--config.dangerouslyAllowAllBuilds=true"]

_INSTALLS: tuple[tuple[str, list[str]], ...] = (
    ("pnpm-lock.yaml", _PNPM),
    ("yarn.lock", ["yarn", "install"]),
    ("bun.lock", ["bun", "install"]),
    ("bun.lockb", ["bun", "install"]),
    ("package-lock.json", ["npm", "ci"]),
    ("npm-shrinkwrap.json", ["npm", "ci"]),
)

# The install command for a manager the project NAMES, which beats the lockfile lying beside
# it. zod ships a `pnpm-lock.yaml` and writes `"packageManager": "nub@0.8.3"`, and pnpm
# refuses that project outright: "This project is configured to use nub. pnpm cannot provide
# nub" (ERR_PNPM_OTHER_PM_EXPECTED, measured 2026-11-12, and corepack refuses one step
# earlier with "Unsupported package manager specification"). Reading only the lockfile asks
# the one manager the project has told us will not run.
_BY_NAME: tuple[tuple[str, list[str]], ...] = (
    ("pnpm", _PNPM),
    ("yarn", ["yarn", "install"]),
    ("bun", ["bun", "install"]),
    ("nub", ["nub", "install"]),
    ("npm", ["npm", "install", "--no-audit", "--no-fund"]),
)

# What to run for a project that ships no lockfile, and what to try when the lockfile's own
# command fails. `npm ci` refuses a lockfile that has drifted from the manifest and
# `--legacy-peer-deps` is what the panel's driver already used on nestjs, whose peer graph npm
# will not solve. Both install what the project declares; neither edits anything it ships.
_LAST_RESORT = ["npm", "install", "--legacy-peer-deps", "--no-audit", "--no-fund"]


@boundary
def lockfile_in(directory: Path) -> str:
    """The lockfile the project ships here, or nothing. The name is the answer, because the
    install command comes from it and a reader has to be told which file was obeyed."""
    for lockfile, _command in _INSTALLS:
        if (directory / lockfile).exists():
            return lockfile
    return ""


def manager_named(text: str) -> str:
    """The package manager a manifest's `packageManager` field names, or nothing.

    Pure, and the read is its caller's. The field is `name@version` and only the name is
    read: the version corepack would fetch is corepack's business, and a project naming a
    manager this harness has no program for is told so by name rather than by whatever
    pnpm says when it is asked to be something else.

    Four absences, one answer, and the answer is the same install either way. A manifest
    with no `packageManager`, a manifest whose field is a number, a manifest that is not
    JSON, and a manifest that parses to something other than an object all name no manager,
    and `install_declared` then offers exactly what it offers a project that names none: the
    lockfile's own command, then npm. Neighbours here - `version_in` and `major_in` - carry
    a reason beside their absence because their callers publish it in a row; this one has no
    reader for a reason and a returned one would be decoration.

    THE FOURTH CASE WAS CAUGHT AND NOT NAMED until 2026-11-13, when the comment below read
    the `AttributeError` as the unparseable manifest. It is not: text that is not JSON
    raises `JSONDecodeError`, and `AttributeError` is what `.get` raises after `json.loads`
    has succeeded and returned a number, a string or a list. A reader auditing the
    suppression would have checked the wrong case and found it already covered."""
    # honest-code-allow: L1.21.8 - a package.json that names no manager, cannot be parsed, or parses to something that is not an object names no package manager, which is this function's whole question, and the caller's next move is identical for all four absences the docstring above names
    try:
        declared = json.loads(text).get("packageManager", "")
    except (json.JSONDecodeError, AttributeError):
        return ""
    if not isinstance(declared, str):
        return ""
    return declared.split("@")[0].strip()


def _declares_a_manager(directory: Path) -> list[str] | None:
    """The install command the project's own `packageManager` field names, or nothing."""
    text = file_text(directory / "package.json")
    if text is None:
        return None
    named = manager_named(text)
    for name, command in _BY_NAME:
        if name == named:
            return command
    return None


def _declares_a_lockfile(directory: Path) -> list[str] | None:
    """The install command the project's own lockfile names, or nothing when it ships none."""
    named = lockfile_in(directory)
    for lockfile, command in _INSTALLS:
        if lockfile == named:
            return command
    return None


@boundary
def installed_anything(directory: Path) -> bool:
    """Whether a node_modules here holds an installed package.

    EXISTING IS NOT INSTALLED, and neither is holding only dotfiles. `pnpm install` in a
    directory with no manifest writes `.modules.yaml` and exits 0, and this harness's own
    coverage directory is `.slop-audit-coverage`, so a node_modules can be there, carry two
    entries, and hold nothing the project declared. AdGuardHome, 2026-11-11: its JavaScript
    is in `client/`, the root install left that directory behind, and the row read "vitest is
    not installed" about a project whose dependencies nobody had installed."""
    try:
        return any(not entry.name.startswith(".")
                   for entry in (directory / "node_modules").iterdir())
    # honest-code-allow: L1.21.8 - a node_modules nobody can read is one the project's suite cannot read either, which is the only question asked here
    except OSError:
        return False


def install_declared(directory: Path, run: Run, timeout_seconds: float) -> tuple[str, str]:
    """Install what the project declares, where it declares it, and say what ran or what
    stopped it. Exactly one of the two is empty.

    The manager the project NAMES first, then the one its lockfile implies, then npm as a
    last resort, because a lockfile that has drifted from its manifest makes `npm ci` refuse
    and the project's dependencies are still installable. The budget is split between the
    attempts so a first one that hangs cannot spend the whole of it."""
    ordered = [_declares_a_manager(directory), _declares_a_lockfile(directory)]
    attempts = [one for one in ordered if one is not None] + [_LAST_RESORT]
    # The same command twice is one attempt: a project that both names pnpm and ships
    # pnpm-lock.yaml would otherwise get half the budget for each of two identical runs.
    attempts = [one for place, one in enumerate(attempts) if one not in attempts[:place]]
    refused = []
    for attempt in attempts:
        put = run(attempt, timeout_seconds / len(attempts))
        if put.returncode == 0 and installed_anything(directory):
            return " ".join(attempt), ""
        said = disclosure.tail(put.stdout, put.stderr) or "it printed nothing"
        refused.append(f"`{' '.join(attempt)}` "
                       + ("timed out" if put.returncode == 124
                          else f"exit {put.returncode}: {said}"))
    return "", "; ".join(refused)


# --- The jest sequencer -----------------------------------------------------
#
# NOTHING ON JEST'S COMMAND LINE SHUFFLES THE ORDER OF ITS TEST FILES. `--seed` sets the seed
# a test can read and changes no order at all; `--randomize` (jest 29 and up) shuffles the
# tests inside each file and leaves the file order to jest's own sequencer, which orders by
# cached duration and file size. Measured 2026-11-11 on jest 26, 27, 28, 29 and 30: five
# single-test files ran in the same order under seeds 1, 2 and 3 with `--seed` alone.
#
# So L1.20 for jest asked five times for the same order and counted the answers, and 36 panel
# rows said "determinism needs an order-randomizing runner" while the two jest repositories
# that got through were measured without a shuffle. A sequencer is jest's own supported way to
# order files - a module path on the command line, no change to the project - and it is the
# only one that works on every jest version this panel carries.
_SEQUENCER = "slop-audit-sequencer.cjs"

# The seed reaches the sequencer through the environment, because `--testSequencer` takes a
# path and jest passes it no arguments of ours.
#
# IT ALSO HAS TO REACH IT THAT WAY, AND NOT BY BEING WRITTEN INTO THE FILE. jest caches each
# transformed module by its path and its content, under `os.tmpdir()`. The driver gives every
# measurement its own TMPDIR, so one run's cache cannot be another's and this file's path
# being per-repository costs nothing today. Inline the seed and that stops being true the
# moment TMPDIR is shared: five seeds would be five contents at one path, every concurrent
# run would evict the others' entry, and jest would report that it executed none of the
# project's tests. The Java lane lost two readings to exactly that in November 2026 - a
# Gradle init script written per run with a per-run value inlined, against one shared
# GRADLE_USER_HOME - and one of the two had read 20.4 per cent before. So the content here
# stays constant and what varies arrives at run time. Anyone making TMPDIR shared has to
# read this first.
SEED_VARIABLE = "SLOP_AUDIT_SEQUENCER_SEED"

# A sequencer is a class jest instantiates and asks to sort. The four methods are the whole
# interface, and they are written out rather than inherited from @jest/test-sequencer, which
# would be another package to install and another version to match.
#
# The variable's name is spliced in by `replace` rather than by an f-string or percent
# formatting, because this body is JavaScript and every brace in it would have to be doubled
# for the first and the one real `%` operator doubled for the second. The written file then
# reads exactly as it reads here.
_SEQUENCER_SOURCE = """// Written by the Slop Audit harness. Puts jest's test files in a
// seeded random order, so L1.20 can run the same suite five times in five different orders.
const seed = Number(process.env.SLOP_AUDIT_SEED_VARIABLE || 1);
function shuffled(tests, state) {
  const copy = tests.slice();
  for (let index = copy.length - 1; index > 0; index--) {
    state = (state * 1103515245 + 12345) & 0x7fffffff;
    const other = Math.floor((state / 0x7fffffff) * (index + 1));
    const held = copy[index];
    copy[index] = copy[other];
    copy[other] = held;
  }
  return copy;
}
class SlopAuditSequencer {
  sort(tests) { return shuffled(tests, (seed * 2654435761) % 0x7fffffff); }
  shard(tests) { return tests; }
  allFailedTests(tests) { return this.sort(tests); }
  cacheResults() {}
}
module.exports = SlopAuditSequencer;
""".replace("SLOP_AUDIT_SEED_VARIABLE", SEED_VARIABLE)


@boundary
def sequencer(repo: Path) -> Path | None:
    """The jest sequencer this harness supplies, written into its own directory, or nothing
    when it could not be written. The path is what goes on jest's command line."""
    prefix = _make_supply_dir(repo)
    if prefix is None:
        return None
    where = prefix / _SEQUENCER
    try:
        where.write_text(_SEQUENCER_SOURCE)
    except OSError:
        return None
    return where
