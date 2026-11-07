"""Runtime harness for L1.19 / L1.20 on C# repositories - the `dotnet test` counterpart to
pytest_trace, go_trace, and rust_trace.

- **L1.19 decision-space coverage**: branch coverage from `dotnet test --collect:"XPlat Code
  Coverage"`, which drives the coverlet.collector data collector to emit a Cobertura report.
  The collector is supplied by this harness through `--test-adapter-path` and is NOT required
  of the test project: nine of the twelve C# repositories measured by 2026-11-05 reported no
  coverage because their test projects do not reference coverlet.collector, which measured
  which teams configure coverage rather than which decisions their tests reach
  (`coverage.cobertura.xml`). The report's root `branches-covered` / `branches-valid` counts
  give branch coverage as `covered / valid * 100`; `branches-valid == 0` means nothing had a
  branch to cover (usually the code under test sits in the test assembly, which coverlet
  excludes) and is reported n/a with the remedy, never a misleading 0.0.
- **L1.20 test determinism**: `dotnet test` run five times, counting the runs where the whole
  suite passes. `dotnet test` has no seed CLI and does not force order randomization, so this
  detects flakiness under scheduler-varied order rather than a seed-controlled shuffle; the
  details string says the order is scheduler-varied, not seed-controlled.

Directory-insensitive by construction: `dotnet` is invoked with `cwd=repo`, so the repo's own
`global.json` selects the SDK, whatever launched the analyzer. The resolved `dotnet --version`
is named in every measured result. Following the shared discipline, each path returns an
explicit *not measured* reason rather than a guessed number, and runs the repo's (untrusted)
tests in a new process group with a hard timeout.
"""

from __future__ import annotations

import re
import shutil
import tempfile
from collections.abc import Iterable
from pathlib import Path

from l1_analyzer import supplied, toolchain
from l1_analyzer.boundary import boundary
from l1_analyzer.pytest_trace import (
    L1Result,
    _first_line,
    _na,
    _run_untrusted,
    coverage_verdict,
    determinism_tally,
)

_BRANCHES_VALID = re.compile(r"<coverage[^>]*\bbranches-valid=\"(\d+)\"")
_BRANCHES_COVERED = re.compile(r"<coverage[^>]*\bbranches-covered=\"(\d+)\"")
# `dotnet test` prints one of these banners only when the test runner actually executed a
# suite. Their absence means the build failed or no tests were discovered, not 0/5.
# `dotnet test` prints "Failed:     2" in its own banner. A non-zero count there is a test
# that failed; a zero count with a non-zero exit code is the build.
_NONZERO_FAILED = re.compile(r"Failed:\s*([1-9]\d*)")
_RAN = ("Passed!", "Failed!", "Passed: ", "Failed: ", "Total tests:", "Passed :", "Failed :")


# coverlet's data collector, supplied through --test-adapter-path so no test project has to
# reference it. The test platform looks for a collector with the friendly name "XPlat Code
# Coverage" and, finding none, prints "Unable to find a datacollector" and reports the suite as
# passed with no coverage at all: a green run and a silent absence, which is the worst shape a
# missing measurement can take.
#
# netstandard2.0 of the four framework folders in the package, because the test platform loads
# an adapter built for it under any host. Verified on 2026-11-07 against a net10.0 test host:
# the netstandard2.0 collector produced the same 2-of-4 branch report as the net10.0 one, so
# nothing here has to guess which framework the project targets.
#
# The digest is NuGet's own published packageHash for this version, read from its catalog entry
# on 2026-11-07. See l1_analyzer.supplied for why it is pinned here rather than fetched.
_COVERLET_VERSION = "10.1.0"
_COVERLET_URL = ("https://api.nuget.org/v3-flatcontainer/coverlet.collector/"
                 f"{_COVERLET_VERSION}/coverlet.collector.{_COVERLET_VERSION}.nupkg")
_COVERLET_SHA512 = ("g0tkrYVP/lfqJv2MHjtVLf8L4apGMzg9+nFHLuJ9JUawYoFczp3my+FaWiCnM3cZ"
                    "lNfU6OgschD2O386T1xVmw==")
_COVERLET_ADAPTER = "build/netstandard2.0"


def _collector() -> Path | str:
    """The directory holding coverlet's data collector, fetched and unpacked once onto this
    machine, or the reason there is none.

    The caller must handle the reason rather than pass it off as the project's: a collector
    this harness could not put on the machine is no coverage for any C# repository in the
    sample, and a message naming coverlet.collector would send a reader to add a package
    reference that was never the problem."""
    home = supplied.cache_dir("coverlet.collector", _COVERLET_VERSION)
    archive = supplied.fetched(_COVERLET_URL, home / "coverlet.collector.nupkg",
                               _COVERLET_SHA512, "sha512-base64")
    if isinstance(archive, str):
        return archive
    return supplied.unpacked(archive, home / "unpacked", _COVERLET_ADAPTER)


def _branch_totals(xml_text: str) -> tuple[int, int] | None:
    """(covered, valid) branches from a Cobertura report, or None when it carries no counts.

    Covered first, then valid, because the verdict takes (covered, total) and the report
    writes the pair the other way round. One transposition is a coverage of 105%.

    None, never (0, 0), for a report with no branch attributes. That is a schema this reader
    does not know, which is a different fact from a project with no branches to cover, and
    reading it as zero would publish Slop for a repository whose coverage was never measured.

    Lifted out of the function that runs `dotnet test` so a test can call it. Inside that
    function it is reachable only through a stand-in: 58% of this harness goes unreached,
    the lowest of the nine, and every line that decides what a report
    says was in the unreached part. Java and Ruby lift theirs out for the same reason."""
    valid = _BRANCHES_VALID.search(xml_text)
    covered = _BRANCHES_COVERED.search(xml_text)
    if valid is None or covered is None:
        return None
    return int(covered.group(1)), int(valid.group(1))


@boundary
def _dotnet() -> str | None:
    return shutil.which("dotnet")


def _sdk(dotnet: str, repo: Path, timeout_seconds: float) -> str:
    """The SDK `dotnet` resolves for this repo (global.json wins), named so the result says
    which environment measured it."""
    probe = _run_untrusted([dotnet, "--version"], cwd=repo, env={}, timeout_seconds=min(timeout_seconds, 30))
    unknown = "an unknown dotnet SDK"
    named = toolchain.named(probe.stdout, probe.returncode, unknown=unknown)
    # `dotnet --version` prints the bare number, so the name says what the number is of.
    return named if named == unknown else f"dotnet {named}"


def _coverage_verdict(branches: tuple[int, int] | None, returncode: int, sdk: str,
                      timeout_seconds: float) -> L1Result:
    """L1.19 from a finished run and what the Cobertura report carried. No I/O, so it can be
    asserted as a value.

    `branches` is the report's (covered, valid) pair, or None when the run wrote no
    coverage.cobertura.xml at all. Absence is a case here rather than a pair of zeroes because
    the two say different things: no report means the collector is not referenced by the test
    project, while `branches-valid="0"` means the collector ran and found nothing with a
    branch in it. Both are n/a, and each names its own remedy.

    The decision itself lives in pytest_trace, written once for every language whose tool
    hands back a covered-and-total pair. What stays here is C#'s arithmetic, coverlet counts
    covered and VALID where valid is already the total, and C#'s sentences."""
    covered, total = (None, None) if branches is None else branches
    return coverage_verdict(
        covered=covered, total=total, returncode=returncode,
        timeout_seconds=timeout_seconds,
        no_report=f"no Cobertura report was written under the coverlet "
                  f"{_COVERLET_VERSION} collector this harness supplied, so the suite did "
                  "not build or ran no tests",
        nothing_to_cover="no branches instrumented; the code under test may be in the test "
                         "assembly (coverlet excludes it) - put it in a separate project the "
                         "tests reference",
        how=('from `dotnet test --collect "XPlat Code Coverage"`, coverlet '
             f'{_COVERLET_VERSION} supplied by this harness'), toolchain=sdk)


def decision_space_coverage(repo: Path, timeout_seconds: float, runtime_override: str | None) -> L1Result:
    """L1.19 for C#: branch coverage from `dotnet test --collect:"XPlat Code Coverage"`. Bands
    match the spec: >90% Healthy, 60-90% Not Healthy, <60% Slop. `runtime_override` is accepted
    for a uniform harness signature and ignored: `dotnet` selects the SDK from the repo itself."""
    dotnet = _dotnet()
    if dotnet is None:
        return _na("needs the dotnet SDK in PATH")
    adapter = _collector()
    if isinstance(adapter, str):
        return _na(adapter)
    sdk = _sdk(dotnet, repo, timeout_seconds)
    with tempfile.TemporaryDirectory(prefix="l1-cscov-") as directory:
        run = _run_untrusted(
            [dotnet, "test", "--collect:XPlat Code Coverage",
             "--test-adapter-path", str(adapter),
             "--results-directory", directory],
            cwd=repo, env={}, timeout_seconds=timeout_seconds,
        )
        reports = sorted(Path(directory).rglob("coverage.cobertura.xml"))
        if run.returncode == 124 or not reports:
            return _coverage_verdict(None, run.returncode, sdk, timeout_seconds)
        branches = _branch_totals(reports[0].read_text(errors="ignore"))
        if branches is None:
            return _na("cobertura report had no branch counts")

    return _coverage_verdict(branches, run.returncode, sdk, timeout_seconds)


def _ran_tests(output: str) -> bool:
    """True when `dotnet test` actually built and ran a suite, false when nothing ran (a build
    error, or a project with no discovered tests) - the difference between a real determinism
    data point and the suite never executing."""
    return any(marker in output for marker in _RAN)


def _determinism_verdict(outcomes: Iterable[tuple[int, str]], sdk: str,
                         timeout_seconds: float) -> L1Result:
    """L1.20 for C# from finished `dotnet test` runs. See pytest_trace.determinism_tally for
    the rules; only the words are here, and they are C#'s own. `dotnet test` has no seed CLI,
    so an attempt is a run whose order the scheduler varied, never a seed."""
    return determinism_tally(
        outcomes,
        {"unit": "run",
         "timed_out": "a run timed out",
         "no_runs": "no `dotnet test` runs were made; determinism not measured",
         "describe": f"`dotnet test` runs passed cleanly (order is scheduler-varied, "
                     f"not seed-controlled; under {sdk})",
         "build_failed": f"the tests all passed and the build did not, under {sdk}"},
        _ran_tests,
        _first_line,
        lambda _returncode, _output: f"no test project built or executed under {sdk}",
        # `dotnet test` prints "Failed: N" in its own banner, and "Failed!" when a test
        # failed. Either says a test failed rather than the build.
        lambda output: "Failed!" in output or _NONZERO_FAILED.search(output) is not None,
        timeout_seconds=timeout_seconds,
    )

def test_determinism(repo: Path, runs: int, timeout_seconds: float, runtime_override: str | None) -> L1Result:
    """L1.20 for C#: `dotnet test` `runs` times, counting the runs where the whole suite passes.
    `dotnet test` has no seed CLI, so the order is scheduler-varied, not seed-controlled. A run
    that does not build or runs no tests is not a determinism result, so return n/a with the
    reason rather than a misleading 0/5."""
    dotnet = _dotnet()
    if dotnet is None:
        return _na("needs the dotnet SDK in PATH")
    sdk = _sdk(dotnet, repo, timeout_seconds)

    def outcomes() -> Iterable[tuple[int, str]]:
        # Lazy, so the verdict's return on a timed-out or never-run attempt stops the rest.
        for _ in range(runs):
            run = _run_untrusted([dotnet, "test"], cwd=repo, env={}, timeout_seconds=timeout_seconds)
            yield run.returncode, (run.stdout or "") + (run.stderr or "")

    return _determinism_verdict(outcomes(), sdk, timeout_seconds)
