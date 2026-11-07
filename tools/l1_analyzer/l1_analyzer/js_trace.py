"""Runtime harness for L1.19 / L1.20 on JavaScript / TypeScript repositories - the
Node counterpart to pytest_trace, rust_trace and go_trace. One module serves both the
`javascript` and `typescript` registry keys: V8 coverage and the Node test runners are
language-level, not dialect-level.

- **L1.19 decision-space coverage**: branch coverage from c8 (V8's built-in coverage),
  read from c8's `json-summary` report (`total.branches.pct`). V8 tracks real branches,
  so this is the honest decision-space measure, and the details string names it.
- **L1.20 test determinism**: the project's own runner re-run five times with a shuffled
  order and a distinct seed, counting the runs where the whole suite passes. vitest
  (`--sequence.shuffle --sequence.seed`) and jest>=30 (`--seed`) are the runners this
  harness can drive; a project on any other runner reports n/a with the runner it detected.

Directory-insensitive by construction: commands run with `cwd=repo`, so the project's own
`node_modules` and `package.json` test script are used. When nvm is installed it is sourced
and `nvm use` runs in the repo, so `.nvmrc` selects the node version (nvm is shell-resident,
sourced from `$NVM_DIR/nvm.sh`, and cannot be found on PATH like a shim); without nvm the
ambient node is used. The resolved `node --version` is named in every measured result.
Following the shared discipline, each path returns an explicit *not measured* reason rather
than a guessed number, and runs the project's (untrusted) suite in a new process group with a
hard timeout. `runtime_override` is accepted for a uniform harness signature and ignored: the
project's own node (via nvm/.nvmrc when present) is the runtime, and it selects its own runner.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import tempfile
from pathlib import Path
from typing import Literal, TypedDict

from l1_analyzer import disclosure, toolchain
from l1_analyzer.boundary import boundary, text_or_empty
from l1_analyzer.pytest_trace import (
    L1Result,
    _first_line,
    _na,
    _run_untrusted,
    coverage_verdict,
    determinism_tally,
)

# The default `npm init` test script; a real command, but it runs no tests.
_NO_TEST_SCRIPT = "no test specified"


# The package manifest this module reads, and the branch counts a coverage report carries.
# Both were written `dict`, the least precise mapping the language has, with a string key.
class Manifest(TypedDict, total=False):
    """The project manifest this module reads, holding only the fields it asks for.

    `total=False` because a real manifest carries dozens of fields and this reads three: the
    scripts table, and the two dependency tables it checks a version in. Declaring the whole
    file would be a claim about somebody else's project."""

    scripts: dict[str, str]
    dependencies: dict[str, str]
    devDependencies: dict[str, str]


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


def _node_version(repo: Path, timeout_seconds: float) -> str:
    probe = _run_untrusted(_wrap(repo, ["node", "--version"]), cwd=repo, env={},
                           timeout_seconds=min(timeout_seconds, 30))
    return toolchain.named(probe.stdout, probe.returncode, unknown="an unknown node runtime")


def _runtime_name(repo: Path, timeout_seconds: float) -> str:
    """The Node runtime that ran, named so the result says which environment measured it.
    Under nvm the version is the one `.nvmrc` selected; the pin is appended for confirmation."""
    version = _node_version(repo, timeout_seconds)
    pin = pin_in(text_or_empty(repo / ".nvmrc"))
    pinned = f" (.nvmrc pins {pin})" if pin and pin != "no output" else ""
    return f"{version}{_using_nvm()}{pinned}"


def pin_in(text: str) -> str:
    """The version an `.nvmrc` selects, from its text. Nothing if it names none."""
    return _first_line(text) if text else ""




@boundary
def _node_modules_present(repo: Path) -> bool:
    return (repo / "node_modules").is_dir()


@boundary
def _package_json(repo: Path) -> Manifest | None:
    """The repository's own package.json, parsed, or nothing when it cannot be had.

    Declared the boundary rather than split: there is no decision here to lift out. It
    obtains bytes and hands back what they parse to, and the caller turns None into a
    refusal to measure."""
    try:
        return json.loads((repo / "package.json").read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _test_command(pkg: Manifest) -> str | None:
    """The project's own test command from `package.json` scripts.test, or None when there is
    no real one (missing, empty, or the `npm init` placeholder that only prints an error)."""
    script = (pkg.get("scripts") or {}).get("test") or ""
    return None if (not script.strip() or _NO_TEST_SCRIPT in script) else script


def _installed_major(repo: Path, package: str) -> tuple[int | None, str]:
    """The installed major version of a node_modules package, and why it is unknown.

    Directory-insensitive: it reads the target's own installed copy, not any global one.

    The reason travels with the absence, because a caller guarding on
    `if major is not None and major < 30` lets a version nobody could read PROCEED to the
    measurement. Unknown has to be its own answer, or an assumption is measured as a fact."""
    text = _read_installed(repo / "node_modules" / package / "package.json")
    if text is None:
        return None, f"{package}'s installed package.json could not be read"
    return major_in(text, package)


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


@boundary
def _read_installed(path: Path) -> str | None:
    """One installed package.json's text, or nothing when it cannot be read."""
    try:
        return path.read_text()
    except OSError:
        return None


# ---------------------------------------------------------------------------
# L1.19 decision-space coverage (branch coverage via c8 / V8)
# ---------------------------------------------------------------------------

def _coverage_verdict(branches: Branches | None, returncode: int, runtime: str,
                      timeout_seconds: float, how: str) -> L1Result:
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
        how=how, toolchain=runtime)


class Refused(TypedDict):
    """No toolchain, and the result the indicator returns instead."""
    ok: Literal[False]
    refusal: L1Result


class Resolved(TypedDict):
    """A readable package.json, and nothing to refuse."""
    ok: Literal[True]
    manifest: Manifest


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
    # Only node's PRESENCE is resolved, never its path: every command here runs through
    # _wrap, which spells a bare `node` so nvm can select the repo's version. A field
    # holding the path would be a value nobody reads.
    if _node() is None:
        return {"ok": False, "refusal": _na("needs Node.js (node) in PATH")}
    if not _node_modules_present(repo):
        return {"ok": False, "refusal": _na("dependencies not installed (node_modules "
                                            "missing); run the project's install first")}
    pkg = _package_json(repo)
    if pkg is None:
        return {"ok": False, "refusal": _na("no readable package.json in the repo")}
    return {"ok": True, "manifest": pkg}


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

# jest needs nothing supplied: it carries istanbul coverage in the box.
_SUPPLIED: dict[str, str | None] = {"vitest": _VITEST_PROVIDER, "jest": None}


def version_in(text: str) -> tuple[str, str]:
    """The version an installed package.json declares, and why it is unknown.

    Pure, and the read is its caller's, which is how the rest of this module is built: a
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


def _supply(repo: Path, runner: str | None,
            timeout_seconds: float) -> tuple[str | None, str]:
    """What this harness put into the project's node_modules for this route, and why it put
    nothing. Both empty when the route needs nothing.

    `npm install --no-save` leaves package.json and the lockfile untouched, so the project's
    own declared dependencies are not edited; only the node_modules this harness already
    populated gains a package.

    A failed install is not raised here. The route runs anyway and the absence shows up as a
    run that produced no coverage data, which is the reason a reader can act on; an install
    error on a project whose suite was never going to run is noise."""
    # The bare name and the version spec are kept apart on purpose. A scoped package starts
    # with @, so splitting its spec on @ to recover the name yields an empty string, and the
    # check for "is it already installed" would then look up the wrong package and install
    # over a provider that was already there.
    # ruff asks for `_SUPPLIED.get(runner, "c8")` here and the type checker refuses it: the
    # runner is `str | None` and the table's keys are `str`, which the membership test narrows
    # and `get` does not. An implicit default is also the input side of a silent failure, and
    # this one would read a missing key and a key mapped to None as the same answer.
    package = _SUPPLIED[runner] if runner in _SUPPLIED else "c8"  # noqa: SIM401
    if package is None:
        return None, ""
    if _read_installed(repo / "node_modules" / package / "package.json") is not None:
        return None, ""
    if package == _VITEST_PROVIDER:
        declared = _read_installed(repo / "node_modules" / "vitest" / "package.json")
        if declared is None:
            # The route was chosen by reading the project's own manifest, and vitest is not
            # installed. The run is about to fail for that, which is the reason to report.
            return None, "vitest is not installed, so its provider's version is unknown"
        version, unknown = version_in(declared)
        if unknown:
            return None, f"vitest's version could not be read: {unknown}"
        spec = f"{package}@{version}"
    else:
        spec = f"{package}@{_C8_VERSION}"
    _run_untrusted(_wrap(repo, ["npm", "install", "--no-save", "--no-audit", "--no-fund",
                                spec]),
                   cwd=repo, env={}, timeout_seconds=timeout_seconds)
    return spec, ""


# How each runner is asked for coverage, and what to call the thing that produced the numbers.
#
# C8 CANNOT SEE A VITEST SUITE, which is why this table exists. c8 wraps a command and reads
# V8's coverage of the process it started; vitest runs the tests in workers, so c8 measured the
# runner and reported zero branches. Every JavaScript and TypeScript repository audited with
# execution on was told "no enumerable decision branches found in the measured tree", which
# reads as a fact about their code and was a fact about the harness. Measured 2026-09-23 on a
# three-file vitest project: c8 reported 0 branches and vitest's own provider reported 2.
#
# Both runners write the same `coverage-summary.json` c8 writes, so only the command changes.
_COVERAGE_ROUTES = {
    "vitest": (lambda reports, _tmp, _test_cmd: [
        "npx", "--no-install", "vitest", "run", "--coverage",
        "--coverage.provider=v8", "--coverage.reporter=json-summary",
        f"--coverage.reportsDirectory={reports}"],
        "vitest v8 coverage"),
    "jest": (lambda reports, _tmp, _test_cmd: [
        "npx", "--no-install", "jest", "--coverage",
        "--coverageReporters=json-summary", f"--coverageDirectory={reports}"],
        "jest coverage"),
}

# The route for a project on any other runner, or none this harness recognises: wrap whatever
# the project calls its test command. It is the only route that needs c8 installed.
_C8_ROUTE = (lambda reports, tmp, test_cmd: [
    "npx", "--no-install", "c8", "--reporter=json-summary",
    f"--reports-dir={reports}", f"--temp-directory={tmp}", *shlex.split(test_cmd)],
    "c8 branch counters (V8)")


def decision_space_coverage(repo: Path, timeout_seconds: float, runtime_override: str | None) -> L1Result:
    """L1.19 for JS/TS: branch coverage, from the project's own runner where this harness can
    drive one and from c8 otherwise. Bands match the spec: >90% Healthy, 60-90% Not Healthy,
    <60% Slop. `runtime_override` is accepted for a uniform harness signature and ignored:
    `node` on PATH is the runtime."""
    answer = _toolchain(repo)
    if answer["ok"] is False:
        return answer["refusal"]
    pkg = answer["manifest"]
    test_cmd = _test_command(pkg)
    if test_cmd is None:
        return _na("no test command in package.json (scripts.test)")
    # TWO CASES, named, rather than a table read with a fallback. A runner this harness can
    # drive is asked for its own coverage; every other project, and every project on no runner
    # this harness knows, is wrapped in c8. The second is the answer for the rest of the world
    # rather than the default for a key nobody wrote a rule for.
    runner = _detect_runner(pkg)
    if runner in _COVERAGE_ROUTES:  # noqa: SIM401 - two named cases, see the comment above
        build, how = _COVERAGE_ROUTES[runner]
    else:
        build, how = _C8_ROUTE
    # The tool this route needs goes in before the route runs, rather than the project being
    # refused for not having it. "needs c8 for coverage (npm i -D c8)" was advice to the
    # project's maintainers printed in place of a measurement.
    put_in, unsupplied = _supply(repo, runner, timeout_seconds)
    if put_in is not None:
        how = f"{how}, {put_in} supplied by this harness"
    elif unsupplied:
        # Said here rather than swallowed. Without it the run fails minutes later with a
        # sentence about coverage, and the manifest that caused it is never named.
        how = f"{how}, no coverage tool supplied: {unsupplied}"

    with tempfile.TemporaryDirectory(prefix="l1-jscov-") as directory:
        reports = Path(directory) / "reports"
        summary = reports / "coverage-summary.json"
        run = _run_untrusted(
            _wrap(repo, build(reports, Path(directory) / "tmp", test_cmd)),
            cwd=repo, env={}, timeout_seconds=timeout_seconds,
        )
        runtime = _runtime_name(repo, timeout_seconds)
        if run.returncode == 124:
            return _coverage_verdict(None, run.returncode, runtime, timeout_seconds, how)
        # c8 writes the summary for every file that ran, even when some tests fail. No summary
        # means the suite did not build or ran no tests: n/a with the reason, never a 0.0 that
        # reads as real-but-terrible coverage (a silent failure is a lie).
        if not summary.exists():
            return _na(f"coverage produced no data (test command exit {run.returncode}): "
                       f"{_first_line(run.stderr or run.stdout)}")
        try:
            branches = json.loads(summary.read_text())["total"]["branches"]
        except (OSError, json.JSONDecodeError, KeyError, TypeError):
            return _na("coverage summary had no branch totals")

    return _coverage_verdict(branches, run.returncode, runtime, timeout_seconds, how)


# ---------------------------------------------------------------------------
# L1.20 test determinism (shuffled-order runner re-runs)
# ---------------------------------------------------------------------------

# The runners this harness can drive into a randomized order, seed -> command. A project on
# any other runner is reported n/a with the runner named, never a guessed score.
_RUNNERS = {
    "vitest": lambda seed: ["npx", "--no-install", "vitest", "run",
                            "--sequence.shuffle", f"--sequence.seed={seed}"],
    "jest": lambda seed: ["npx", "--no-install", "jest", f"--seed={seed}", "--ci"],
}

# Runners this harness recognises but cannot order-randomize; named so the n/a reason is
# specific about what was detected.
_UNDRIVABLE = ("mocha", "ava", "tape", "tap", "jasmine", "node --test")

# A marker that the runner actually executed its suite, so a nonzero exit is read as test
# failures rather than the runner never running (missing binary, build error, no tests).
_RAN_MARKERS = {
    "vitest": ("Test Files", "Tests "),
    "jest": ("Tests:", "Test Suites:"),
}


def _detect_runner(pkg: Manifest) -> str | None:
    """The test runner the project uses, from its deps and its test script. Returns a drivable
    runner key ('vitest'/'jest'), a recognised-but-undrivable runner name, or None."""
    deps = {**(pkg.get("devDependencies") or {}), **(pkg.get("dependencies") or {})}
    script = (pkg.get("scripts") or {}).get("test") or ""
    for name in _RUNNERS:
        if name in deps or name in script:
            return name
    for name in _UNDRIVABLE:
        if name.split()[0] in deps or name in script:
            return name
    return None


def _suite_ran(runner: str, output: str) -> bool:
    return any(marker in output for marker in _RAN_MARKERS[runner])


# vitest prints "Tests  2 failed" and jest prints "Tests:  2 failed". A non-zero count is a
# test that failed; a non-zero exit code with no such count is the run itself.
_FAILING_COUNT = re.compile(r"[1-9]\d*\s+failed")


def _failure_summary(output: str) -> str:
    """A line that names the failure, so a nonzero run surfaces a reason a reader can act on
    rather than a bare score."""
    for line in output.splitlines():
        if "fail" in line.lower():
            return line.strip()[:200]
    return _first_line(output)


def _determinism_verdict(per_seed: list[tuple[int, str]], runner: str, runtime: str,
                         timeout_seconds: float) -> L1Result:
    """L1.20 for JavaScript from every shuffled-order run. Only the words are here.

    The rules are in `pytest_trace.determinism_tally`, shared with four other languages
    since 2026-09-01. This module carried its own copy, and the note that left it out said
    three languages were not that shape. What this one actually needed was a word for what a
    timed-out attempt is called, because the shared rule said "a seed timed out" and a
    shuffled run is not a seeded one to a JavaScript reader."""
    return determinism_tally(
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
        lambda output: _FAILING_COUNT.search(output) is not None,
        timeout_seconds=timeout_seconds,
    )


def test_determinism(repo: Path, runs: int, timeout_seconds: float, runtime_override: str | None) -> L1Result:
    """L1.20 for JS/TS: run the project's own runner `runs` times in a shuffled order with a
    distinct seed, counting the runs where the whole suite passes. Value is "passing/runs".
    Bands: 5/5 Healthy, 4/5 Not Healthy, <4/5 Slop. `runtime_override` is accepted for a
    uniform harness signature and ignored.

    A run that does not execute (missing runner, build error, no tests) is not a determinism
    result, so return n/a with the reason rather than a misleading 0/5. When the suite runs
    but some tests fail, the failing seeds' reasons are surfaced in details."""
    answer = _toolchain(repo)
    if answer["ok"] is False:
        return answer["refusal"]
    pkg = answer["manifest"]
    runner = _detect_runner(pkg)
    # Refused before the lookup rather than through it. `_RUNNERS.get(runner or "")` turned
    # "no runner detected" into a lookup of the empty string, so every line below carried a
    # name that could be nothing and the refusal above was the only thing saying otherwise.
    if runner is None or runner not in _RUNNERS:
        return _na("determinism needs an order-randomizing runner (vitest --sequence.shuffle or "
                   f"jest --seed); detected {runner or 'no recognized test runner'}")
    builder = _RUNNERS[runner]
    if runner == "jest":
        major, unknown = _installed_major(repo, "jest")
        # Refused rather than attempted. `jest --seed` needs jest 30, and driving it at a
        # version nobody could identify produces a determinism figure with an assumption
        # underneath it.
        if unknown:
            return _na(f"determinism needs a known jest version to know whether --seed "
                       f"exists, and {unknown}")
        if major is not None and major < 30:
            return _na(f"jest --seed needs jest>=30; detected jest {major} in node_modules")

    runtime = _runtime_name(repo, timeout_seconds)
    per_seed: list[tuple[int, str]] = []
    for seed in range(1, runs + 1):
        run = _run_untrusted(_wrap(repo, builder(seed)), cwd=repo, env={}, timeout_seconds=timeout_seconds)
        output = (run.stdout or "") + (run.stderr or "")
        per_seed.append((run.returncode, output))
        # A run that timed out or never executed a suite ends the measurement, and nothing a
        # later seed could do would change that, so the remaining seeds are not spent. The
        # verdict names which of the two happened; this only stops the spending.
        if run.returncode == 124 or not _suite_ran(runner, output):
            break
    return _determinism_verdict(per_seed, runner, runtime, timeout_seconds)
