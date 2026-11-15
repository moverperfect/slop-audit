"""Runtime harness for L1.19 / L1.20 on C# repositories - the `dotnet test` counterpart to
pytest_trace, go_trace, and rust_trace.

- **L1.19 decision-space coverage**: branch coverage from the repository's own suite, traced by
  coverlet, which this harness supplies rather than requires of the test project: nine of the
  twelve C# repositories measured by 2026-11-05 reported no coverage because their test
  projects do not reference coverlet.collector, which measured which teams configure coverage
  rather than which decisions their tests reach. Coverlet is driven two ways, because `dotnet
  test` is two commands. On VSTest it goes in as a data collector, through
  `--collect:"XPlat Code Coverage"` and `--test-adapter-path`. On Microsoft.Testing.Platform,
  which 17 of the 72 unmeasured repositories opt into and which takes no data collector at
  all, the console driver instruments the built test projects on disk and then runs `dotnet
  test --no-build` itself. Both write `coverage.cobertura.xml` from the same coverlet.core, and
  every measured result says which one ran. The report's root `branches-covered` /
  `branches-valid` counts give branch coverage as `covered / valid * 100`; `branches-valid ==
  0` means nothing had a branch to cover (usually the code under test sits in the test
  assembly, which coverlet excludes) and is reported n/a with the remedy, never a misleading
  0.0.
- **L1.20 test determinism**: `dotnet test` run five times, counting the runs where the whole
  suite passes. `dotnet test` has no seed CLI and does not force order randomization, so this
  detects flakiness under scheduler-varied order rather than a seed-controlled shuffle; the
  details string says the order is scheduler-varied, not seed-controlled.

Directory-insensitive by construction: `dotnet` is invoked with `cwd=repo`, so the repo's own
`global.json` selects the SDK, whatever launched the analyzer. Which `dotnet` is asked at all
follows from the same file: every SDK root on the machine is offered the repository and the
first that can serve it measures it. 28 of the 72 unmeasured repositories pin a version in
global.json, 11 of them pinned one the installed root could not serve, and `dotnet` refuses
the whole command rather than the one project when it cannot satisfy a pin. The resolved `dotnet --version` is named in every measured result. Following the shared discipline, each path returns an
explicit *not measured* reason rather than a guessed number, and runs the repo's (untrusted)
tests in a new process group with a hard timeout.

## Which rules reach both indicators, audited 2026-11-12

The defect class this file produced four times in one day is a rule learned in one indicator
and missing from the other, so L1.19 and L1.20 disagreed about the same repository in the same
run on the same clone. The four were: the per-project `dotnet test` fallback, which L1.20
lacked until a Windows runner found wpfui and NETworkManager publishing a coverage figure with
no determinism count; the per-project BUILD fallback, which the console driver lacked until
files-community/Files read n/a for coverage and 0/1 for determinism; the Microsoft.Testing.
Platform execution path, which L1.20 lacked entirely; and the discard of a coverage report
left by a run that executed nothing, which guarded the VSTest path only while the console path
summed those zeros.

So the whole set was audited rather than the instances repaired. Every rule below reaches both
indicators' call graphs, and this is the register entry that says so, so the next reader need
not ask again:

  `central_flags`, `WINDOWS_TARGETING`, `NO_AUDIT`, `NO_NODE_REUSE`, `solution`,
  `testing_platform`, `_serving`, `host_wall`, `reaping_note`, `_stop_build_servers`,
  `named_tests`, `discard_reports`, `_built_modules`.

One rule lives in a single place and is right there: `test_modules`, which only
`_built_modules` calls, because both indicators reach their modules through it. Adding a rule
to one path and not the other is the thing to check before this file is changed again, and
`tests/test_csharp_trace.py` holds the check for the two call sites that cost the most.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Iterable, Iterator
from pathlib import Path

from l1_analyzer import disclosure, toolchain
from l1_analyzer.boundary import boundary
from l1_analyzer.dotnet_flags import (
    NO_AUDIT,
    NO_NODE_REUSE,
    NO_NODE_REUSE_FLAG,
    WINDOWS_TARGETING,
    naming,
)
from l1_analyzer.dotnet_host import (
    PROCESS_TABLE,
    host_wall,
    process_table,
    reaping_note,
    stop_build_servers,
)
from l1_analyzer.dotnet_layout import (
    NO_TARGET,
    TESTING_PLATFORM,
    central_flags,
    named_tests,
    only_test_projects,
    solution,
    test_modules,
    testing_platform,
)
from l1_analyzer.dotnet_supplied import (
    _CONSOLE_VERSION,
    _COVERLET_VERSION,
    adapter_wanted,
    discard_reports,
    place_adapter,
    reports_now,
    supplied_tool,
)
from l1_analyzer.pytest_trace import (
    L1Result,
    _na,
    _run_untrusted,
    coverage_verdict,
    determinism_tally,
)

_BRANCHES_VALID = re.compile(r"<coverage[^>]*\bbranches-valid=\"(\d+)\"")
_BRANCHES_COVERED = re.compile(r"<coverage[^>]*\bbranches-covered=\"(\d+)\"")
# The line pair, read from the same element as the branch pair. Falsification criterion 6
# compares decision-space coverage against line coverage, and section 3.6 claims the line
# figure overstates verification by at least 2x, so the run has to carry both or the
# comparison needs a second five-day run to make.
_LINES_VALID = re.compile(r"<coverage[^>]*\blines-valid=\"(\d+)\"")
_LINES_COVERED = re.compile(r"<coverage[^>]*\blines-covered=\"(\d+)\"")
# `dotnet test` prints one of these banners only when the test runner actually executed a
# suite. Their absence means the build failed or no tests were discovered, not 0/5.
# `dotnet test` prints "Failed:     2" in its own banner. A non-zero count there is a test
# that failed; a zero count with a non-zero exit code is the build.
_NONZERO_FAILED = re.compile(r"Failed:\s*([1-9]\d*)")
_RAN = ("Passed!", "Failed!", "Passed: ", "Failed: ", "Total tests:", "Passed :", "Failed :")


# Where this machine keeps the SDKs that are NOT the one on PATH, one directory per root,
# each holding its own `dotnet` muxer. A root is a whole installation: `dotnet` resolves an
# SDK and a runtime from the directory the muxer sits in and nowhere else since .NET 7, so
# two roots side by side do not see each other and the one on PATH stays exactly what it was.
#
# Why there is more than one. 11 of the 72 unmeasured C# repositories pinned an SDK in their
# own global.json that the installed root could not serve, and `dotnet` then refuses the whole
# command: "A compatible .NET SDK was not found. Requested SDK version: 11.0.100". Six of the
# eleven are served by a second root (five asking for 11.0.1xx and Radarr for 10.0.404); the
# other five ask for something no release feed carries, four of them a 12.0.100-alpha daily
# build and dotnet/orleans an 11.0.100-rc.3 daily build with "rollForward": "disable". The .NET 11
# SDK was installed and removed again on 2026-11-11 for a good reason - the NEWEST installed
# SDK is the default for every repository that ships no global.json, so putting 11 beside 10
# in /usr/share/dotnet would have re-measured the whole panel under a toolchain none of the
# earlier rows were read with. A second root costs that nothing: only a repository whose
# global.json asks for it is ever handed it.
#
# On this machine (2026-11-11): /usr/share/dotnet holds 8.0.428, 9.0.320, 10.0.303 and
# 10.0.403; /opt/dotnet-alt/10 holds 10.0.404, which Radarr pins; /opt/dotnet-alt/11 holds
# 11.0.100, which App-vNext/Polly, BeyondDimension/SteamTools, icsharpcode/ILSpy and
# dotnet/roslyn pin. Every root carries the .NET and ASP.NET runtimes 3.1 and 5.0 through its
# own major, because a test host for net8.0 built by the SDK in one root looks for its runtime
# in that root too, and because a test project that still targets netcoreapp3.1 or net5.0
# otherwise ends in "No frameworks were found" rather than in a number. To add an SDK, install
# it into a new directory under /opt/dotnet-alt with `dotnet-install.sh --install-dir`;
# nothing here needs editing.
#
# One host dependency sits outside the roots. A test project targeting .NET Framework
# (net35, net452, net472, net48) runs under Mono on Linux or not at all, and VSTest says so:
# "Could not find 'mono' host. Make sure that 'mono' is installed on the machine and is
# available in PATH environment variable." pardeike/Harmony multi-targets five Framework
# versions beside five .NET ones, and the Framework halves aborted its run until Mono
# 6.8.0.105 was installed on 2026-11-11.
_ALTERNATE_ROOTS = Path("/opt/dotnet-alt")

_NO_DOTNET = "needs the dotnet SDK in PATH"
_UNKNOWN_SDK = "an unknown dotnet SDK"


@boundary
def _muxers() -> list[str]:
    """Every `dotnet` this machine offers, the one on PATH first.

    A boundary because it reads PATH and the filesystem, and `_serving` below calls it.

    PATH first so that a repository the installed root can serve is measured by it, whatever
    else is on the machine. The alternates follow in sorted order, which puts the lower major
    before the higher one and keeps a repository on the oldest SDK that will have it."""
    on_path = shutil.which("dotnet")
    # Both spellings of the muxer, because the file is `dotnet` on Linux and macOS and
    # `dotnet.exe` on Windows, and a Windows runner is being stood up for the repositories
    # whose test host cannot start here. `shutil.which` already knows that; a glob does not,
    # so an alternate root on that machine would have been invisible.
    alternates = sorted(str(found) for name in ("dotnet", "dotnet.exe")
                        for found in _ALTERNATE_ROOTS.glob(f"*/{name}"))
    return ([on_path] if on_path is not None else []) + alternates


def _cannot_serve(roots: int, said: str) -> str:
    """The refusal for a repository that pins an SDK no root on this machine can serve.

    A sentence rather than a line inside `_serving`, so it can be read as a value. It names
    how many roots were asked, because "no SDK was found" reads as an empty machine, and it
    keeps `dotnet`'s own words, because those name the version the repository asked for and
    this does not go looking for it a second time."""
    asked = f"the repository's own global.json asks for a .NET SDK none of the {roots} SDK " \
            f"roots on this machine can serve, so `dotnet` refused the command before " \
            f"building anything"
    return f"{asked}: {said}" if said else asked


def _serving(repo: Path, timeout_seconds: float) -> tuple[str, str] | str:
    """The `dotnet` whose root can serve this repository, and the SDK it resolved there - or
    the reason no root on this machine can serve it.

    `dotnet --version` is the question, asked with `cwd=repo` so the repository's own
    global.json answers it. The SDK implements rollForward, allowPrerelease, feature bands
    and the `paths` list, and this reimplements none of it: a root that prints a version can
    build the repository, and a root that refuses says why. dotnet/orleans pins
    11.0.100-rc.3.26522.148 with `"rollForward": "disable"` and no root prints a version for
    it, which is a fact about what that repository asks for rather than about this machine.

    The name goes into every measured details line, so it comes from the probe that chose the
    root rather than from a second call that might resolve a different one."""
    muxers = _muxers()
    if not muxers:
        return _NO_DOTNET
    refused = ""
    for dotnet in muxers:
        probe = _run_untrusted([dotnet, "--version"], cwd=repo, env=NO_NODE_REUSE,
                               timeout_seconds=min(timeout_seconds, 60))
        if probe.returncode == 0:
            named = toolchain.named(probe.stdout, probe.returncode, unknown=_UNKNOWN_SDK)
            # `dotnet --version` prints the bare number, so the name says what it is of.
            return dotnet, (named if named == _UNKNOWN_SDK else f"dotnet {named}")
        refused = disclosure.tail(probe.stdout, probe.stderr)
    return _cannot_serve(len(muxers), refused)


# Which attribute pair each counter is written with. Cobertura puts both on the <coverage>
# element, so one reader serves both and the counter is an argument rather than a second copy
# of the same function. L1.21.1 flagged the copies on 2026-11-10 and was right: the two
# readers left one shape behind once their names were erased.
_COUNTERS: dict[str, tuple[re.Pattern[str], re.Pattern[str]]] = {
    "branches": (_BRANCHES_COVERED, _BRANCHES_VALID),
    "lines": (_LINES_COVERED, _LINES_VALID),
}


def _totals(xml_text: str, counter: str) -> tuple[int, int] | None:
    """(covered, valid) for one counter from one Cobertura report, or None when absent.

    Covered first, because the verdict takes (covered, total) and the report writes the pair
    the other way round. One transposition is a coverage of 105%.

    None, never (0, 0), for a report carrying neither attribute. That is a schema this reader
    does not know, which is a different fact from a project with nothing to cover, and reading
    it as zero would publish Slop for a repository never measured.
    """
    covered_pattern, valid_pattern = _COUNTERS[counter]
    covered, valid = covered_pattern.search(xml_text), valid_pattern.search(xml_text)
    if covered is None or valid is None:
        return None
    return int(covered.group(1)), int(valid.group(1))


def _all_totals(reports: list[str], counter: str) -> tuple[int, int] | None:
    """(covered, valid) for one counter, summed over every report one run wrote.

    Coverlet writes one report per test project, into a directory it names with a fresh GUID
    each run. This read `reports[0]` of a sorted list until 2026-11-10, so a solution with
    several test projects was scored on whichever GUID happened to sort first, and the figure
    changed between runs of the same unchanged repository. microsoft/semantic-kernel writes 34
    reports: the first alone gave 434 of 4705 branches on one run and 0 of 6837 on another,
    and all 34 summed give 20449 of 206658. A measurement that moves when nothing moved is
    not a measurement, and the arbitrary one read low far more often than high, because a
    report holds one project's own assembly and the audit asked about the tree.

    Java sums every execution-data file for the same reason, and its comment says Gradle
    writes one per test task. The two languages answer the same question the same way now.

    None when no report carried the attributes at all. A report that carries them and counts
    zero contributes its zero and is not an absence, so a project whose tests covered nothing
    lowers the total rather than vanishing from it.
    """
    pairs = [found for found in (_totals(text, counter) for text in reports)
             if found is not None]
    if not pairs:
        return None
    return sum(c for c, _ in pairs), sum(v for _, v in pairs)


# What each driver did, and what its silence means, in the words the row carries. A reader of
# a C# number has to be able to tell which door it came through, because one number came from
# a data collector inside the VSTest host and the other from assemblies instrumented on disk
# before the platform runner started them.
_SENTENCES: dict[str, tuple[str, str]] = {
    "collector": (
        f'from `dotnet test --collect "XPlat Code Coverage"`, coverlet {_COVERLET_VERSION} '
        f'supplied by this harness',
        f"the suite ran and the coverlet {_COVERLET_VERSION} collector this harness supplied "
        f"wrote no Cobertura report, so nothing traced the code under test"),
    "console": (
        f'from the coverlet {_CONSOLE_VERSION} console driver supplied by this harness, '
        f'instrumenting the built test projects and running `dotnet test --no-build` over '
        f'them, because this repository opts `dotnet test` into {TESTING_PLATFORM} and no '
        f'VSTest collector can attach to that runner',
        f"the suite ran under the coverlet {_CONSOLE_VERSION} console driver this harness "
        f"supplied and no Cobertura report was written, so nothing traced the code under "
        f"test"),
}


# What a report carrying no branches means, in the two cases our own reading can tell apart.
#
# The first is a cause: coverlet excludes the test assembly, so a repository whose code under
# test lives inside its test project has nothing left to instrument, and moving it out is a
# repair the reader can make.
#
# The second is what is certain when that cause is impossible. MahApps/MahApps.Metro passes
# 2,645 tests, writes reports with no branches, and already keeps its code under test in
# `src/MahApps.Metro`, a separate project its tests reference. Offering the first sentence
# there sent a reader to do what the repository had already done. A refusal that guesses wrong
# is worse than one that says less, because the reader spends their time on our guess.
# Reported from a Windows runner on 2026-11-12.
_NOTHING_TO_COVER = {
    True: "no branches instrumented; the code under test may be in the test assembly "
          "(coverlet excludes it) - put it in a separate project the tests reference",
    False: "coverlet wrote its reports and none of them carried a branch, and the target "
           "names projects besides its test projects, so the code under test is not inside "
           "the test assembly this harness excluded. What stopped those projects being "
           "instrumented is not in what this run read",
}


def _coverage_verdict(branches: tuple[int, int] | None, returncode: int, sdk: str,
                      timeout_seconds: float, said: str,
                      lines: tuple[int, int] | None, driver: str, a_test_ran: bool | None,
                      note: str, tests_only: bool) -> L1Result:
    """L1.19 from a finished run and what the Cobertura report carried. No I/O, so it can be
    asserted as a value.

    `branches` is the report's (covered, valid) pair, or None when the run wrote no
    coverage.cobertura.xml at all. Absence is a case here rather than a pair of zeroes because
    the two say different things: no report means a suite ran and nothing traced it, while
    `branches-valid="0"` means the collector ran and found nothing with a branch in it. Both
    are n/a, and each names its own remedy.

    A run where no test executed never reaches here. Its caller refuses first, because the
    sentence below would blame a collector for a test host that never started.

    The decision itself lives in pytest_trace, written once for every language whose tool
    hands back a covered-and-total pair. What stays here is C#'s arithmetic, coverlet counts
    covered and VALID where valid is already the total, and C#'s sentences.

    `tests_only` is whether every project the target names is itself a test project, which is
    the only thing that decides which of the two no-branches sentences can be true. It is
    passed rather than read here, because this function does no I/O and the answer is a fact
    about the repository's own files.

    `note` says how the suite was run when that was not simply the whole target: how many of a
    solution's test projects ran one at a time, or how many built modules the console driver
    instrumented. It joins the sentence naming the driver, because that sentence is the only
    part of a MEASURED row a reader sees - `said` is appended to the refusals and not to the
    figure - and a share measured over part of a suite cannot be read without its
    denominator."""
    covered, total = (None, None) if branches is None else branches
    how, no_report = _SENTENCES[driver]
    return coverage_verdict(
        covered=covered, total=total, returncode=returncode,
        timeout_seconds=timeout_seconds,
        no_report=no_report,
        nothing_to_cover=_NOTHING_TO_COVER[tests_only],
        how=how + note, toolchain=sdk, said=said,
        lines=lines, a_test_ran=a_test_ran)


def _printed(stdout: str, stderr: str) -> str:
    """Both of a run's streams as one text, so a reason printed on either one is read.

    `dotnet test` prints its build and its test banners on stdout and the test host's own
    refusal to start on stderr, and `disclosure.tail` reads the second stream only when the
    first is empty. Cysharp/UniTask ended on stdout with "A total of 1 test files matched the
    specified pattern" while stderr named the .NET 7 runtime its test host needs and could not
    find, so the refusal kept the line saying a run began and threw away the line saying why
    it stopped. Devolutions/UniGetUI and MathewSachin/Captura refused the same way."""
    return f"{stdout}\n{stderr}"


# What a run says when nothing executed, and what that costs if it is read as a measurement.
# Coverlet writes its report when the test session closes, whether or not a test ran, so a
# test host that failed to start leaves a report counting zero covered branches out of
# thousands. UniGetUI's run left 0 of 432 after its arm64 test host found no arm64 runtime:
# 0.0 per cent, which bands Slop and reads as a project whose tests reach nothing.
_NOTHING_RAN = ("`dotnet test` printed no run summary, so no test executed; a report left by "
                "a run that executed nothing counts zero for every branch in the tree")


def _per_project_note(ran: int, named: int) -> str:
    """The clause a measured row carries when the suite was run project by project. No I/O.

    The denominator is the point. A figure from 4 of a solution's 11 test projects is a real
    measurement of a smaller thing, and a reader who is not told the denominator reads it as
    the whole suite."""
    return (f", run against {ran} of the {named} test projects the solution names, one at a "
            f"time, because a run against the whole solution built nothing")






def _one_run(dotnet: str, repo: Path, arguments: list[str], directory: str | None,
             timeout_seconds: float) -> subprocess.CompletedProcess[str]:
    """One `dotnet test`, run again with a supplied adapter when the first one found no tests.

    The second run is `--no-build`, because the adapter has just been written into the build
    output and a rebuild would be the one thing that could remove it. Only after a refusal
    naming a missing adapter, so a repository whose tests run is never run twice."""
    before = reports_now(directory)
    run = _run_untrusted([dotnet, "test", *arguments], cwd=repo, env=NO_NODE_REUSE,
                         timeout_seconds=timeout_seconds)
    printed = _printed(run.stdout, run.stderr)
    if run.returncode == 124 or _ran_tests(printed):
        return run
    discard_reports(directory, before)
    wanted = adapter_wanted(printed)
    if wanted is None:
        return run
    beside, shape = wanted
    source = supplied_tool(shape)
    if isinstance(source, str):
        return run
    place_adapter(beside, source)
    again = _run_untrusted([dotnet, "test", *arguments, "--no-build"], cwd=repo,
                           env=NO_NODE_REUSE, timeout_seconds=timeout_seconds)
    if not _ran_tests(_printed(again.stdout, again.stderr)):
        discard_reports(directory, before)
    return subprocess.CompletedProcess(
        again.args, again.returncode,
        f"{printed}\n[{shape} adapter supplied by this harness]\n"
        f"{_printed(again.stdout, again.stderr)}", "")


def _suite(dotnet: str, repo: Path, target: str, testing_platform: bool,
           extra: list[str], directory: str | None,
           timeout_seconds: float) -> tuple[subprocess.CompletedProcess[str], str]:
    """One run of the repository's own suite, and the clause saying how it was run.

    The whole target first, which is what `dotnet test` is for. When that executes no test
    and the target is a solution, each test project the solution names is run on its own, and
    the runs are combined into one.

    Why the second half exists. `dotnet test <solution>` builds every project the solution
    names, and one project that cannot build on Linux fails the build and no test runs, so
    the test projects beside it are never built either. louthy/language-ext ships
    Samples/TestBed.WPF, which asks LanguageExt.Core for net8.0-windows7.0 while the library
    ships net10.0, and that one sample costs the repository its whole measurement; the
    solution also names LanguageExt.Tests, which builds and runs by itself.
    PrismLibrary/Prism ships a MAUI sample needing the maui-tizen workload beside WPF test
    projects that need nothing. The same wall stops lepoco/wpfui and
    babalae/better-genshin-impact: a WPF test host has no Microsoft.WindowsDesktop.App on
    Linux, and the portable test projects in those solutions do not need one.

    Nothing of the project is edited, skipped or disabled by this. Every test project the
    solution names is run; the ones that cannot build on this operating system report that
    they cannot, and the row says how many of them ran. The alternative was a row saying the
    repository's tests do not run, which is a worse answer to the same question.

    The projects share what is left of the indicator's budget, in order, exactly as
    `_traced_modules` shares it. The clock ends the loop rather than the measurement: once a
    project has run, a later one that runs out of seconds is dropped and the row says how many
    ran, because a suite of 40 test projects where the 12th hit the wall measured 11 and a
    timeout verdict would throw all 11 away. When the clock beats the first one, the timeout IS
    the result and 124 is handed back.
    """
    started = time.monotonic()
    central = central_flags(repo)
    # `named` and not `naming`: the local used to shadow nothing, because the function was
    # `_naming` and lived in this file. It moved to dotnet_flags on 2026-11-12 under its own
    # name, and a local of the same name then shadowed it one loop later.
    named = naming(target, testing_platform)
    whole = _one_run(dotnet, repo, [*named, *central, *extra], directory, timeout_seconds)
    if _ran_tests(_printed(whole.stdout, whole.stderr)):
        return whole, ""
    named = named_tests(repo, target)
    if not named:
        return whole, ""
    spoken, codes, ran = [_printed(whole.stdout, whole.stderr)], [], 0
    for project in named:
        left = timeout_seconds - (time.monotonic() - started)
        if left <= 0:
            if ran == 0:
                codes.append(124)
            break
        one = _one_run(dotnet, repo, [*naming(project, testing_platform), *central, *extra],
                       directory, left)
        printed = _printed(one.stdout, one.stderr)
        if one.returncode == 124 and ran > 0:
            break
        codes.append(one.returncode)
        ran += 1 if _ran_tests(printed) else 0
        spoken.append(f"[{project}] {printed}")
    # The count last, so `disclosure.tail` keeps it: a refusal and a list of failing runs both
    # read the end of this output, and the denominator belongs in both. The projects' own
    # output is kept even when none of them ran, because "no test project built" with the
    # whole-solution tail behind it sends a reader to the sample that broke the build, while
    # the test projects' own refusals say what stopped each of them.
    return (subprocess.CompletedProcess(named, _combined_code(codes),
                                        "\n".join(spoken) + f"\n{ran} of {len(named)} test "
                                        f"projects named by {target} ran", ""),
            _per_project_note(ran, len(named)) if ran else "")


def _vstest_run(dotnet: str, repo: Path, target: str, directory: str,
                timeout_seconds: float) -> tuple[subprocess.CompletedProcess[str] | str, str]:
    """One `dotnet test` run with coverlet's data collector attached, or the reason there was
    none to attach."""
    adapter = supplied_tool("collector")
    if isinstance(adapter, str):
        return adapter, ""
    return _suite(dotnet, repo, target, False,
                  ["--collect:XPlat Code Coverage",
                   "--test-adapter-path", str(adapter),
                   "--results-directory", directory],
                  directory, timeout_seconds)


@boundary
def _built_modules(dotnet: str, repo: Path, target: str, started: float,
                   timeout_seconds: float) -> tuple[list[Path],
                                                    subprocess.CompletedProcess[str]]:
    """This target's built test modules and the build that produced them.

    A boundary because it runs builds and then reads the output directories they wrote.

    The whole target first. When that leaves no test module, each test project the target
    names is built on its own, which is the decision `_suite` already makes one step later for
    `dotnet test`. Until 2026-11-12 it was made there and not here, so the two indicators
    disagreed about whether a repository had a buildable test project in the same run on the
    same clone: files-community/Files ships a C++ project the dotnet CLI's MSBuild cannot
    import at all, "error MSB4278 ... may require MSBuild.exe in order to be imported
    successfully", so the whole-solution build left nothing and L1.19 read n/a while L1.20
    reported 0/1 over one of its two test projects. dotnet/wpf is the same wall twice over,
    with a native TraceWpp.exe beside the C++ projects and seven test projects in managed
    directories under src/Microsoft.DotNet.Wpf/tests/UnitTests.

    Building the test projects one at a time skips what they do not reference, which is why
    this is the fix rather than putting a C++ toolset on the runner: the test projects are
    managed and the projects that cannot build are not in their graph.

    The build handed back is the whole-target one when it produced modules, and otherwise the
    last per-project build, so a refusal quotes a build that actually failed to produce
    anything rather than one that was superseded.
    """
    whole = _run_untrusted([dotnet, "build", target, WINDOWS_TARGETING, NO_AUDIT,
                            NO_NODE_REUSE_FLAG, *central_flags(repo)],
                           cwd=repo, env=NO_NODE_REUSE, timeout_seconds=timeout_seconds)
    found = test_modules(repo, target)
    if found or whole.returncode == 124:
        return found, whole
    spoken, last = [_printed(whole.stdout, whole.stderr)], whole
    for project in named_tests(repo, target):
        left = timeout_seconds - (time.monotonic() - started)
        if left <= 0:
            break
        last = _run_untrusted([dotnet, "build", project, WINDOWS_TARGETING, NO_AUDIT,
                               NO_NODE_REUSE_FLAG, *central_flags(repo)],
                              cwd=repo, env=NO_NODE_REUSE, timeout_seconds=left)
        spoken.append(f"[{project}] {_printed(last.stdout, last.stderr)}")
    return test_modules(repo, target), subprocess.CompletedProcess(
        last.args, last.returncode, "\n".join(spoken), "")


def _platform_run(dotnet: str, repo: Path, target: str, directory: str,
                  timeout_seconds: float) -> tuple[subprocess.CompletedProcess[str] | str, str]:
    """The suite run under the coverlet console driver, for a repository whose `dotnet test`
    is Microsoft.Testing.Platform - or the reason there was no run.

    `dotnet build` first, because the console driver rewrites assemblies that already exist.
    Then the built test modules are found. Then each one is run with the driver as its parent.

    The build's exit code is not a gate. A solution with one Windows project fails to build
    that project on Linux and builds the portable test projects beside it, and those are the
    ones the number comes from; what decides is whether any test module was built at all. When
    none was, the build's own last words are the refusal, because they say why."""
    driver = supplied_tool("console")
    if isinstance(driver, str):
        return driver, ""
    started = time.monotonic()
    built, build = _built_modules(dotnet, repo, target, started, timeout_seconds)
    # One budget for the indicator, not one per command. `dotnet test` on the VSTest path
    # builds and runs under a single timeout, so a platform-runner repository gets the same
    # seconds in total and what the build spends the suite does not have. A build that ate
    # the whole budget is handed back as it is: its returncode of 124 is the timeout the
    # caller already knows how to report, and "no built test project" would blame the
    # repository for a clock.
    if build.returncode == 124 or timeout_seconds - (time.monotonic() - started) <= 0:
        return build, ""
    modules = built
    if not modules:
        said = _run_summary(_printed(build.stdout, build.stderr))
        nothing = (f"`dotnet build {target}` left no built test project for the coverlet "
                   f"{_CONSOLE_VERSION} console driver to instrument")
        return (f"{nothing}: {said}" if said else nothing), ""
    # This path is already one run per built test module, so a solution with one project that
    # will not build on Linux costs that project and not the measurement. The note says how
    # many modules were instrumented, for the same reason the VSTest fallback says how many
    # test projects ran: a share measured over part of a suite needs its denominator on the
    # row.
    return (_traced_modules(dotnet, driver, repo, modules, directory, started,
                            timeout_seconds),
            f", instrumenting {len(modules)} built test "
            f"{'module' if len(modules) == 1 else 'modules'}")


def _combined_code(codes: list[int]) -> int:
    """One exit code for a suite that ran as several programs. No I/O, so it is a value.

    A timeout first, because a run that was cut off is not a run whose tests failed and the
    verdict says so in different words. Otherwise the first failure, because `dotnet test`
    exits non-zero when any test fails and this stands in for it. Zero only when every module
    exited zero."""
    if 124 in codes:
        return 124
    return next((code for code in codes if code != 0), 0)


def _traced_modules(dotnet: str, driver: Path, repo: Path, modules: list[Path],
                    directory: str, started: float,
                    timeout_seconds: float) -> subprocess.CompletedProcess[str]:
    """Every built test module run with the coverlet console driver as its direct parent, the
    reports merged into one.

    One run per module rather than one run wrapping `dotnet test`, and the difference is the
    whole measurement. Wrapping the command was tried first and produced a report nobody
    should publish: tui-cs/Terminal.Gui, whose 18,972 tests pass, read 34 of 5,741 branches,
    while a direct run against one naudio/NAudio module in the same hour read 80.43 per cent
    of NAudio.Core. Coverlet reads a module's hits back after the process it started exits,
    and the platform runner starts each test project as a program of its own, two steps down;
    those hits did not come back. So the driver starts the program itself.

    The modules share the remaining budget in order, each handed what is left of it, so a
    repository on this path is allowed exactly the seconds the VSTest path is allowed. A
    module that runs out leaves 124 behind and the row says the suite timed out rather than
    reporting the share the modules before it happened to reach.

    `--merge-with` is how coverlet adds a run to the reports already written, and the merge is
    by module name, so the copy of the library in each test project's output folder counts
    once. Every run asks for the merge, including the first, which has nothing to merge with:
    checked against coverlet 10.1.0 on 2026-11-11, a `--merge-with` naming a file that is not
    there writes its report and exits zero. The alternative was to ask the filesystem whether
    the file had appeared yet, which is a read in the middle of a loop that is otherwise all
    command-building."""
    excluded = [argument for module in sorted({module.stem for module in modules})
                for argument in ("--exclude", f"[{module}]*")]
    merged = Path(directory) / "coverage.json"
    spoken: list[str] = []
    codes: list[int] = []
    for module in modules:
        left = timeout_seconds - (time.monotonic() - started)
        if left <= 0:
            codes.append(124)
            break
        before = reports_now(directory)
        run = _run_untrusted(
            [dotnet, str(driver / "coverlet.console.dll"), str(module.parent),
             # The test assemblies themselves, instrumented and then left out of the count.
             # The collector leaves them out by default; the console driver, handed a
             # directory rather than one assembly, cannot tell which assembly holds the
             # tests. Measured on naudio/NAudio, 2026-11-11: with nothing excluded the report
             # carried NAudio.Core.Tests at 92.8 per cent of its own branches beside the four
             # product assemblies, so the figure counted the repository's test code as code
             # under test and the two drivers were not measuring the same thing.
             *excluded,
             # `dotnet <module>.dll` rather than the native apphost beside it. Both start
             # the same test program, and a project that sets `UseAppHost=false` ships only
             # the dll, so naming the dll is the form that is always there. It also keeps
             # the run under the SDK root the repository's global.json chose.
             "--target", dotnet, "--targetargs", str(module),
             "--merge-with", str(merged),
             "--format", "json", "--format", "cobertura",
             "--output", f"{directory}/"],
            cwd=repo, env=NO_NODE_REUSE, timeout_seconds=left)
        codes.append(run.returncode)
        printed = _printed(run.stdout, run.stderr)
        spoken.append(f"[{module.stem}] {printed}")
        # A module that executed no test leaves a report counting zero for every branch it
        # instrumented, and every report in this directory is summed. The VSTest path has
        # thrown those away since the hour the retry that makes them possible was written;
        # this path summed them, which is the same asymmetry as the two the Windows runner
        # found, one indicator's rule missing from the other's. A module whose host would not
        # start would have published its whole denominator with a zero numerator.
        if not _ran_tests(printed):
            discard_reports(directory, before)
    return subprocess.CompletedProcess([str(driver)], _combined_code(codes),
                                       "\n".join(spoken), "")


# Which driver measures a repository: the one its own `dotnet test` can carry. Two tables
# rather than one of pairs, so the name travels as a name: it is what the row says and what
# the edge below is handed, and a function passed through that edge would make it something
# other than an edge.
_DRIVER_FOR = {True: "console", False: "collector"}
_DRIVERS = {"console": _platform_run, "collector": _vstest_run}


def decision_space_coverage(repo: Path, timeout_seconds: float, runtime_override: str | None) -> L1Result:
    """L1.19 for C#: branch coverage from the repository's own suite, traced by coverlet. Bands
    match the spec: >90% Healthy, 60-90% Not Healthy, <60% Slop. `runtime_override` is accepted
    for a uniform harness signature and ignored: `dotnet` selects the SDK from the repo itself.

    Two drivers, because `dotnet test` is two commands. A repository on VSTest takes coverlet's
    data collector on the command line. A repository that opted into Microsoft.Testing.Platform
    takes no collector at all, and until 2026-11-11 this refused those 17 repositories by name;
    they are now measured by the console driver instead, which instruments the built test
    projects on disk. Everything after the run is the same for both, and says which ran."""
    target = solution(repo)
    if target is None:
        return _na(NO_TARGET)
    driver = _DRIVER_FOR[testing_platform(repo)]
    serving = _serving(repo, timeout_seconds)
    if isinstance(serving, str):
        return _na(serving)
    dotnet, sdk = serving
    # What this machine could not do, read before the run and carried onto the row beside what
    # the run did. See `reaping_note`.
    host = reaping_note(process_table(PROCESS_TABLE))
    # Whether a report with no branches in it could be explained by the code under test being
    # inside the test assembly. See `_NOTHING_TO_COVER`. `is True` because the reader answers
    # None when it could not read the target at all, and a target nobody could read does not
    # license either sentence; the shorter one is what is left.
    tests_only = only_test_projects(repo, target) is True
    try:
        run, texts, note = _reports_of(driver, dotnet, repo, target, timeout_seconds)
    finally:
        # Every path out of the run, including a raised one: what it started has to stop
        # before the next repository is measured beside it.
        stop_build_servers(dotnet, repo)
    if isinstance(run, str):
        return _na(run)
    output = _printed(run.stdout, run.stderr)
    said = _run_summary(output)
    if run.returncode == 124:
        return _coverage_verdict(None, run.returncode, sdk, timeout_seconds, said, None,
                                 driver, _ran_tests(output), note + host, tests_only)
    if not _ran_tests(output):
        wall = host_wall(dotnet, output)
        return _na(f"{_NOTHING_RAN} (under {sdk}): {said}{wall}" if said
                   else f"{_NOTHING_RAN} (under {sdk}){wall}")
    if not texts:
        return _coverage_verdict(None, run.returncode, sdk, timeout_seconds, said, None,
                                 driver, _ran_tests(output), note + host, tests_only)
    branches = _all_totals(texts, "branches")
    lines = _all_totals(texts, "lines")
    if branches is None:
        return _na(f"cobertura report had no branch counts: {said}" if said
                   else "cobertura report had no branch counts")
    return _coverage_verdict(branches, run.returncode, sdk, timeout_seconds, said, lines,
                             driver, _ran_tests(output), note + host, tests_only)


@boundary
def _reports_of(driver: str, dotnet: str, repo: Path, target: str,
                timeout_seconds: float) -> tuple[subprocess.CompletedProcess[str] | str,
                                                 list[str], str]:
    """The finished suite run, the text of every Cobertura report it wrote, and the clause
    saying how the suite was run.

    The edge of L1.19: it makes the directory the reports land in, drives one of the two
    coverlet drivers at it, and reads back what turned up. Nothing here decides anything, so
    the grading above is a pure reading of a run and a list of report texts.

    The reports are read inside the directory's lifetime, because the directory is removed
    when it closes and a path handed out of here would name a file that no longer exists.
    An empty list is a run that wrote no report, which is a case the grading names."""
    with tempfile.TemporaryDirectory(prefix="l1-cscov-") as directory:
        run, note = _DRIVERS[driver](dotnet, repo, target, directory, timeout_seconds)
        if isinstance(run, str):
            return run, [], note
        return run, [report.read_text(errors="ignore")
                     for report in sorted(Path(directory).rglob("coverage.cobertura.xml"))], note


# One `dotnet test` run summary and the target framework it belongs to. The runner prints one
# of these per framework, each ending in the assembly and its target: "Passed!  - Failed: 0,
# Passed: 2645, Skipped: 0, Total: 2645, Duration: 2m 14s - MahApps.Metro.Tests.dll (net6.0)".
_RUN_SUMMARY_LINE = re.compile(r"^\s*(Passed|Failed)!.*?\(([^()]+)\)\s*$", re.MULTILINE)


def _across_targets(output: str) -> str:
    """Every target framework this run reported, with what each one said, or nothing when it
    reported fewer than two. No I/O, so it is a value.

    A multi-targeted suite prints one summary per framework and the tail keeps the end, so a
    reader of the row saw whichever came last. MahApps/MahApps.Metro builds for net462, net6.0,
    net8.0-windows and net9.0-windows; net462 and net6.0 each passed 2,645 tests and the two
    newer targets fail real assertions, so the run exits non-zero because tests failed and
    "0 of 1 runs passed cleanly" is honest. What a reader could not do was reconcile that count
    with the "Passed! - Failed: 0, Passed: 2645" the tail had kept. Measured on a Windows
    runner on 2026-11-12.

    Nothing for a single-target suite, whose tail already says everything there is to say."""
    found = _RUN_SUMMARY_LINE.findall(output)
    if len(found) < 2:
        return ""
    said = ", ".join(f"{target} {verdict.lower()}" for verdict, target in found)
    return f" | across {len(found)} target frameworks: {said}"


def _run_summary(output: str) -> str:
    """What one `dotnet test` run said, for a refusal or for the list of runs that failed.

    The END of the output. This passed `_first_line` until 2026-11-10, and `dotnet test`
    opens with "Determining projects to restore...", so every failing run was described by a
    line that says only that the command started. Three C# repositories re-measured that day
    reported `0/5` runs passed with that sentence against all three. `dotnet test` prints its
    counts last, as "Failed! - Failed: 3, Passed: 40".

    And every target framework the run reported, after the tail, because the end of the output
    is one framework's summary when a suite multi-targets. See `_across_targets`.
    """
    return disclosure.tail(output, "") + _across_targets(output)


def _ran_tests(output: str) -> bool:
    """True when `dotnet test` actually built and ran a suite, false when nothing ran (a build
    error, a test host that would not start, or a project with no discovered tests).

    Both indicators ask it. For L1.20 it separates a real determinism data point from a suite
    that never executed. For L1.19 it decides whether a Cobertura report is evidence at all:
    coverlet writes one when the session closes whether or not a test ran, so a report alone
    does not say that anything was traced."""
    return any(marker in output for marker in _RAN)


# HOW MANY TESTS ONE `dotnet test` RUN REPORTED. The runner prints its summary once per
# target framework, so a multi-targeted suite prints several and they sum:
# "Passed!  - Failed: 0, Passed: 2645, Skipped: 0, Total: 2645, Duration: 2m 14s".
#
# `_RAN`, `_RUN_SUMMARY_LINE` and `_NONZERO_FAILED` all read that line already and none of
# them kept the number, so a kept answer could say a suite passed and not say how many tests
# did. `_run_summary` is appended only on a refusal or a failed run, so the counts survived
# exactly when the suite did badly and vanished when it passed. The count is the most direct
# evidence that a suite executed, which is the only question a repair pass asks. The C# lane
# had to run three suites a second time by hand on 2026-11-13 to answer it, because not one
# of the 75 kept answers held a count.
_RUN_TOTAL = re.compile(r"\bTotal:\s*(\d+)")


def _tests_counted(output: str) -> int | None:
    """How many tests this run reported, summed over every framework's summary, or None when
    the run printed no count. Reads a string and decides nothing else."""
    found = [int(number) for number in _RUN_TOTAL.findall(output)]
    return sum(found) if found else None


def _counting(runs: Iterable[tuple[int, str]], into: list[int]) -> Iterator[tuple[int, str]]:
    """Each run passed straight through, with the count it reported appended to `into`.

    AT MODULE LEVEL AND NOT INSIDE THE VERDICT, because `_determinism_verdict` may hold no
    loop of its own: `test_neither_language_keeps_a_loop_of_its_own` parses that function and
    fails on any `for` or `while`, since a language that keeps its own loop is a language that
    can drift on any of the four rules the shared tally owns. This loop counts tests and not
    runs, and the guard cannot tell the difference, which is the right way round for a guard
    on the rule the whole panel rests on.

    A generator, so the tally still decides when to stop reading. `determinism_tally` stops
    once a run proves the suite cannot run, and `outcomes` MAKES each run as it is read, so
    anything eager here runs a stranger's suite five times to learn what the first run
    settled.
    """
    for code, output in runs:
        found = _tests_counted(output)
        if found is not None:
            into.append(found)
        yield code, output


def _determinism_verdict(outcomes: Iterable[tuple[int, str]], sdk: str,
                         timeout_seconds: float) -> L1Result:
    """L1.20 for C# from finished `dotnet test` runs. See pytest_trace.determinism_tally for
    the rules; only the words are here, and they are C#'s own. `dotnet test` has no seed CLI,
    so an attempt is a run whose order the scheduler varied, never a seed.

    The signature is C#'s half of a contract and not C#'s own: `test_one_determinism_tally`
    calls this and Java's with one set of arguments, because the two bodies are one rule. A
    .NET root was taken here for a sentence about a missing Windows runtime on 2026-11-12, and
    that dropped C# out of four of those cross-language tests, which is how a tracer stops
    being held to the shared rule at all. The sentence is applied by `test_determinism` below
    instead, which holds the root already."""
    # COUNTED AS THE TALLY READS THE RUNS, never by materialising them first. `outcomes` is a
    # generator that MAKES each run as it is read, and `determinism_tally` stops reading it
    # once a run proves the suite cannot run at all. A `list()` here, which is how this was
    # first written, ran a stranger's suite five times to learn what the first run had already
    # settled, and `test_a_terminal_run_stops_the_remaining_runs_from_being_made` caught it.
    counted: list[int] = []

    def why_nothing_ran(_returncode: int, output: str) -> str:
        """Why one run executed no test, in `dotnet test`'s own last words.

        C# passed a reader that ignored its argument until 2026-11-11, so eleven of the 22
        C# rows then measured said only "no test project built or executed" and none said
        which of five unrelated walls the run hit: a C++ project needing MSBuild.exe
        (files-community/Files), a WPF test host with no Microsoft.WindowsDesktop.App on
        Linux (babalae/better-genshin-impact), a solution naming projects that are not in
        the clone (StockSharp), a test assembly built for arm64 on an x64 host
        (Devolutions/UniGetUI), and a net7.0 test host with no .NET 7 runtime installed
        (Cysharp/UniTask). Each sends a reader somewhere different."""
        said = _run_summary(output)
        sentence = f"no test project built or executed under {sdk}"
        return f"{sentence}: {said}" if said else sentence

    tallied = determinism_tally(
        _counting(outcomes, counted),
        {"unit": "run",
         "timed_out": "a run timed out",
         "no_runs": "no `dotnet test` runs were made; determinism not measured",
         "describe": f"`dotnet test` runs passed cleanly (order is scheduler-varied, "
                     f"not seed-controlled; under {sdk})",
         # Two walls end here and the sentence has to fit both. A build that failed after a
         # tested project passed is one. A test host that could not start is the other, and
         # `dotnet test` reports it the same way: every test that ran passed, VSTest printed
         # "Test Run Aborted", and the command exited non-zero. pardeike/Harmony, measured on
         # 2026-11-11, multi-targets five .NET Framework versions beside five .NET ones, and
         # its netcoreapp3.1 host crashed with "No usable version of libssl was found" on a
         # host carrying OpenSSL 3, which .NET Core 3.1 does not support. Calling that a
         # build failure sent a reader to a build that was fine.
         "build_failed": f"every test that ran passed and the run still exited non-zero, "
                         f"which is a build that failed or a test host that never started "
                         f"rather than a flaky suite, under {sdk}"},
        _ran_tests,
        _run_summary,
        why_nothing_ran,
        # `dotnet test` prints "Failed: N" in its own banner, and "Failed!" when a test
        # failed. Either says a test failed rather than the build.
        lambda output: "Failed!" in output or _NONZERO_FAILED.search(output) is not None,
        timeout_seconds=timeout_seconds,
    )
    # THE COUNT GOES ON AFTER THE TALLY, because the tally's own sentence is settled before a
    # single run has been read and the count is only known once they have. The largest count
    # any run reported, not the sum across runs: five runs of one suite are the same tests
    # five times. Silent when no run printed a count, which is what stops a row reading
    # "0 tests reported" over a runner whose summary is worded differently.
    if counted:
        # Both: the field is what the verdict reads and the sentence is what a person reads.
        # The field alone would leave every printed row silent about its own test count, and
        # the sentence alone is prose, which nothing may decide from. See `L1Result`.
        tallied["tests_reported"] = max(counted)
        tallied["details"] = f"{tallied['details']}; {max(counted)} tests reported"
    return tallied


# How many runs a repair pass makes, when it is not the five the registered definition asks
# for. The authoritative panel is re-run with one repository in flight on an idle box, because
# L1.20 under contention records the host's load as the project's flakiness; during a repair
# pass the only question is whether the suite executes at all, and five runs of it answer the
# same question as one while stranding five times as many processes. Unset means five, so the
# final run is untouched. The Python lane reads the same name inside `determinism_tally`; both
# cap the same count and the lower of the two wins.
_SEEDS = "PANEL_SEEDS"


def _requested(runs: int) -> int:
    """How many runs to make: what the caller asked for, or fewer when a repair pass says so.
    Reads the environment, decides nothing else."""
    asked = os.environ.get(_SEEDS, "").strip()
    return min(runs, int(asked)) if asked.isdigit() and int(asked) > 0 else runs


def _withheld(verdict: L1Result, partial: list[str], host: str) -> L1Result:
    """The same verdict with no band, when part of the suite never ran. No I/O, so it is a
    value.

    A count of clean runs over SOME of a solution's test projects is not comparable with a
    count over all of them, and the band is what claims it is: 5 of 5 over two of nine test
    projects reads in a column of bands exactly like 5 of 5 over nine. A caveat in the prose
    beside a clean band is read as a clean band, because a reader comparing the column never
    sees the sentence. So the count and the share stay and the band goes.

    `partial` holds the clauses the runs produced, one per run that fell back to running test
    projects one at a time; an empty list leaves the band alone. `host` is what this machine
    could not do, which is appended either way: a row has to carry it whether or not the band
    was withheld."""
    if partial:
        share = "; ".join(dict.fromkeys(clause.lstrip(", ") for clause in partial))
        verdict = {**verdict, "band": "n/a",
                   "details": f"{verdict.get('details', '')} - no band, because part of the "
                              f"suite never ran: {share}"}
    if not host:
        return verdict
    return {**verdict, "details": f"{verdict.get('details', '')}{host}"}


def _framework_of(module: Path) -> str:
    """The target framework a built module was compiled for, from its own output path, or its
    file name when the path does not say. No I/O, so it is a value.

    `bin/Debug/net462/MahApps.Metro.Tests.dll` names the framework in the directory above the
    assembly, which is where the SDK puts it."""
    return module.parent.name or module.stem


def _which_failed(failed: list[str], of: int) -> list[str]:
    """One line naming the hosts that exited non-zero, or nothing when none did. A value.

    Nothing when every host passed, because a run with no failure has nothing to attribute,
    and nothing when every host failed either: "all 4 of 4" is what the count already says and
    repeating it would push the reason out of a tail that keeps the end."""
    if not failed or len(failed) >= of:
        return []
    return [f"{len(failed)} of the {of} built test hosts exited non-zero: "
            f"{', '.join(sorted(set(failed)))}"]


def _per_module_note(ran: int, of: int) -> str:
    """The clause a row carries when the count is over some of a tree's test modules. No I/O.

    The same disclosure `_per_project_note` makes for the VSTest path, in the words of this
    one: there the unit is a test project the solution names, here it is a built module."""
    return (f", counted over {ran} of the {of} built test modules, because the others started "
            f"no test on this host")


def _module_outcomes(dotnet: str, repo: Path, target: str, runs: int,
                     timeout_seconds: float, walls: list[str],
                     partial: list[str]) -> Iterable[tuple[int, str]]:
    """One outcome per attempt for a repository whose test assemblies carry
    Microsoft.Testing.Platform, by executing the built modules rather than by `dotnet test`.

    Built once and run `runs` times, because a rebuild between attempts measures the build and
    this indicator measures the suite. An attempt is clean when every module exits zero, and
    the order within each module is still what its runner chose, which is what the C# wording
    means by scheduler-varied rather than seed-controlled.

    A test module IS the program here: an assembly built against the platform runner starts
    its own host, so `dotnet <module>.dll` runs that project's suite. That is the same
    execution `_traced_modules` performs for L1.19, with the coverlet driver taken out from in
    front of it.

    No module built is one outcome carrying the build's own last words, so the verdict reports
    why nothing ran rather than how many times nothing ran."""
    started = time.monotonic()
    modules, build = _built_modules(dotnet, repo, target, started, timeout_seconds)
    if not modules:
        printed = _printed(build.stdout, build.stderr)
        walls.append(host_wall(dotnet, printed))
        yield build.returncode, printed
        return
    for _ in range(runs):
        spoken, codes, failed, ran = [], [], [], 0
        for module in modules:
            left = timeout_seconds - (time.monotonic() - started)
            if left <= 0:
                codes.append(124)
                break
            run = _run_untrusted([dotnet, str(module)], cwd=repo, env=NO_NODE_REUSE,
                                 timeout_seconds=left)
            printed_one = _printed(run.stdout, run.stderr)
            # A module whose host never started is part of the suite that did not run, not a
            # failure of the part that did. Counting its exit code with the rest made the
            # attempt non-zero while every test that ran had passed, which the shared tally
            # reads as a build that failed and answers with no count at all: App-vNext/Polly
            # at 91.4 per cent, naudio/NAudio at 46.1 and pardeike/Harmony at 49.5 each had a
            # coverage figure proving the suite ran and no determinism reading beside it.
            # Harmony is the clearest case, five .NET Framework targets aborting under Mono
            # beside five .NET ones that pass. So the count is taken over the modules that
            # executed, and `_withheld` strips the band and says over how many of how many.
            if _ran_tests(printed_one):
                ran += 1
                codes.append(run.returncode)
                if run.returncode != 0:
                    failed.append(_framework_of(module))
            spoken.append(f"[{module.stem}] {printed_one}")
        if 0 < ran < len(modules):
            partial.append(_per_module_note(ran, len(modules)))
        # Which hosts exited non-zero, last, so the refusal keeps it. A repository that
        # multi-targets runs one host per framework and a count of 0 says nothing about which:
        # MahApps/MahApps.Metro builds for net9.0-windows, net8.0-windows, net6.0-windows and
        # net462, passes 2,645 tests, and read "0 of 1" with every test that ran passing. One
        # host failing beside three that passed is unreadable without the name of the one.
        printed = "\n".join(spoken + _which_failed(failed, ran or len(modules)))
        if not _ran_tests(printed):
            walls.append(host_wall(dotnet, printed))
        # 124 when the clock ended it, and otherwise the modules that ran. An attempt where no
        # module executed keeps the combined code, so the verdict still refuses rather than
        # counting a run of nothing as clean.
        yield (_combined_code(codes) if codes else build.returncode), printed


def test_determinism(repo: Path, runs: int, timeout_seconds: float, runtime_override: str | None) -> L1Result:
    """L1.20 for C#: `dotnet test` `runs` times, counting the runs where the whole suite passes.
    `dotnet test` has no seed CLI, so the order is scheduler-varied, not seed-controlled. A run
    that does not build or runs no tests is not a determinism result, so return n/a with the
    reason rather than a misleading 0/5."""
    # The same solution this repository's coverage run is handed, for the same reason: without
    # it `dotnet test` reads the working directory, finds no project and reports MSB1003, which
    # L1.20 then recorded as "no test project built or executed" against the repository.
    target = solution(repo)
    if target is None:
        return _na(NO_TARGET)
    platform = testing_platform(repo)
    serving = _serving(repo, timeout_seconds)
    if isinstance(serving, str):
        return _na(serving)
    dotnet, sdk = serving

    # Which runs measured only part of the suite, filled in as the generator below runs. The
    # verdict's band is withheld when this is not empty; see `_withheld`.
    partial: list[str] = []
    # And why a run that built a test project still started none, when the answer is this
    # operating system. Collected here rather than inside `_determinism_verdict`, whose
    # signature is shared with Java's by `test_one_determinism_tally`.
    walls: list[str] = []

    def outcomes() -> Iterable[tuple[int, str]]:
        # Lazy, so the verdict's return on a timed-out or never-run attempt stops the rest.
        #
        # Two ways to run a suite, the same two L1.19 has. A repository whose test assemblies
        # carry Microsoft.Testing.Platform is built once and then its modules are executed, and
        # everything else goes through `dotnet test`.
        #
        # L1.19 had the platform path and this did not, so lepoco/wpfui and
        # BornToBeRoot/NETworkManager each published a coverage figure and no determinism count
        # at all. `_naming` emitted `--project`, which only the platform runner consumes, and
        # `dotnet test` took the VSTest path and forwarded it to MSBuild: "Switch: --project.
        # For switch syntax, type MSBuild -h". Measured on a Windows runner on 2026-11-12, and
        # the same suites run by hand on that host: wpfui's gallery tests reported "Failed: 7,
        # Passed: 1" and its unit-test project exited 0.
        #
        # `_suite` and not a bare `dotnet test` on the other path, so that a solution holding
        # one project that cannot build is run project by project here exactly as it is for
        # L1.19.
        if platform:
            yield from _module_outcomes(dotnet, repo, target, _requested(runs),
                                        timeout_seconds, walls, partial)
            return
        for _ in range(_requested(runs)):
            run, note = _suite(dotnet, repo, target, platform, [], None, timeout_seconds)
            if note:
                partial.append(note)
            printed = _printed(run.stdout, run.stderr)
            if not _ran_tests(printed):
                walls.append(host_wall(dotnet, printed))
            yield run.returncode, printed

    try:
        return _withheld(_determinism_verdict(outcomes(), sdk, timeout_seconds), partial,
                         "".join(dict.fromkeys(filter(None, walls))) + reaping_note(process_table(PROCESS_TABLE)))
    finally:
        # Five runs leave five sets of MSBuild nodes and compiler servers if nothing says
        # otherwise, and the next repository is measured beside them.
        stop_build_servers(dotnet, repo)
