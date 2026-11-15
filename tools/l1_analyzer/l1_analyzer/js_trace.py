"""Runtime harness for L1.19 / L1.20 on JavaScript / TypeScript repositories - the
Node counterpart to pytest_trace, rust_trace and go_trace. One module serves both the
`javascript` and `typescript` registry keys: V8 coverage and the Node test runners are
language-level, not dialect-level.

- **L1.19 decision-space coverage**: branch coverage from the project's own runner where
  this harness can drive one and from c8 (V8's built-in coverage) otherwise, read from the
  `json-summary` report all three write. The details string names which one measured.
- **L1.20 test determinism**: the project's own runner re-run five times in a shuffled order
  with a distinct seed, counting the runs where the whole suite passes. Three runners are
  driven, each differently. vitest shuffles itself (`--sequence.shuffle --sequence.seed`).
  jest's file order is shuffled by the sequencer `js_supply` writes, because nothing on
  jest's command line will. node's own runner takes `--test-randomize --test-random-seed`
  from node 24, in NODE_OPTIONS, so the project's own test command runs unchanged with only
  the order altered. A project on any other runner reports n/a naming every runner the tree
  declared.

A REPOSITORY IS A TREE OF MANIFESTS, not one manifest, and the root is not privileged in any
of the three questions this asks of it. `_declared` reads where a suite is declared - the root
script, a root config named after a runner, the other manifests, a root `vite.config.*`, a
runner's config beside another manifest - and `runner_of` reads which runner each one will
use, from its own manifest, the config beside it and what is installed near it. A root with no
package.json at all is still a repository with suites below it. Those three are what 58 of the
75 TypeScript rows of the Paper A panel were refused by in November 2026.

Directory-insensitive by construction: commands run in the directory whose own manifest
declared the suite, with that directory's `node_modules/.bin` on PATH, under the node the
project pinned in `.nvmrc`, `.node-version` or `engines.node` and `node_version` resolved out
of this machine's fnm or nvm installs. Following the shared discipline, each path returns an
explicit *not measured* reason rather than a guessed number, and runs the project's
(untrusted) suite in a new process group with a hard timeout. `runtime_override` is accepted
for a uniform harness signature and ignored: the project's own pin names the runtime.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Literal, TypedDict

from l1_analyzer import disclosure, js_supply, js_targets, node_version, toolchain
from l1_analyzer.boundary import boundary
from l1_analyzer.pytest_trace import (
    PUBLISHED_SEEDS,
    L1Result,
    _first_line,
    _na,
    _run_untrusted,
    coverage_verdict,
    determinism_tally,
    panel_seeds,
)


# The default `npm init` test script; a real command, but it runs no tests.
class Branches(TypedDict):
    """The branch counts a coverage report carries: how many there are and what share was
    covered.

    Both are numbers and both were read through a mapping of anything to anything, so
    turning them into a number was an assumption at every site."""

    total: int
    covered: int
    pct: float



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




# ---------------------------------------------------------------------------
# L1.19 decision-space coverage (branch coverage via c8 / V8)
# ---------------------------------------------------------------------------

def _line_totals(summary: object) -> tuple[int, int] | None:
    """(covered, total) LINES from c8's json-summary `total.lines`, or None when absent.

    Read by subscript on the same block the branch pair comes from, so a schema change shows
    up as an absence rather than as a zero."""
    if not isinstance(summary, dict):
        return None
    lines = (summary.get("total") or {}).get("lines") if isinstance(summary.get("total"), dict) else None
    if not isinstance(lines, dict):
        return None
    covered, total = lines.get("covered"), lines.get("total")
    if not isinstance(covered, int) or not isinstance(total, int):
        return None
    return covered, total


def _files_in(summary: object) -> int:
    """How many files a json-summary measured. `total` is the report's own row, not a file.

    Read because an empty report and a tree with no branches are different findings, and the
    second was published for the first."""
    return len([key for key in summary if key != "total"]) if isinstance(summary, dict) else 0


def _coverage_verdict(branches: Branches | None, returncode: int, runtime: str,
                      timeout_seconds: float, how: str, said: str,
                      lines: tuple[int, int] | None, a_test_ran: bool | None) -> L1Result:
    """L1.19 from a finished run and c8's branch totals. No I/O, so it can be asserted.

    Extracted because it could not be reached otherwise. `decision_space_coverage` probes node,
    probes c8, wraps the command in nvm, opens a temp directory, reads the summary and decides
    the band inside one function, so the band table below was only ever provable through a fake
    that wrote the very summary file the module then read back.

    The timeout is decided first, before any total is touched: a killed run wrote no summary,
    so the caller has nothing to hand over. That absence is None, matching the Java and C#
    verdicts, which is what it is in every language here. An empty mapping under a
    declaration promising three numbers writes the one call that means "nothing was read"
    as a report that has lost its fields.

    `branches` is read by subscript. c8 writes `total`, `covered`, `skipped` and `pct` into
    every json-summary report it produces, and a summary missing them is a schema change rather
    than a tree with no branches. Defaulting the miss to zero would file that schema change
    under the answer written for an empty tree, which is the one thing this module must not do.
    """
    if returncode == 124:
        return _na("test suite timed out before coverage could be measured"
                   + disclosure.timeout_note(timeout_seconds))
    if branches is None:
        return _na("the coverage run wrote no summary to read")
    if int(branches["total"]) == 0:
        return _na("no enumerable decision branches found in the measured tree")
    # THE SHARED SENTENCE, as seven of the nine languages already print it. This one built
    # its own, so it published a percentage and threw away the counts the report had handed
    # it, and it named c8 whatever had actually measured the run. A reader comparing a
    # JavaScript figure with a Java one was comparing two shapes.
    return coverage_verdict(
        covered=int(branches["covered"]), total=int(branches["total"]),
        returncode=returncode, timeout_seconds=timeout_seconds,
        no_report="the coverage run wrote no summary to read",
        nothing_to_cover="no enumerable decision branches found in the measured tree",
        how=how, toolchain=runtime, said=said, lines=lines, a_test_ran=a_test_ran)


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


# How each runner is asked for coverage, and what to call the thing that produced the numbers.
#
# C8 CANNOT SEE A VITEST SUITE, which is why this table exists. c8 wraps a command and reads
# V8's coverage of the process it started; vitest runs the tests in workers, so c8 measured the
# runner and reported zero branches. Every JavaScript and TypeScript repository audited with
# execution on was told "no enumerable decision branches found in the measured tree", which
# reads as a fact about their code and was a fact about the harness. Measured 2026-09-23 on a
# three-file vitest project: c8 reported 0 branches and vitest's own provider reported 2.
#
# Both runners write the same `coverage-summary.json` c8 writes, so only the command
# changes, and every route is that command waiting for the two directories only its own run
# can name: where the report goes, and where the counters live while it runs.
_Build = Callable[[Path, Path], list[str]]

_COVERAGE_ROUTES: dict[str, tuple[_Build, str]] = {
    # VITEST THROWS THE REPORT AWAY WHEN A TEST FAILS, unless asked not to: its
    # `coverage.reportOnFailure` is false by default, so one failing test in a suite of five
    # hundred leaves no report and the row reads "coverage produced no data". portainer,
    # 2026-11-11: 22 test files passed, one failed, no report; with the flag, 1315 of 3268
    # branches, which the passing tests really took. jest and c8 need no such flag.
    "vitest": (lambda reports, _tmp: [
        "npx", "--no-install", "vitest", "run", "--coverage",
        "--coverage.provider=v8", "--coverage.reporter=json-summary",
        "--coverage.reportOnFailure",
        f"--coverage.reportsDirectory={reports}"],
        "vitest v8 coverage"),
    "jest": (lambda reports, _tmp: [
        "npx", "--no-install", "jest", "--coverage",
        "--coverageReporters=json-summary", f"--coverageDirectory={reports}"],
        "jest coverage"),
}


def c8_route(test_cmd: str, program: Path) -> tuple[_Build, str]:
    """The route for a project on any other runner, or on none this harness recognises: wrap
    whatever the project calls its test command. The only route that needs c8.

    The command is text rather than text-or-nothing, because there is no c8 run without one:
    `shlex.split(None or "")` is an empty command line, and c8 asked to wrap nothing exits
    cleanly and publishes the empty tree as a project with no branches.

    c8 is named by the path this harness installed it at, not by a bare `c8` for npx to
    resolve out of the project. `npx --no-install c8` printed "npx canceled due to missing
    packages and no YES option" on four panel rows, which reads as a refusal by npx and was
    this harness's own install having failed seconds earlier.

    THE COMMAND GOES TO A SHELL, because a test script is shell and not an argument list.
    socket.io's packages write `npm run compile && npm run format:check && npm run
    test:default`, and `shlex.split` hands npm the words `run compile && npm run ...` as
    arguments to `npm run`: twelve of its packages, and chrome-devtools-mcp, vite, lobehub
    and payload, were measured as whatever that mangled command did. npm runs its scripts
    through `sh -c` for the same reason."""
    return (lambda reports, tmp: [
        str(program), "--reporter=json-summary", f"--reports-dir={reports}",
        f"--temp-directory={tmp}", "bash", "-c", test_cmd], "c8 branch counters (V8)")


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
    return {"PATH": os.pathsep.join([*pinned,
                                     *(str(one) for one in js_supply.bin_paths(repo, directory)),
                                     os.environ.get("PATH", "")])}


# The flags that choose WHICH SUITE a runner runs. Both runners spell them the same way, and
# a run without them is a run over a different set of files: react-hook-form writes
# `jest --config ./scripts/jest/jest.config.js`, and a bare jest discovered the playwright
# specs under `e2e/` that the project's own config excludes, failed them, and reported zero
# branches (2026-11-11). Nothing else is passed through - a project's reporter, bail or watch
# flag is about how it reads its own output, and `--watch` would never return.
_SUITE_FLAGS = ("--config", "-c", "--project", "--dir", "--root")


def suite_flags(test_cmd: str | None) -> list[str]:
    """The project's own suite-selecting flags, to hand its runner alongside this harness's.

    Read from the command the project wrote, in the spelling it wrote them, so a config path
    stays relative to the directory the project runs its suite from."""
    if test_cmd is None:
        return []
    words = shlex.split(test_cmd)
    passed: list[str] = []
    for place, word in enumerate(words):
        if word.split("=")[0] in _SUITE_FLAGS:
            passed.append(word)
            if "=" not in word and place + 1 < len(words):
                passed.append(words[place + 1])
    return passed


def _a_test_ran(runner: str | None, returncode: int, output: str) -> bool | None:
    """Whether the output shows a test executing, for the shared verdict's refusal.

    The same question `_unwitnessed` below asks, answered as the predicate the shared
    `coverage_verdict` now takes rather than as a sentence appended to a published number.
    Its docstring asked for this: the warning existed "until that function can be given a
    ran_tests predicate", and it has been.

    None, not True, when the run exited cleanly or the runner reported its own coverage,
    because in those cases this reader is not the evidence and the number stands on the
    route's own terms. False only when a failing run produced no runner summary at all, which
    is chrome-devtools-mcp: its build died and c8 counted the build script.
    """
    if returncode == 0 or runner in _COVERAGE_ROUTES:
        return None
    if any(marker in output for markers in _RAN_MARKERS.values() for marker in markers):
        return True
    return False


def _unwitnessed(runner: str | None, returncode: int, output: str) -> str:
    """The warning a c8 number owes its reader when nothing in the output says a test ran.

    C8 WRAPS A COMMAND AND COUNTS WHATEVER EXECUTES. chrome-devtools-mcp's test command is
    `npm run build && node scripts/test.js`, the build is a gn/ninja Chromium build, and gn
    is not on this machine: the build died and c8 counted the build script. The row read
    43.8% and Slop, over 16 branches, about a project whose suite never started.

    The shared `coverage_verdict` has no way to refuse that: it asks whether a report was
    written and what share it covered, not whether a test ran. So this names the doubt beside
    the number until that function can be given a `ran_tests` predicate, the way
    `determinism_tally` already takes one."""
    if returncode == 0 or runner in _COVERAGE_ROUTES:
        return ""
    if any(marker in output for markers in _RAN_MARKERS.values() for marker in markers):
        return ""
    return (", and no test runner's own summary appeared in the output, so whether the suite "
            "ran before the command failed is unknown")


def _instead_of(runner: str | None, test_cmd: str | None) -> str:
    """The note a result owes its reader when the suite was not run the way the project
    runs it, and empty when it was.

    A runner route asks the runner for coverage itself, which is what the project does when
    its test script IS the runner: lossless-cut writes `vitest`, docusaurus `vitest run`.
    Not so when the script is a task runner with arguments of its own: quill writes
    `run-s test:*`, two vitest runs with two configs, and the 84 of 128 branches measured
    there came from vitest's default discovery (2026-11-11).

    ARGUMENTS COUNT AS A DIFFERENT COMMAND. react-hook-form writes
    `jest --config ./scripts/jest/jest.config.js`, and this harness drove a bare jest, which
    discovered the playwright specs under `e2e/` that the project's config excludes and
    reported them as failures. The first word matching was the whole test until 2026-11-11,
    so that row said nothing about having run a different suite."""
    if test_cmd is None or runner is None or runner == js_targets.NODE_RUNNER:
        return ""
    words = shlex.split(test_cmd)
    # `run` is vitest's own word for "once rather than watching", which is what this harness
    # asks for anyway, so a project writing `vitest run` is a project this harness obeys.
    if words and words[0] == runner and not [word for word in words[1:] if word != "run"]:
        return ""
    return f", driven as {runner} rather than by the project's own `{test_cmd[:80]}`"


class Unmeasured(TypedDict):
    """One target that produced no coverage, and why not."""
    ok: Literal[False]
    why: str
    timed_out: bool


class Measured(TypedDict):
    """One target's finished run, with the counts its report carried.

    `files` is how many files the report named. It reaches the details line beside the
    branch counts because the two together are the only way to see that a share was taken
    over a corner of the tree: apache/echarts published 17 of 25 branches from a project
    whose L1.18 enumerated 6,973 decision points across 605 files (2026-11-12), because its
    own jest config sets `rootDir` to `test/ut` and names no `collectCoverageFrom`. A report
    with no file at all is already refused above; a report with one file published a figure
    about a project."""
    ok: Literal[True]
    branches: Branches
    lines: tuple[int, int] | None
    files: int
    returncode: int
    how: str
    said: str
    # Whether THIS run's own output showed a test executing. Decided where the output is,
    # which is the run that produced it: the caller used to ask that question of `said`, and
    # `said` is the tail. `disclosure.tail` keeps the last few lines, so a runner's summary
    # printed above an error that followed it is not in there, and the answer came back "no
    # test ran" for a suite that had run. thedotmack/claude-mem, 2026-11-13: L1.20 recorded
    # one clean run of node's own runner and L1.19 said no test ran, over the same tree.
    # earendil-works/pi is the same disagreement, with vitest's "Test Files 2 failed |
    # 3 passed" in the output and an npm error in the tail.
    witnessed: bool | None


# The words a run uses when the coverage tool instrumented nothing, kept in one place because
# the retry below turns on them. A sentence two functions spell for themselves is a sentence
# that drifts, and this one decides whether a second run happens.
_NAMED_NO_FILE = "names no file at all"


def _driven(repo: Path, target: js_targets.Target) -> str | None:
    """The runner this run will drive itself, or nothing when it has to wrap the project's own
    command in c8 instead.

    A RUNNER THIS HARNESS DRIVES HAS TO BE INSTALLED WHERE THE SUITE RUNS.
    `js_targets.runner_of` reads what a manifest declares before what is installed, which is
    the right way to NAME a runner and not enough to drive one. remotion-dev/remotion declares
    vitest in packages/convert and runs `bun test test`: `npx --no-install vitest run` printed
    "sh: 1: vitest: not found", and the row read "the suite did not run", which is a sentence
    about their project for a program this harness could not find. videojs/video.js went the
    same way from the root and Crosstalk-Solutions/project-nomad from `admin`, where npx tried
    to fetch vitest@5.1.0 off the registry instead. Three rows on 2026-11-12.

    `js_supply.uninstalled` asks the same question of the whole tree and lets a reading through
    as long as ONE target can run, which is how these three reached a route they could not
    take. This is the same question asked of the target that is about to run."""
    runner = target["runner"]
    if runner not in _COVERAGE_ROUTES:
        return None
    if (runner in js_supply.RESOLVABLE
            and js_supply.installed_at(repo, target["directory"], runner) is None):
        return None
    return runner


def _measure(repo: Path, target: js_targets.Target, choice: node_version.Choice,
             scratch: Path, timeout_seconds: float,
             wrap_in_c8: bool) -> Unmeasured | Measured:
    """Run one target's suite under coverage, writing its report under `scratch`, and read
    what it wrote.

    Tagged rather than returning counts that may be absent, because the caller adds these
    numbers to a total, and a total that absorbed an absence is a coverage figure over a
    tree nobody measured. `scratch` belongs to the whole measurement, so it is handed in."""
    runner = target["runner"]
    # TWO CASES, named, rather than a table read with a fallback. A runner this harness can
    # drive is asked for its own coverage; every other project, and every project on no runner
    # this harness knows, is wrapped in c8. The second is the answer for the rest of the world
    # rather than the default for a key nobody wrote a rule for.
    test_cmd = target["test_command"]
    # AND A DRIVABLE RUNNER HAS TO BE THERE, not merely declared. `js_targets.runner_of` reads
    # what a manifest declares before what is installed, which is right for naming the runner
    # and not enough for driving one. remotion-dev/remotion declares vitest in
    # packages/convert and runs `bun test test`: `npx --no-install vitest run` printed
    # "sh: 1: vitest: not found" and the row read "the suite did not run", which is a sentence
    # about their project for a program this harness could not find. videojs/video.js went the
    # same way from the root, and Crosstalk-Solutions/project-nomad from `admin`, where npx
    # tried to fetch vitest@5.1.0 off the registry instead. Three rows on 2026-11-12.
    #
    # c8 wraps the command the project actually runs, so it is the route this falls back to.
    # `js_supply.uninstalled` asks the same question of the whole tree and lets a reading
    # through as long as ONE target can run, which is why these three got this far.
    # `driven` is the runner this run will actually drive, and `runner` stays the one the
    # target declares. Every question below that used to ask the second one wanted the first:
    # which tool to supply, whether to add the project's own flags, whether the run was done
    # the project's way, and whether a c8 number needs the warning that nothing witnessed a
    # test. `supply` reads the runner to choose between c8 and vitest's provider, so asking it
    # for the provider of a vitest that is not installed is how these rows came to read
    # "no coverage tool supplied" with a c8 route sitting right there unused.
    # WHEN A RUNNER'S OWN COVERAGE INSTRUMENTS NOTHING, c8 COUNTS THE PROCESS INSTEAD.
    # react-hook-form runs 1,924 passing tests under its own jest config and neither of jest's
    # coverage providers reports a single file, because its `@swc/jest` transform does not
    # instrument (measured 2026-11-11). The row then said "no enumerable decision branches
    # found in the measured tree", which reads as a fact about their code. c8 counts what the
    # node process executes, so it needs the tests in that process: `--runInBand` is added for
    # jest, which runs every test it would otherwise fork workers for, in order, in one
    # process. The suite is not narrowed, and the caller says in `how` that this happened.
    driven = None if wrap_in_c8 else _driven(repo, target)
    if driven is not None:
        build, how = _COVERAGE_ROUTES[driven]
    elif test_cmd is None:
        # c8 wraps a command and there is none to wrap. Refused here rather than reached
        # with an empty command line, which would run c8 against nothing and report the
        # empty tree as a project with no branches.
        return {"ok": False, "timed_out": False,
                "why": (f"{target['found']} names no test command to wrap and no runner this "
                        f"harness can drive (detected {runner or 'none'})")}
    else:
        whole_command = test_cmd
        if wrap_in_c8 and runner == "jest":
            whole_command = f"{test_cmd} --runInBand"
        build, how = c8_route(whole_command, js_supply.c8_program(repo))
        if wrap_in_c8:
            how = (f"{how}, because {runner} reported coverage over no file at all, so the "
                   "project's own command was counted by c8 instead")
        elif runner in _COVERAGE_ROUTES:
            how = (f"{how}, because {runner} is declared in {target['found']} and installed "
                   "in no node_modules a run there would read")
    # The tool this route needs goes in before the route runs, rather than the project being
    # refused for not having it. "needs c8 for coverage (npm i -D c8)" was advice to the
    # project's maintainers printed in place of a measurement.
    environment = _run_env(repo, target["directory"], choice)
    put_in, unsupplied = js_supply.supply(
        repo, target["directory"], driven,
        lambda command, seconds: _run_untrusted(_wrap(repo, command), cwd=repo,
                                                env=environment, timeout_seconds=seconds),
        timeout_seconds)
    if unsupplied:
        return {"ok": False, "timed_out": False,
                "why": f"no coverage tool supplied: {unsupplied}"}
    if put_in is not None:
        how = f"{how}, {put_in} supplied by this harness"
    how = f"{how}{_instead_of(driven, test_cmd)}"
    reports = scratch / "reports"
    # The project's own config goes on the line with ours WHEN THIS HARNESS DRIVES THE RUNNER:
    # without it the runner discovers a different set of files, and the number is about a
    # suite the project does not run. The c8 route already carries the project's whole
    # command, flags and all, so adding them again would pass them twice.
    own = suite_flags(test_cmd) if driven is not None else []
    command = build(reports, scratch / "counters") + own
    run = _run_untrusted(_wrap(repo, command), cwd=target["directory"], env=environment,
                         timeout_seconds=timeout_seconds)
    said = plain(disclosure.tail(run.stdout, run.stderr))
    printed = plain((run.stdout or "") + (run.stderr or ""))
    witnessed = _a_test_ran(driven, run.returncode, printed)
    how = f"{how}{_unwitnessed(driven, run.returncode, printed)}"
    if run.returncode == 124:
        return {"ok": False, "timed_out": True, "why": said}
    # c8 writes the summary for every file that ran, even when some tests fail. No summary
    # means the suite did not build or ran no tests: n/a with the reason, never a 0.0 that
    # reads as real-but-terrible coverage (a silent failure is a lie).
    summary = js_supply.file_text(reports / "coverage-summary.json")
    if summary is None:
        return {"ok": False, "timed_out": False,
                "why": (f"coverage produced no data in {target['found']} "
                        f"(test command exit {run.returncode}): {said}")}
    try:
        whole = json.loads(summary)
        branches = whole["total"]["branches"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return {"ok": False, "timed_out": False,
                "why": f"the coverage summary from {target['found']} had no branch totals"}
    # A REPORT WITH NO FILE IN IT IS NOT A TREE WITH NO BRANCHES. A json-summary carries one
    # entry per measured file beside its `total`, so an empty one says the coverage tool
    # instrumented nothing. react-hook-form, 2026-11-11: its own config runs 1,924 tests and
    # neither of jest's coverage providers reports a single file, because its `@swc/jest`
    # transform does not instrument. The row said "no enumerable decision branches found in
    # the measured tree", which reads as a fact about their code.
    if _files_in(whole) == 0:
        return {"ok": False, "timed_out": False,
                "why": (f"the coverage report from {target['found']} {_NAMED_NO_FILE}, so "
                        f"nothing in the tree was instrumented (test command exit "
                        f"{run.returncode}): {said}")}
    return {"ok": True, "branches": branches, "lines": _line_totals(whole),
            "files": _files_in(whole), "returncode": run.returncode, "how": how,
            "said": said, "witnessed": witnessed}


def totalled(measured: list[Measured]) -> Branches:
    """The branch counts of every target that produced some, added up.

    A monorepo is several runs and the indicator publishes one share, so the share is
    computed from the summed counts: a package with four branches must not weigh as much as
    one with four hundred."""
    covered = sum(int(one["branches"]["covered"]) for one in measured)
    total = sum(int(one["branches"]["total"]) for one in measured)
    return {"covered": covered, "total": total,
            "pct": 0.0 if total == 0 else round(100.0 * covered / total, 2)}


def _summed_lines(measured: list[Measured]) -> tuple[int, int] | None:
    """The line counts every target reported, added up, or nothing when none reported."""
    reported = [one["lines"] for one in measured if one["lines"] is not None]
    return (sum(pair[0] for pair in reported),
            sum(pair[1] for pair in reported)) if reported else None


def _measurable(repo: Path, pkg: js_targets.Manifest,
                answer: Resolved) -> list[js_targets.Target]:
    """The places L1.19 will measure: the strongest group that declares a suite, unless
    nothing in it has a runner this harness can ask for coverage, in which case the first
    place in the tree that does.

    C8 CANNOT SEE INTO A TASK RUNNER THAT SPAWNS ITS OWN PROCESSES. styled-components' root
    test script is `pnpm run test:web && pnpm run test:native && pnpm run test:types`, and
    wrapping it in c8 measured 4 branches and 53 lines of a 50,000-line project, which
    published as 100% and Healthy (2026-11-11). Its jest is two directories down and
    measures the suite itself. A package of a monorepo is a smaller claim than the
    repository, and the details line says which package it is; a number from four branches
    of somebody's shim scripts is not a smaller claim, it is a wrong one."""
    strongest = js_targets._targets(repo, pkg, answer["names"], answer["installed"],
                                    answer["called"], answer["others"])
    if any(one["runner"] in js_targets.RUNNERS for one in strongest):
        return strongest
    drivable, _looked = js_targets._drivable(repo, pkg, answer["names"],
                                             answer["installed"], answer["called"],
                                             answer["others"])
    return [drivable] if drivable is not None else strongest


def _other_places(repo: Path, pkg: js_targets.Manifest, answer: Resolved,
                  tried: list[js_targets.Target]) -> list[js_targets.Target]:
    """The strongest group that declares a suite somewhere the first attempt did not look.

    A GROUP THAT PRODUCED NO REPORT IS NOT A TREE WITH NO SUITE. socketio/socket.io declares
    mocha in twelve packages and its root test script is
    `npm run format:check && npm run compile && ...`: wrapped in c8 the format check exited
    non-zero, no test ran, and the row read "no test ran, so any coverage report describes
    what was loaded rather than what was tested" while twelve real suites sat unmeasured one
    directory down. earendil-works/pi is the same shape with fourteen packages, and its own
    L1.20 line says so: "one of the 14 places in this tree that declare a suite was shuffled,
    and the others never ran" (both 2026-11-12).

    `_measurable` already falls back when the strongest group has no runner this harness can
    drive. This is the other fallback: the group was measurable and measured nothing."""
    looked = {one["directory"] for one in tried}
    for group in js_targets._declared(repo, pkg, answer["names"], answer["installed"],
                                      answer["called"], answer["others"]):
        if {one["directory"] for one in group} - looked:
            return group
    return []


def _measure_all(repo: Path, targets: list[js_targets.Target], choice: node_version.Choice,
                 budget: float, scratch: Path, wrap_in_c8: bool) -> list[Unmeasured | Measured]:
    """Every target of one group, each with an equal share of that group's budget.

    One scratch directory per target, because two runs writing one report directory leave one
    report and the second would be read as the first package's coverage. `scratch` is handed
    in rather than made here: the temporary directory belongs to the whole measurement, which
    may now make two attempts, and a function that both obtains and decides is the shape the
    L1.21 clause names."""
    return [_measure(repo, target, choice, scratch / str(number),
                     budget / len(targets), wrap_in_c8=wrap_in_c8)
            for number, target in enumerate(targets)]


def _witnessed_across(measured: list[Measured]) -> bool | None:
    """Whether any of a group's runs saw a test execute, from what each run read of its own
    output rather than from the tails the caller kept.

    ONE RUN THAT SAW A TEST IS A TEST THAT RAN. A monorepo's packages are measured in several
    runs, and the question the shared verdict asks is whether the number it is about came
    from code a test exercised. So True wins over False: a package whose suite failed to
    start does not unsee the package whose suite ran.

    None stays None, which is the answer when nothing here is the evidence: the run exited
    cleanly, or the runner reported its own coverage. See `_a_test_ran`."""
    answers = [one["witnessed"] for one in measured]
    if True in answers:
        return True
    if False in answers:
        return False
    return None


def _declares_nothing(repo: Path, answer: Resolved) -> str:
    """The sentence for a repository that declares no suite anywhere this harness looks.

    It names all four places, because the reader's next question is which one they should
    have written in, and because a row claiming a project has no tests has to be able to
    show what it read to say so.

    AND IT NAMES THE OTHER MANIFESTS RATHER THAN COUNTING THEM. "none of the 2 other
    package.json in the tree" is a number the reader cannot check: KeygraphHQ/shannon's row
    said it, and whether those two are packages with suites or a pair of config stubs is the
    whole question. Naming them also makes the opposite case readable: anthropics/claude-code
    said "none of the 0 other package.json", which is a sentence about a root manifest in a
    repository that holds no package.json at all (verified 2026-11-13 at d37e4dcb, zero
    manifests and no file named after any test runner), and the zero was the only clue.

    The first three are named in full and the rest counted, because a monorepo with 40
    packages would otherwise print 40 paths into a row somebody has to read."""
    others = [f"{one['path'].parent.relative_to(repo).as_posix()}/package.json"
              if one["path"].parent != repo else "package.json"
              for one in answer["others"]]
    if not others:
        where = "and the tree holds no other package.json"
    else:
        named = ", ".join(others[:3])
        rest = f" and {len(others) - 3} more" if len(others) > 3 else ""
        where = f"and neither does {named}{rest}"
    return f"{answer['root_said']}, no vitest or jest config lies at the root, {where}"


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


# The least time a target can be given and still be measured: a cold runner start, a build
# and a small suite. Thirty declared suites on a 900-second budget is thirty 30-second runs,
# which is thirty timeouts this harness arranged and published as a finding about them.
_LEAST_SHARE = 180.0


def affordable(targets: list[js_targets.Target],
               timeout_seconds: float) -> list[js_targets.Target]:
    """As many targets as the budget can give a real share to, and never none."""
    return targets[:max(1, int(timeout_seconds // _LEAST_SHARE))]


def decision_space_coverage(repo: Path, timeout_seconds: float, runtime_override: str | None) -> L1Result:
    """L1.19 for JS/TS: branch coverage, from the project's own runner where this harness can
    drive one and from c8 otherwise. Bands match the spec: >90% Healthy, 60-90% Not Healthy,
    <60% Slop. `runtime_override` is accepted for a uniform harness signature and ignored:
    `node` on PATH is the runtime.

    A monorepo declares its suites in its packages, so there may be several targets. Each
    gets an equal share of the timeout, their branch counts are added, and the details line
    says how many produced a report. Dividing the budget rather than spending it in path
    order keeps the answer from being whichever packages sort first."""
    answer = _toolchain(repo)
    if answer["ok"] is False:
        return answer["refusal"]
    pkg = answer["manifest"]
    declared = _measurable(repo, pkg, answer)
    if not declared:
        return _na(_declares_nothing(repo, answer))
    choice = node_choice(repo, answer, node_version.installs())
    # SOMEWHERE ELSE TO LOOK COSTS HALF THE BUDGET, AND ONLY WHEN THERE IS SOMEWHERE. A
    # monorepo whose root script produced no report gets a second attempt over the packages
    # that declare their own suites, so the budget is split in two rather than spent twice:
    # socket.io's twelve packages and pi's fourteen were never tried, because the root
    # command this harness wrapped exited non-zero before any test ran.
    elsewhere = _other_places(repo, pkg, answer, declared)
    share = timeout_seconds / 2 if elsewhere else timeout_seconds
    targets = affordable(declared, share)
    # Half of that at most on an install, so a project whose dependencies were missing
    # still has a suite run left to measure.
    put_in, refused = _depend(repo, targets, choice, share / 2)
    if refused:
        return _na(refused)
    runtime = f"{_runtime_name(repo, choice, timeout_seconds)}{put_in}"
    with tempfile.TemporaryDirectory(prefix="l1-jscov-") as box:
        scratch = Path(box)
        runs = _measure_all(repo, targets, choice, share, scratch / "declared",
                            wrap_in_c8=False)
        measured = [one for one in runs if one["ok"] is True]
        instead = ""
        # A REPORT THAT NAMED NO FILE IS WORTH A SECOND RUN, down the other route. The runner
        # drove the suite and its own coverage saw nothing, which is react-hook-form's
        # @swc/jest transform rather than a project with no branches, so c8 counts the same
        # command instead. Half of this group's share: the first run spent the other half.
        if not measured and any(_NAMED_NO_FILE in one["why"] for one in runs
                                if one["ok"] is False):
            runs = _measure_all(repo, targets, choice, share / 2, scratch / "c8",
                                wrap_in_c8=True)
            measured = [one for one in runs if one["ok"] is True]
        if not measured and elsewhere:
            first = targets
            targets = affordable(elsewhere, share)
            put_in, refused = _depend(repo, targets, choice, share / 2)
            if not refused:
                runs = _measure_all(repo, targets, choice, share, scratch / "elsewhere",
                                    wrap_in_c8=False)
                measured = [one for one in runs if one["ok"] is True]
                if measured:
                    # The reader is owed the fact that the number is not from where the
                    # project points: the root script is what the project runs, and this is
                    # not it.
                    instead = (f", after {first[0]['found']} produced no report, so the "
                               f"{len(targets)} place(s) below it that declare their own "
                               "suites were measured instead")
                    declared = elsewhere
    if not measured:
        unmeasured = [one for one in runs if one["ok"] is False]
        if any(one["timed_out"] for one in unmeasured):
            # The shared verdict names no instrument for a run that timed out, because a
            # killed run did not get to use one. The empty string is what it reads.
            return _coverage_verdict(None, 124, runtime, timeout_seconds, "",
                                     " | ".join(one["why"] for one in unmeasured[:2]), None,
                                     a_test_ran=None)
        # The pin goes on a refusal as well as on a measurement. A suite that will not build
        # because it is running on the wrong node says so in its own words most of the time,
        # and the reader has to be able to see the version it asked for beside them.
        return _na("; ".join(one["why"] for one in unmeasured[:2])
                   + (node_version.note(choice) if choice["why"] else ""))
    how = ", ".join(sorted({one["how"] for one in measured}))
    # HOW MUCH OF THE TREE THE INSTRUMENT SAW, beside the share it measured. Both numbers
    # come from the same report and only the pair is readable: apache/echarts published 17
    # of 25 branches over 7 files of a 605-file project, because its own jest config roots
    # coverage at `test/ut` (2026-11-12). The share is true of what was instrumented and
    # says nothing on its own about which part of the project that was.
    how = f"{how}, over the {sum(one['files'] for one in measured)} files it instrumented{instead}"
    # Where it was measured, said only when that is not simply this repository. A note on
    # every result is one a reader learns to skip.
    if len(declared) > 1:
        how = f"{how} in {len(measured)} of {len(declared)} package.json that declare a suite"
        if len(targets) < len(declared):
            how = (f"{how}, the {len(targets)} a {timeout_seconds:.0f}s budget could give "
                   f"{_LEAST_SHARE:.0f}s each")
    elif targets[0]["directory"] != repo:
        how = f"{how} in {targets[0]['found']}"
    # The worst exit, not the first: one package's failing suite is still a measurement, and
    # the sentence has to say the suite did not pass cleanly.
    worst = max(one["returncode"] for one in measured)
    witnessed = _witnessed_across(measured)
    verdict = _coverage_verdict(totalled(measured), worst,
                                runtime, timeout_seconds, how,
                                " | ".join(one["said"] for one in measured[:2] if one["said"]),
                                _summed_lines(measured), a_test_ran=witnessed)
    # A SHARE OVER SOME OF A TREE'S SUITES IS NOT A SHARE OVER THE TREE, and the band is what
    # claims it is. 68 per cent over 25 branches of one package reads in a column of bands
    # exactly like 68 per cent over the repository, and the sentence saying which never gets
    # read. So the counts and the share stay and the grade goes. Nothing changes for the
    # ordinary repository, which declares its suite in one place and has it measured there.
    return unbanded(verdict, [
        f"{len(measured)} of the {len(declared)} places in this tree that declare a suite "
        "produced a report, and the share is over those"] if len(measured) < len(declared)
        else [])


# ---------------------------------------------------------------------------
# L1.20 test determinism (shuffled-order runner re-runs)
# ---------------------------------------------------------------------------

# A marker that the runner actually executed its suite, so a nonzero exit is read as test
# failures rather than the runner never running (missing binary, build error, no tests).
_RAN_MARKERS = {
    "vitest": ("Test Files", "Tests "),
    "jest": ("Tests:", "Test Suites:"),
    # node's own reporters: the spec one writes `ℹ tests 5`, the TAP one `# tests 5`.
    js_targets.NODE_RUNNER: ("ℹ tests ", "# tests ", "ℹ pass ", "# pass "),
}


def _suite_ran(runner: str, output: str) -> bool:
    return any(marker in output for marker in _RAN_MARKERS[runner])


# vitest prints "Tests  2 failed" and jest prints "Tests:  2 failed". A non-zero count is a
# test that failed; a non-zero exit code with no such count is the run itself.
_FAILING_COUNT = re.compile(r"[1-9]\d*\s+failed")

# node writes `ℹ fail 2` rather than `2 failed`, so its own count needs its own spelling or
# every failing node run reads as a broken build rather than as failing tests.
_NODE_FAILING = re.compile(r"(?:ℹ|#)\s*fail\s+[1-9]")


# What a runner's own output looks like when it is reporting a failure, strongest first: its
# summary count, the line it marks a failed file with, and the error it printed.
#
# "fail" ANYWHERE IN THE LINE WAS THE TEST UNTIL 2026-11-11, and portainer's row then quoted
# `✓ should show error notification when download fails 313ms` as its evidence of a failing
# run: a PASSING test whose name contains the word. Three of its five seeds cited a line with
# a tick on it, which reads as a harness that cannot tell a pass from a failure.
_FAILURE_LINES = (_FAILING_COUNT, _NODE_FAILING, re.compile(r"^\s*(FAIL|✗|×|✖|❯|⨯)\s"),
                  re.compile(r"\b(AssertionError|TypeError|ReferenceError|SyntaxError)\b"),
                  re.compile(r"^\s*Error:"))

# The colour a runner writes around its own words. It has to come off before a line is
# measured or published: a published row carrying \u001b[32m is unreadable, and a tick in
# green is a pass whatever the escape codes around it say.
_COLOUR = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def plain(text: str) -> str:
    """The text without the escape codes a runner coloured it with."""
    return _COLOUR.sub("", text)


def _failure_summary(output: str) -> str:
    """A line that names the failure, so a nonzero run surfaces a reason a reader can act on
    rather than a bare score."""
    lines = [plain(line).rstrip() for line in output.splitlines()]
    for pattern in _FAILURE_LINES:
        for line in lines:
            if pattern.search(line):
                return line.strip()[:200]
    return plain(_first_line(output))


def unbanded(verdict: L1Result, because: list[str]) -> L1Result:
    """The same verdict with its band removed, and the reasons said. No I/O, so it is a
    value.

    A BAND IS A CLAIM ABOUT THE WHOLE SUITE, and a reader scanning a column of bands never
    reads the sentence beside one. So a count taken over part of a repository's suites, or
    over fewer runs than the bands are defined across, keeps its count and loses its grade:
    5 of 5 shuffled runs of one package in a forty-package tree reads in that column exactly
    like 5 of 5 over the tree, and 1 of 1 from a repair pass reads like a clean determinism
    measurement where no determinism was measured.

    The value stays, because what happened is worth recording, and `because` names every
    reason the grade is missing so the row answers its own reader. An empty list leaves the
    verdict alone."""
    if not because:
        return verdict
    return {**verdict, "band": "n/a",
            "details": f"{verdict.get('details', '')}; no band, because "
                       f"{'; and '.join(because)}"}


def _why_unbanded(made: int, declared: int) -> list[str]:
    """Why an L1.20 count may not be graded, and nothing when it may.

    Two reasons, both of them measuring less than the band is defined over. Fewer runs than
    the published five is a repair pass, which asks only whether the suite executes. More
    declared suites than the one that was shuffled is a monorepo, where this indicator
    affords five runs of one package and the others never ran at all."""
    reasons = []
    if made < PUBLISHED_SEEDS:
        reasons.append(f"{made} of the published {PUBLISHED_SEEDS} randomized runs were "
                       "made, which is fewer than the bands are defined over")
    if declared > 1:
        reasons.append(f"one of the {declared} places in this tree that declare a suite was "
                       "shuffled, and the others never ran")
    return reasons


def _determinism_verdict(per_seed: list[tuple[int, str]], runner: str, runtime: str,
                         timeout_seconds: float, declared: int) -> L1Result:
    """L1.20 for JavaScript from every shuffled-order run. Only the words are here.

    The rules are in `pytest_trace.determinism_tally`, shared with four other languages
    since 2026-09-01. This module carried its own copy, and the note that left it out said
    three languages were not that shape. What this one actually needed was a word for what a
    timed-out attempt is called, because the shared rule said "a seed timed out" and a
    shuffled run is not a seeded one to a JavaScript reader.

    `declared` is how many places in the tree declared a suite, and it is required rather
    than defaulted: the band depends on it, and a caller that forgot to say would publish a
    grade over one package as a grade over the whole repository."""
    tallied = determinism_tally(
        per_seed,
        {"unit": "seed",
         "timed_out": "a randomized run timed out",
         "no_runs": "no shuffled-order runs were made; determinism not measured",
         "describe": f"shuffled-order {runner} runs passed cleanly (under {runtime})",
         "build_failed": f"the tests all passed and the run did not, under {runtime}"},
        lambda output: _suite_ran(runner, output),
        _failure_summary,
        lambda _returncode, _output: f"no {runner} tests executed under {runtime}",
        # Both runners print a failing count in their summary. A run that exits non-zero
        # with none of them is a run the runner itself did not call a test failure.
        lambda output: (_FAILING_COUNT.search(output) is not None
                        or _NODE_FAILING.search(output) is not None),
        timeout_seconds=timeout_seconds,
    )
    # A refusal has no count to grade and says why already, so it is left alone.
    if tallied["value"] == "n/a":
        return tallied
    return unbanded(tallied, _why_unbanded(len(per_seed), declared))


def test_determinism(repo: Path, runs: int, timeout_seconds: float, runtime_override: str | None) -> L1Result:
    """L1.20 for JS/TS: run the project's own runner `runs` times in a shuffled order with a
    distinct seed, counting the runs where the whole suite passes. Value is "passing/runs".
    Bands: 5/5 Healthy, 4/5 Not Healthy, <4/5 Slop. `runtime_override` is accepted for a
    uniform harness signature and ignored.

    A run that does not execute (missing runner, build error, no tests) is not a determinism
    result, so return n/a with the reason rather than a misleading 0/5. When the suite runs
    but some tests fail, the failing seeds' reasons are surfaced in details.

    A monorepo is measured in the first directory ANYWHERE IN THE TREE whose runner this
    harness can shuffle, named in the details line: five shuffled runs of every package in a
    forty-package repository is not affordable, and reading only the first declaration was
    what made 36 of 75 TypeScript rows say no runner was detected."""
    answer = _toolchain(repo)
    if answer["ok"] is False:
        return answer["refusal"]
    pkg = answer["manifest"]
    target, looked = js_targets._drivable(repo, pkg, answer["names"],
                                          answer["installed"], answer["called"],
                                          answer["others"])
    if target is None:
        return _na(_nothing_to_shuffle(repo, answer, looked))
    # Narrowed to a name the table has, before the table is read. `_RUNNERS.get(runner or "")`
    # turned "no runner detected" into a lookup of the empty string, so every line below
    # carried a name that could be nothing.
    runner = target["runner"]
    if runner is None or not js_targets.shuffleable(runner):
        return _na(_nothing_to_shuffle(repo, answer, looked))
    major, why_unknown = (js_supply.installed_major(repo, target["directory"], "jest")
                          if runner == "jest" else (None, ""))
    sequencer = js_supply.sequencer(repo) if runner == "jest" else None
    if runner == "jest" and sequencer is None:
        # Without the sequencer a jest run is five requests for the same order, and counting
        # five identical runs as a determinism score is the measurement this indicator is for.
        return _na("determinism needs jest's file order shuffled, and the sequencer this "
                   f"harness supplies could not be written into {js_supply.SUPPLY_DIR}")
    # The same choice L1.19 takes, by the same function, so one row never carries two
    # runtimes. See `node_choice`.
    choice = node_choice(repo, answer, node_version.installs())
    put_in, refused = _depend(repo, [target], choice, timeout_seconds)
    if refused:
        return _na(refused)
    running = _node_version(repo, choice, timeout_seconds)
    if runner == js_targets.NODE_RUNNER:
        # The one runner whose shuffle depends on the node that will run it rather than on a
        # package the project installed, so the refusal can only be written here.
        too_old = _too_old_to_shuffle(running)
        if too_old:
            return _na(f"{too_old} in {target['found']}")
    runtime = (f"{running}{_using_nvm()}{node_version.note(choice)}{put_in}"
               f"{_shuffled_by(runner, major, why_unknown)}")
    if target["directory"] != repo:
        runtime = f"{runtime}, in {target['found']}"
    runtime = f"{runtime}{_instead_of(runner, target['test_command'])}"
    environment = _run_env(repo, target["directory"], choice)
    per_seed: list[tuple[int, str]] = []
    # Fewer runs when a repair pass asks for fewer, by the shared reader every language
    # uses. `runs` is what the registration asks for and `panel_seeds` is what this pass is
    # prepared to spend; the verdict below withholds the band when it spent less.
    for seed in range(1, min(runs, panel_seeds()) + 1):
        shuffled, ordering = _shuffled_run(runner, seed, sequencer, major,
                                           target["test_command"])
        run = _run_untrusted(_wrap(repo, shuffled), cwd=target["directory"],
                             env={**environment, js_supply.SEED_VARIABLE: str(seed),
                                  **ordering},
                             timeout_seconds=timeout_seconds)
        # Decoloured before anything reads it: a marker this harness looks for can have an
        # escape code inside it, and a published row carrying \u001b[32m is unreadable.
        output = plain((run.stdout or "") + (run.stderr or ""))
        per_seed.append((run.returncode, output))
        # A run that timed out or never executed a suite ends the measurement, and nothing a
        # later seed could do would change that, so the remaining seeds are not spent. The
        # verdict names which of the two happened; this only stops the spending.
        if run.returncode == 124 or not _suite_ran(runner, output):
            break
    return _determinism_verdict(per_seed, runner, runtime, timeout_seconds,
                                len(looked))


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


def _shuffled_run(runner: str, seed: int, sequencer: Path | None, major: int | None,
                  test_cmd: str | None) -> tuple[list[str], dict[str, str]]:
    """One shuffled run: the command to run, and what to put in its environment.

    TWO WAYS OF ASKING FOR A SHUFFLE, named rather than tabled. vitest and jest take flags,
    so this harness drives them and says it drove them. node's own runner takes its flags in
    NODE_OPTIONS, which means the project's OWN command runs, unchanged, with nothing but the
    order altered - the closest this indicator gets to measuring the suite as published."""
    if runner != js_targets.NODE_RUNNER:
        return (js_targets.RUNNERS[runner](seed, sequencer, major) + suite_flags(test_cmd),
                {})
    return (["bash", "-c", test_cmd or ""],
            {"NODE_OPTIONS": f"--test-randomize --test-random-seed={seed}"})


def _shuffled_by(runner: str, major: int | None, why_unknown: str) -> str:
    """What actually got shuffled, so a reader is never left to assume more than happened.

    jest's two orders are shuffled by two different things and one of them depends on the
    version: the files by the sequencer this harness supplies, the tests inside each file by
    `--randomize`, which jest 26 to 28 refuse. A row that said only "shuffled-order jest
    runs" would be claiming the second on a project where only the first happened."""
    if runner == js_targets.NODE_RUNNER:
        return (", the project's own test command run with --test-randomize and a seed per "
                "run in NODE_OPTIONS")
    if runner != "jest":
        return ""
    if major is not None and major >= js_targets.JEST_RANDOMIZE_FROM:
        within = " and tests within each file by --randomize"
    elif major is not None:
        within = (f", tests within each file left in order (jest {major} refuses "
                  "--randomize)")
    else:
        within = (f", tests within each file left in order ({why_unknown}, so this harness "
                  "cannot tell whether --randomize exists)")
    return f", files ordered by the sequencer this harness supplied{within}"


def _saw(one: js_targets.Target) -> str:
    """What one place declared, for a refusal that has to name the real wall. A runner this
    harness cannot shuffle is named; a place where no runner could be named quotes the
    command instead, because `node scripts/test.mjs` is a fact about the project and "no
    runner" is a fact about this harness's vocabulary."""
    if one["runner"] is not None:
        return f"{one['runner']} in {one['found']}"
    if one["test_command"] is None:
        return f"no runner and no test command in {one['found']}"
    return f"`{one['test_command'][:60]}` in {one['found']}, which names no runner this " \
           "harness can shuffle"


def _nothing_to_shuffle(repo: Path, answer: Resolved,
                        looked: list[js_targets.Target]) -> str:
    """Why no suite in this repository can be run in a randomized order.

    It names every place that was read and the runner each one declared. "detected no
    recognized test runner in the root package.json" was the sentence on 36 panel rows, and
    on most of them a vitest or a jest sat two directories below the one place that sentence
    had looked at."""
    if not looked:
        return f"determinism needs a declared suite; {_declares_nothing(repo, answer)}"
    seen = ", ".join(_saw(one) for one in looked[:4])
    more = f" and {len(looked) - 4} more" if len(looked) > 4 else ""
    return ("determinism needs an order-randomizing runner (vitest --sequence.shuffle, or "
            f"jest with the sequencer this harness supplies); detected {seen}{more}")
