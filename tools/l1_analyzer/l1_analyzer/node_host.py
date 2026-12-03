"""Which Node this machine will start, how a command is wrapped so the version manager's
Node wins, and how a project's own dependencies get installed before its suite runs.

`node_version` answers which version a project asked for and which of this machine's installs
can answer it. This module starts things. It finds a `node` at all, sources nvm where nvm is
what the host uses, builds the environment a run is given, installs the dependencies the
project declares, and refuses with a stated reason when the host carries no Node to run.

Split out of `js_trace` on 2026-11-16, when that module crossed the god-file line, at the seam
`dotnet_host` and `java_host` already took in their own lanes: what this machine can do is not
what the project under measurement does, and the two read better apart.

Several names here are spelled private and `js_trace` imports them anyway. `harness` carries
the same debt for the same reason: renaming them is a change of its own, and burying it inside
a move would leave neither reviewable.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Literal, TypedDict

from l1_analyzer import js_supply, js_targets, node_version, toolchain
from l1_analyzer.boundary import boundary
from l1_analyzer.harness import L1Result, _na, _run_untrusted


@boundary
def _node() -> str | None:
    return shutil.which("node")


@boundary
def _nvm_dir() -> Path | None:
    """The nvm install, or None. nvm is a shell function sourced from `$NVM_DIR/nvm.sh`
    (default `~/.nvm/nvm.sh`) - there is nowhere else for it to be - so it cannot be found on
    PATH like a shim; it must be sourced."""
    directory = Path(os.environ.get("NVM_DIR") or (Path.home() / ".nvm"))
    return directory if (directory / "nvm.sh").exists() else None


def _wrap(repo: Path, cmd: list[str]) -> list[str]:
    """Run `cmd` under the node version the repo pins. When nvm is installed, source it and
    `nvm use` (with cwd=repo, so its `.nvmrc` selects the version), then exec the command so a
    bare `node`/`npx` resolves to that version. Without nvm, run the command unchanged under
    the ambient node. This is what makes JS directory-insensitive under nvm."""
    nvm = _nvm_dir()
    if nvm is None:
        return cmd
    script = f'. "{nvm / "nvm.sh"}" >/dev/null 2>&1; nvm use --silent >/dev/null 2>&1; exec "$@"'
    return ["bash", "-c", script, "nvm", *cmd]


def _using_nvm() -> str:
    return " via nvm" if _nvm_dir() is not None else ""


def _node_version(repo: Path, choice: node_version.Choice, timeout_seconds: float) -> str:
    probe = _run_untrusted(_wrap(repo, ["node", "--version"]), cwd=repo,
                           env=_run_env(repo, repo, choice),
                           timeout_seconds=min(timeout_seconds, 30))
    return toolchain.named(probe.stdout, probe.returncode, unknown="an unknown node runtime")


def _runtime_name(repo: Path, choice: node_version.Choice, timeout_seconds: float) -> str:
    """The Node runtime that ran, named so the result says which environment measured it,
    with the version the project pinned and whether this machine could supply it."""
    return (f"{_node_version(repo, choice, timeout_seconds)}{_using_nvm()}"
            f"{node_version.note(choice)}")


class Refused(TypedDict):
    """No toolchain, and the result the indicator returns instead."""
    ok: Literal[False]
    refusal: L1Result


class Resolved(TypedDict):
    """The manifests this repository carries, what lies beside them, and nothing to refuse.

    `manifest` is the root's, and it is empty when the root has none: AdGuardHome keeps its
    JavaScript in `client/`, appsmith in `app/client/`, mattermost in `webapp/`, and none of
    the three has a package.json at the top. Until 2026-11-11 this refused all of them with
    "no readable package.json in the repo", which is a sentence about a repository that does
    carry one, two directories down, with a suite in it."""
    ok: Literal[True]
    manifest: js_targets.Manifest
    names: list[str]
    installed: str
    # The text of the files the root's own test command runs. See `js_targets.called_text`:
    # siyuan writes `node scripts/test.mjs` and that file spawns node's own test runner, so
    # a reading that stops at the manifest reports a repository with no runner to shuffle.
    called: str
    others: list[js_targets.Package]
    # The first clause of the sentence a row carries when the repository declares no suite.
    # It is a clause rather than a name because a repository with no package.json at its root
    # cannot be said to "declare no test command": there is nothing there to declare one.
    root_said: str


def _toolchain(repo: Path) -> Refused | Resolved:
    """Either a refusal or a usable toolchain, never a half-resolved one.

    It returned the pair `(refusal, tools)` with this docstring promising exactly one of
    them was None. The type permitted (None, None) and (a refusal, a manifest) equally, and
    nothing enforced the promise. Both indicators then read the manifest on the line after
    the refusal check, so the promise was the only thing between them and a stack trace.

    Tagged instead, matching the Java resolver. `ok` says which case it is, the other half
    is absent rather than None, and reading it is a KeyError at the line that read it.

    Both L1.19 and L1.20 carried these eight lines. Two copies is two sets of preconditions
    that can drift: one indicator could learn a new one and the other keep running without
    it, and the panel would then report n/a for coverage and a number for determinism on a
    repo where neither could be measured."""
    # Only node's PRESENCE is resolved, never its path: the version a project pinned is
    # chosen separately, by `node_choice`, and put on the PATH of every run.
    if _node() is None:
        return {"ok": False, "refusal": _na("needs Node.js (node) in PATH")}
    # What else the root holds, resolved here with the manifest because both indicators ask
    # the same question of it: which runner's config file is lying beside package.json.
    names = js_targets._names_in(repo)
    if names is None:
        return {"ok": False, "refusal": _na("the repository root could not be listed")}
    pkg = js_targets._package_json(repo)
    others = js_targets._other_manifests(repo)
    if pkg is None and not others:
        return {"ok": False, "refusal": _na("no readable package.json in the repository "
                                            "root or in the directories below it")}
    # Whether anything is INSTALLED is no longer asked of the root. It is asked of the
    # directory whose suite is about to run, below, because that is where the suite needs
    # its dependencies: six panel rows read "dependencies not installed (node_modules
    # missing)" about repositories whose JavaScript, and whose node_modules, are in `client/`.
    return {"ok": True, "manifest": pkg or {}, "names": names, "others": others,
            "installed": js_targets._installed_runner(repo, repo),
            "called": js_targets.called_text(repo, pkg or {}),
            "root_said": ("the root package.json declares no test command (scripts.test)"
                          if pkg is not None
                          else "the repository root carries no package.json")}


@boundary
def _run_env(repo: Path, directory: Path, choice: node_version.Choice) -> dict[str, str]:
    """The environment one run gets: the node the project pinned, then the project's own
    program directories, then this machine's.

    THE PROJECT'S TEST COMMAND NAMES THE PROJECT'S OWN PROGRAMS. reactive-resume's test
    script is `turbo run test` and turbo exists only in its node_modules/.bin. npx sets this
    up; calling the installed c8 by its own path does not. Measured 2026-11-11: that run
    found no turbo, and c8 exits 0 when the command it was asked to wrap is absent, so the
    row read "coverage produced no data (exit 0)" - a silent zero about another project.

    The pinned node goes in FRONT of the project's directories, because a `node_modules/.bin`
    shim is a script that runs whatever `node` it finds and the version is the thing being
    chosen. Nothing is added when this machine has no node answering the pin, and then the
    result says so rather than implying the project's own runtime measured it."""
    pinned = [str(choice["directory"])] if choice["directory"] is not None else []
    # NO_COLOR is the convention vitest and jest honour. vitest's colour library turns colour
    # on unconditionally on Windows, pipe or terminal, so the same suite printed different
    # bytes there than in a Linux container, and a Windows run's FAIL line began with an
    # escape code. It carries nothing about this machine.
    return {"NO_COLOR": "1",
            "PATH": os.pathsep.join([*pinned,
                                     *(str(one) for one in js_supply.bin_paths(repo, directory)),
                                     os.environ.get("PATH", "")])}


def _depend(repo: Path, targets: list[js_targets.Target], choice: node_version.Choice,
            timeout_seconds: float) -> tuple[str, str]:
    """What this harness installed before the suite could run, and why it could not. Both
    empty when the project's dependencies were already there.

    THE PROJECT'S OWN DEPENDENCIES, FROM THE PROJECT'S OWN LOCKFILE, which is the one install
    an audit of a published suite may do and the only way eleven of the 75 TypeScript
    repositories can be measured at all: the panel's driver runs one install at the
    repository root, and their JavaScript is in `client/`, `app/client/` or `webapp/`."""
    if not js_supply.uninstalled(repo, [one["directory"] for one in targets],
                                 [one["runner"] for one in targets],
                                 [one["found"] for one in targets]):
        return "", ""
    directory = js_supply.install_in(repo, targets[0]["directory"])
    if not js_targets.declares_dependencies(directory):
        return ", the project declares no dependencies to install", ""
    put_in, refused = js_supply.install_declared(
        directory,
        lambda command, seconds: _run_untrusted(_wrap(repo, command), cwd=directory,
                                                env=_run_env(repo, directory, choice),
                                                timeout_seconds=seconds),
        timeout_seconds)
    if refused:
        return "", (f"the project's own dependencies are not installed and this harness "
                    f"could not install them in "
                    f"{directory.relative_to(repo).as_posix() or '.'}: {refused}")
    return (f", dependencies installed by this harness with `{put_in}` in "
            f"{directory.relative_to(repo).as_posix() or 'the repository root'}"), ""


def node_choice(repo: Path, answer: Resolved,
                installed: list[tuple[str, Path]]) -> node_version.Choice:
    """The node this repository is measured on. ONE choice, for both indicators.

    A ROW IS ONE REPOSITORY AND A READER ASSUMES ONE MACHINE STATE. L1.20 began taking the
    oldest installed node that can shuffle for a project pinning nothing, so that node's own
    test runner could be ordered at all, and L1.19 kept taking the ambient node: on bigvps
    that is 24.22.2 against 22.23.4, measured 2026-11-12. Two numbers on one row from two
    runtimes, with each indicator naming its own and nothing saying they differ, is the
    install-and-measurement asymmetry one level in. `run_panel` settled the same argument in
    the same words when it began passing the chosen node to the analyzer: a suite installed
    under one node has to run under it, and passing one and not the other installs with the
    project's runtime and tests with the host's.

    KEYED ON THE WHOLE TREE, not on the targets one indicator happens to measure. L1.19 takes
    the strongest group that declares a suite and L1.20 takes the first place it can shuffle,
    and those are not always the same package, so asking each about its own slice would let
    the two diverge again on a monorepo that declares both vitest and node's own runner.

    What this does not do is override a pin. An unpinned project permits any node, so raising
    it to one that can answer both questions measures what the project ships; a project that
    names a version keeps it, and keeps whatever refusal follows. See
    `node_version.able_to_shuffle`.

    `installed` is handed in rather than read here, for the third time today that this
    package's own test caught the alternative: a function that reaches for what it needs can
    only be exercised by replacing a name inside the module, and something the code reaches
    for should be handed in. The two indicators read the machine's installs at their
    boundary and pass them.
    """
    engines = (answer["manifest"].get("engines") or {}).get("node") or ""
    declared = js_targets._declared(repo, answer["manifest"], answer["names"],
                                    answer["installed"], answer["called"], answer["others"])
    runners = {target["runner"] for group in declared for target in group}
    # One list of installs for the whole decision, not one for the pin and another for the
    # shuffle: `for_repo` reads the machine itself, and resolving the pin against the real
    # machine while adjusting it against a handed-in list is one fact with two sources.
    chosen = node_version.for_repo_against(repo, engines, installed)
    if js_targets.NODE_RUNNER not in runners:
        return chosen
    return node_version.able_to_shuffle(chosen, js_targets.NODE_RANDOMIZE_FROM, installed)


def _too_old_to_shuffle(running: str) -> str:
    """Why node's own runner cannot be ordered under the node that will run it, and nothing
    when it can.

    Measured 2026-11-11 on node 18, 20, 22, 24 and 26: `--test-randomize` is "bad option" up
    to 22, accepted from 24, and shuffles on 26. The version is read from the probe rather
    than from the project's pin, because the pin is what the project asked for and the probe
    is what it got."""
    major, _unknown = js_supply.major_in(json.dumps({"version": running.lstrip("v")}), "node")
    if major is None:
        return (f"determinism needs node {js_targets.NODE_RANDOMIZE_FROM} or newer to shuffle "
                f"node's own test runner, and the node that ran reported {running!r}")
    if major < js_targets.NODE_RANDOMIZE_FROM:
        return (f"node's own test runner takes --test-randomize from node "
                f"{js_targets.NODE_RANDOMIZE_FROM} and this run is on {running}")
    return ""
