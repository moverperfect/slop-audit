"""The tools this harness brings to a .NET measurement, pinned by version and by digest.

A harness that waits for a project to configure coverage measures which teams configure
coverage, so the coverage tool comes from here. Three shapes, and each was a set of
repositories reporting nothing:

- coverlet's data collector, for `dotnet test` on VSTest, which nine of twelve C# repositories
  measured by 2026-11-05 could not use because their test projects do not reference it.
- coverlet's console driver, for the repositories whose `dotnet test` is
  Microsoft.Testing.Platform and takes no data collector at all.
- xunit's VSTest adapter, for a test project that ships none: louthy/language-ext references
  xunit 2.7.0 and not xunit.runner.visualstudio, so `dotnet test` loaded an assembly holding
  1,456 `[Fact]` methods and reported no test available.

Every version is pinned and every digest is NuGet's own published packageHash, read from its
catalog entry on the date each comment records. Split out of `csharp_trace` on 2026-11-12,
when that file crossed a thousand code lines and L1.17 named it a god-file.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from l1_analyzer import supplied
from l1_analyzer.boundary import boundary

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

# coverlet's other shape, the console driver, for the repositories whose `dotnet test` is
# Microsoft.Testing.Platform and takes no data collector at all. It instruments the assemblies
# in a built test project's output directory, runs a command of our choosing, and writes the
# same Cobertura report from the same coverlet.core, so a number read this way is the same
# instrument read through the other door. 17 of the 72 unmeasured C# repositories opt into that
# runner, and every one of them reported no coverage until this was added.
#
# net8.0 of the three framework folders in the package, because every SDK root on this machine
# carries a .NET 8 runtime and the driver has to run under whichever root the repository's
# global.json chose.
#
# The digest is NuGet's own published packageHash for this version, read from its catalog entry
# on 2026-11-11.
_CONSOLE_VERSION = "10.1.0"
_CONSOLE_URL = ("https://api.nuget.org/v3-flatcontainer/coverlet.console/"
                f"{_CONSOLE_VERSION}/coverlet.console.{_CONSOLE_VERSION}.nupkg")
_CONSOLE_SHA512 = ("ftOr8bYcRKYCFjVdOkmR+qlj52jZh8+0fcNaDPDG9p+Owr0INE3QRmqLvMmqwdbWOkWK"
                   "8d0frG8eYYho+gtDRQ==")
_CONSOLE_TOOL = "tools/net8.0/any"

# xunit's VSTest adapter, for a test project that ships none. `dotnet test` discovers tests
# through a VSTest adapter, and for xunit the adapter arrives as a package reference the test
# project itself makes. louthy/language-ext's LanguageExt.Tests.csproj references xunit 2.7.0
# and Microsoft.NET.Test.Sdk and not xunit.runner.visualstudio, so `dotnet test` built the
# assembly, loaded it, and said "No test is available in LanguageExt.Tests.dll. Make sure that
# test discoverer & executors are registered" about an assembly holding 1,456 `[Fact]`
# methods. Their developers run those tests in an IDE, which brings its own xunit runner.
#
# So this harness brings one, exactly as it brings coverlet. Measured on bigvps on 2026-11-12:
# with these four files beside the built test assembly, that same project ran 1,741 tests,
# 1,740 of them passing. Nothing the project ships is edited; four of our files land in its
# build output, which is where the coverlet console driver already rewrites assemblies.
#
# net6.0 of the two framework folders, because a VSTest adapter built for it loads under every
# .NET host on this machine, and the 2.x line because the test projects that omit the package
# reference are xunit 2.x projects - the adapter's 3.x line targets xunit v3, and 3.1.5 found
# nothing in the same assembly.
#
# The digest is NuGet's own published packageHash for this version, read from its catalog entry
# on 2026-11-12.
_XUNIT_ADAPTER_VERSION = "2.8.2"
_XUNIT_ADAPTER_URL = ("https://api.nuget.org/v3-flatcontainer/xunit.runner.visualstudio/"
                      f"{_XUNIT_ADAPTER_VERSION}/xunit.runner.visualstudio."
                      f"{_XUNIT_ADAPTER_VERSION}.nupkg")
_XUNIT_ADAPTER_SHA512 = ("z+EzhXxLlgn/n7FQ5J0DJxbGns/1vx1kPJh4Uq+OPChRpdSy3x/MCqQ/jtkboc7BRMth"
                         "z14k7pL0D3iq/e4d0A==")
_XUNIT_ADAPTER_DIR = "build/net6.0"

# One row per tool this harness supplies: the NuGet package, the version, the directory wanted
# out of it, and the file to fetch it into.
SUPPLIED: dict[str, tuple[str, str, str, str]] = {
    "collector": ("coverlet.collector", _COVERLET_VERSION, _COVERLET_ADAPTER, _COVERLET_URL),
    "console": ("coverlet.console", _CONSOLE_VERSION, _CONSOLE_TOOL, _CONSOLE_URL),
    "xunit": ("xunit.runner.visualstudio", _XUNIT_ADAPTER_VERSION, _XUNIT_ADAPTER_DIR,
              _XUNIT_ADAPTER_URL),
}
DIGESTS = {"collector": _COVERLET_SHA512, "console": _CONSOLE_SHA512,
            "xunit": _XUNIT_ADAPTER_SHA512}


def supplied_tool(shape: str) -> Path | str:
    """The directory holding one shape of coverlet, fetched and unpacked once onto this
    machine, or the reason there is none.

    `shape` is "collector" for the VSTest data collector and "console" for the console driver.
    One function rather than two, because the two differed only in a package name, a version
    and the folder wanted out of the archive, and L1.21.1 counts a second copy of this as
    duplicate logic.

    The caller must handle the reason rather than pass it off as the project's: a tool this
    harness could not put on the machine is no coverage for any C# repository in the sample,
    and a message naming coverlet.collector would send a reader to add a package reference
    that was never the problem."""
    package, version, inside, url = SUPPLIED[shape]
    home = supplied.cache_dir(package, version)
    archive = supplied.fetched(url, home / f"{package}.nupkg", DIGESTS[shape],
                               "sha512-base64")
    if isinstance(archive, str):
        return archive
    return supplied.unpacked(archive, home / "unpacked", inside)


# What VSTest says when it loaded a test assembly and found no adapter able to read it, and
# the assembly it says it about. Both halves matter: the sentence is the trigger and the path
# is where the adapter has to land.
_NO_ADAPTER = "Make sure that test discoverer & executors are registered"
_TESTED_ASSEMBLY = re.compile(r"No test is available in (\S+\.dll)\.")

# Which supplied adapter reads a test assembly, decided by what its own build output holds.
# xunit 2.x ships its execution engine as xunit.execution.dotnet.dll beside the tests, so the
# file is the evidence that an xunit adapter is the missing piece rather than a guess from the
# project file. One row for now: NUnit and MSTest projects get their adapter from the template
# that made them, and a repository that proves otherwise adds a row here.
_ADAPTER_FOR = {"xunit.execution.dotnet.dll": "xunit"}


@boundary
def adapter_wanted(printed: str) -> tuple[Path, str] | None:
    """Where a supplied VSTest adapter has to go and which one, or None when this run's
    refusal was not a missing adapter, or when nothing here reads the assemblies it named.

    A boundary because it reads the run's output and the build output directories it names.
    It writes nothing: `place_adapter` below does that, handed what this decided.

    The assembly paths come from VSTest's own words rather than from rebuilding the output
    layout, because the message states the file it loaded and that is the directory the
    adapter has to sit in. An adapter handed to `--test-adapter-path` instead was tried first
    and found nothing: the adapter resolves its own xunit.runner.utility assembly through the
    test assembly's deps.json, which names only what the project references.
    """
    if _NO_ADAPTER not in printed:
        return None
    for assembly in _TESTED_ASSEMBLY.findall(printed):
        beside = Path(assembly).parent
        if not beside.is_dir():
            continue
        for marker, shape in _ADAPTER_FOR.items():
            if (beside / marker).is_file():
                return beside, shape
    return None


@boundary
def place_adapter(beside: Path, source: Path) -> None:
    """Copy every file of a supplied adapter into a built test project's output directory.

    A boundary because copying files is all it does, and `_one_run` below calls it. Separated
    from the question of WHICH adapter, above, so that neither function reaches for the other:
    a test of the decision needs no supplied package on the machine, and a test of the copy
    needs no `dotnet test` output."""
    for found in source.glob("*.dll"):
        shutil.copy2(found, beside / found.name)


@boundary
def reports_now(directory: str | None) -> frozenset[Path]:
    """Every coverage report under the results directory at this moment.

    A boundary because it lists a directory, and the two run functions below call it before
    each run so that `discard_reports` can tell this run's reports from the ones already
    there."""
    if directory is None:
        return frozenset()
    return frozenset(Path(directory).rglob("coverage.cobertura.xml"))


@boundary
def discard_reports(directory: str | None, before: frozenset[Path]) -> None:
    """Throw away the coverage reports THIS run left, when it executed no test.

    A boundary because it deletes files, and the two run functions below call it.

    Only the reports that appeared since `before`. Deleting every report under the directory
    was wrong in a way neither indicator had met yet: a solution is run project by project and
    a tree is instrumented module by module, so by the time one of them executes nothing there
    may be good reports from the ones that did, and taking those with it would turn a partial
    measurement into no measurement at all. Found by reading this code on 2026-11-12, while
    adding the same guard to the console path.

    Coverlet writes its report when the test session closes, whether or not a test ran, so a
    run that built nothing or found no adapter leaves a report counting zero covered out of
    thousands valid. Every report one indicator writes is summed, which is right when each
    came from a project that ran and wrong the moment one came from a project that did not:
    the zero contributes its denominator and nothing else, and a repository whose tests cover
    4,000 of 5,000 branches would read 40 per cent because one earlier run of the same tree
    left a 0-of-5,000 report beside it. Found by reading this code on 2026-11-12, in the same
    hour the retry that makes a second run possible was written.

    None for the determinism indicator, which attaches no collector and writes no report."""
    if directory is None:
        return
    for report in reports_now(directory) - before:
        report.unlink(missing_ok=True)
