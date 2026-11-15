"""What this machine can and cannot do for a .NET measurement.

Two questions, and neither is about the repository being measured.

**Does this host have a process table to read.** Linux has /proc and macOS has no such
directory, and the analyzer is meant to run on a developer's machine as well as on the Linux
host the panel runs on. `csharp_trace` iterated /proc unconditionally from inside a `finally`
clause until 2026-11-12, so three real-toolchain fixtures went red on the laptop and passed on
the server. The answer is read once, at the edge, and a row from a machine without one says
that nothing was reaped rather than reading as a machine found clean.

**Does this host carry the shared runtime a test host asked for.** A WPF or WinUI test project
builds on Linux, because its targeting packs come from NuGet, and then cannot start, because
Microsoft publishes no Microsoft.WindowsDesktop.App for Linux. What the runner prints in that
case is a command-line echo, so the reason is assembled here from three facts: the framework
the assembly was built for, the runtimes `dotnet` lists, and the name of this operating
system. The third is on the row because the same nine repositories are about to be measured on
a Windows runner, where a missing runtime means one nobody installed rather than one nobody
publishes, and a sentence naming Linux would be false twice over.

Split out of `csharp_trace` on 2026-11-12, when that file crossed a thousand code lines and
L1.17 named it a god-file. These functions share a subject with each other and not with the
coverage drivers they sat beside.
"""

from __future__ import annotations

import os
import platform
import re
import signal
from pathlib import Path

from l1_analyzer.boundary import boundary
from l1_analyzer.pytest_trace import _run_untrusted

# MSBuild's node reuse, off, on every command this module runs. It is the same flag
# `csharp_trace` sets on its own commands, and it is set here too because a `dotnet
# --list-runtimes` that left a worker node behind would be housekeeping creating the mess it
# exists to clear.
_NO_NODE_REUSE = {"MSBUILDDISABLENODEREUSE": "1"}


# Where this machine keeps its process table, and the fact that not every machine keeps one.
# Linux has /proc; macOS has no such directory at all, and the analyzer is meant to run on a
# developer's machine as well as on our Linux host. Asked as a question at the edge rather
# than guarded inside the reaping, because a try/except around the iteration would make a real
# permissions failure on Linux look exactly like a Mac.
PROCESS_TABLE = Path("/proc")

_NOPROCESS_TABLE = (", and this machine keeps no readable process table, so nothing the "
                     "suite left running behind it was reaped")


@boundary
def process_table(where: Path) -> Path | None:
    """`where` when this machine keeps a process table there, or None when it keeps none.

    A boundary because it asks the filesystem one question, and two functions below ask it.
    The path is handed in rather than read from the module, so a test of the absent case hands
    over a path that does not exist instead of replacing a name inside this module. Read once
    per call and not cached, because a cached host fact is hidden state and this costs one
    stat."""
    return where if where.is_dir() else None


def reaping_note(table: Path | None) -> str:
    """The clause a row carries when stray processes could not be looked for. No I/O, so it is
    a value.

    Empty on a machine with a process table. A reader of a row from a machine without one has
    to be told that nobody looked, because "no strays" and "no way to look" are the same
    silence otherwise."""
    return "" if table is not None else _NOPROCESS_TABLE


@boundary
def strays(table: Path, repo: Path) -> list[int]:
    """Every process still alive that this repository's suite started and did not stop.

    A boundary because it reads the process table, and `_stop_build_servers` below calls it.

    `table` is passed rather than looked up, so the question "does this machine have a process
    table" is answered once by `process_table` above and not again here. Without that split
    this raised FileNotFoundError on macOS, where there is no /proc, and it raised it from a
    `finally` clause, so three real-toolchain fixtures went red on the laptop and passed on the
    Linux host.

    Two conditions together, and neither alone would do. The process must have been reparented
    to init, which is what happens to a child whose parent exited without waiting for it, so a
    process this harness is still using is never named. And its working directory or its
    program must lie inside this measurement's own checkout, which is a path under the work
    volume that belongs to one repository and to nothing else on the machine.

    Why by path and never by name. Radarr/Radarr's suite starts Selenium and leaves
    chromedriver running: five of them were found alive on bigvps on 2026-11-12, the oldest
    eight hours old, all from one Radarr checkout, holding memory and ports through every
    measurement taken after it. A suite that strands a driver does it on each of the five
    determinism runs. `pkill -f chromedriver` would also kill the chromedriver of every other
    project on this box, which is why the rule here is the path and the PID.
    """
    found: list[int] = []
    root = str(repo.resolve())
    for entry in table.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if entry.joinpath("stat").read_text().rsplit(") ", 1)[1].split()[1] != "1":
                continue
            where = [str(entry.joinpath(link).resolve()) for link in ("cwd", "exe")]
        except (OSError, IndexError, ValueError):
            continue
        if any(place == root or place.startswith(root + "/") for place in where):
            found.append(int(entry.name))
    return found



# The target framework a built test assembly was compiled for, as its own output path spells
# it, and the platform that framework names. `bin/Debug/net10.0-windows/Wpf.Ui.UnitTests.dll`
# carries both.
_BUILT_FRAMEWORK = re.compile(r"[/\\]bin[/\\][^/\\]+[/\\](net\d+\.\d+)-([A-Za-z]+)[A-Za-z0-9.]*[/\\]")

# Which shared runtime a platform-specific framework's test host needs. Microsoft publishes
# none of these for Linux, which is a fact about the operating system rather than about any
# repository, and `dotnet --list-runtimes` on this machine prints only Microsoft.NETCore.App
# and Microsoft.AspNetCore.App from all three SDK roots.
_PLATFORM_RUNTIME = {"windows": "Microsoft.WindowsDesktop.App"}

# The shared framework the .NET host itself names when it cannot find one, read out of the
# download link it prints. This is the reliable signal and the output path above is not:
# STranslate/STranslate's run echoed no build directory at all, so there was nothing for the
# path to match, while the host printed
# "aka.ms/dotnet-core-applaunch?framework=Microsoft.WindowsDesktop.App&framework_version=10.0.0
# &arch=x64&rid=linux-x64&os=linux". The toolchain naming the framework, and naming Linux as
# the operating system it cannot have it on, is better evidence than anything this harness
# infers.
_MISSING_FRAMEWORK = re.compile(r"applaunch\?framework=([A-Za-z][A-Za-z0-9.]*)&")


@boundary
def runtimes(dotnet: str) -> set[str]:
    """Which shared runtimes this dotnet root carries, by name.

    A boundary because it runs `dotnet --list-runtimes` and reads what it printed, and
    `platform_wall` below calls it. Sixty seconds, because it is a question about the machine
    and not a build."""
    listed = _run_untrusted([dotnet, "--list-runtimes"], cwd=Path.cwd(), env=_NO_NODE_REUSE,
                            timeout_seconds=60)
    return {line.split()[0] for line in listed.stdout.splitlines() if line.split()}


def missing_runtime(printed: str) -> tuple[str, str] | None:
    """Which shared runtime a run that started no test was asking for, and how to say what
    asked for it. None when the output names none. No I/O, so it is a value.

    Two readings, because one is reliable and the other is not. The .NET host prints a
    download link naming the framework it could not find, which is the better evidence and the
    one that is always there. The build output path names the framework the assembly was
    compiled for, which is there only when the runner echoed it: STranslate/STranslate's run
    echoed no build directory at all, so the path alone would have said nothing about a
    repository whose test host had just refused by name."""
    built = _BUILT_FRAMEWORK.search(printed)
    if built is not None:
        framework, platform = built.group(1), built.group(2).lower()
        needed = _PLATFORM_RUNTIME.get(platform)
        if needed is not None:
            return (f"the test project built for {framework}-{platform}, whose test host "
                    f"needs"), needed
    named = _MISSING_FRAMEWORK.search(printed)
    if named is not None:
        return "the test host asked for", named.group(1)
    return None


@boundary
def operating_system() -> str:
    """What this machine calls its operating system: Linux, Darwin, Windows.

    A boundary because it asks the host one question, and `host_wall` below asks it. Named on
    the row rather than assumed, because the row used to assert "Microsoft publishes no
    Microsoft.WindowsDesktop.App for Linux" wherever a runtime was missing, and a Windows
    runner is being stood up for the repositories that produced those rows. On that machine
    the sentence would have been false in two ways at once: the operating system is not Linux,
    and a runtime missing there is a runtime not installed rather than one not published."""
    return platform.system() or "an unnamed operating system"


def platform_wall(asked: tuple[str, str], carried: set[str], where: str) -> str:
    """The sentence for a run that asked for a shared runtime this root does not carry. No
    I/O, so it is a value: both the asking and what the root carries are handed in.

    `dotnet test` on a WPF or WinUI test project builds it on Linux, because the targeting
    packs come from NuGet, and then cannot start it, because the runtime its host needs is
    published for Windows only. What the runner printed in that case, on lepoco/wpfui on
    2026-11-12, ended with "error run failed: === COMMAND LINE ===", so the refusal kept a
    command-line echo where the reason should have been. The reason is in two facts the
    harness already holds: the framework the assembly was built for, which its own output path
    spells, and the runtimes this root carries, which `dotnet` lists.

    This names a wall and not a verdict. The repository is owed a measurement on a host that
    carries the runtime; what it is not owed is a row implying its tests do not run."""
    for_what, needed = asked
    if needed in carried:
        return ""
    return (f"; {for_what} the {needed} shared runtime, and this dotnet root on {where} "
            f"carries only {', '.join(sorted(carried))}. No test host for it can start here, "
            f"so this is a host this repository cannot be measured on rather than a reading "
            f"about it")


def host_wall(dotnet: str, printed: str) -> str:
    """The clause for a run that started no test because of this operating system, or empty.

    Three lines and no decision of its own: `missing_runtime` reads the output,
    `runtimes` asks the root, `platform_wall` writes the sentence. The root is asked only
    when the output implies a runtime, so an ordinary failure costs no probe."""
    asked = missing_runtime(printed)
    if asked is None:
        return ""
    return platform_wall(asked, runtimes(dotnet), operating_system())


def stop_build_servers(dotnet: str, repo: Path) -> None:
    """Stop what this repository's runs left behind: the build servers, then anything else.

    Both indicators call it when they are done with a repository. `dotnet build-server
    shutdown` is the toolchain's own way to stop the Roslyn compiler server and the MSBuild
    nodes, and it goes first because it is the toolchain asking politely for its own
    processes.

    Then whatever the suite itself stranded; see `_strays`. A signal rather than a request,
    because these are processes whose parent is already gone and no tool owns them any more.
    On a machine with no process table to read there is nothing to signal, and the row says so
    through `_reaping_note` rather than reading as a machine that was found clean.

    It reports nothing and nothing waits on it, which is deliberate: a shutdown that fails
    changes no measurement that has already been taken, and the next repository's run would
    only inherit the processes it was meant to collect. Thirty seconds, because this is
    housekeeping and must not become the thing that times out.

    On a Windows runner the command does not return at all and the bound fires every time, so
    a clean row from that machine does not mean the build servers were stopped: it means the
    harness asked and waited thirty seconds. Reported from a `windows-latest` image on
    2026-11-12. Nothing worse has come of it because MSBUILDDISABLENODEREUSE is 1 wherever
    this harness runs, so there are few nodes to stop, and the stray reaper that would have
    caught the rest asks the host whether it has a process table before it looks.
    """
    _run_untrusted([dotnet, "build-server", "shutdown"], cwd=repo, env=_NO_NODE_REUSE,
                   timeout_seconds=30)
    table = process_table(PROCESS_TABLE)
    if table is None:
        return
    for pid in strays(table, repo):
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            # It exited between the listing and the signal, which is the outcome this asked
            # for. Nothing to report: the process is gone either way.
            continue
        except PermissionError:
            # A process inside this measurement's own checkout that belongs to another user.
            # One account runs the panel, so this cannot happen here, and if it did the
            # process would not be ours to stop. Named rather than suppressed, because
            # "already gone" and "not mine" are different facts and a bare `except OSError`
            # would have hidden the second behind the first.
            continue
