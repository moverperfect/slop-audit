"""What every `dotnet` command this harness runs carries, and how a target is named to it.

Four switches and one spelling, each earned by a repository rather than chosen:

- Windows targeting packs are not installed with the SDK on Linux, so one Windows project in a
  solution stops the portable test projects beside it from building.
- NuGet's audit turns an advisory feed fetched at restore time into a build error, so a
  repository that also treats warnings as errors fails on the date rather than on the commit.
- MSBuild keeps its worker nodes alive to be reused, and an orphaned node holds a core: 181
  dotnet processes were alive on bigvps on 2026-11-11, 48 of them orphaned to init, while 11
  builds were in flight, and the load average reached 364.
- `dotnet test` takes a path positionally on VSTest and as `--project` or `--solution` on
  Microsoft.Testing.Platform, and each runner refuses the other's spelling.

Split out of `csharp_trace` on 2026-11-12, when that file crossed a thousand code lines again.
`_NO_NODE_REUSE` had become two copies, one here and one in `dotnet_host`, which is a fact
about this machine stated twice; one owner is the point of the move as much as the lines are.
"""

from __future__ import annotations

# Windows targeting packs are not installed with the SDK on Linux, and a project that asks
# for one fails the whole solution with "error NETSDK1100: To build a project targeting
# Windows on this operating system, set the EnableWindowsTargeting property to true", so one
# Windows project stops the portable test projects beside it from being built. This is the
# documented switch that lets the SDK restore those packs from NuGet; it is a flag on our
# command line rather than an edit to theirs, and the panel driver's install step already
# passes it.
#
# What it bought, measured on 2026-11-11. JamesNK/Newtonsoft.Json read the same 84.2 per cent
# over twice the branches, 22573 of 26804 rather than 11286 of 13402, because a second target
# framework of its test project now builds and runs. So the flag widens what a measured
# repository measures, and that is the whole of what it was shown to do.
#
# What it does not buy, and the harness should not pretend otherwise: a WPF or WinUI test
# project builds with this and still cannot run, because the Microsoft.WindowsDesktop.App
# runtime its test host needs is not published for Linux. lepoco/wpfui,
# babalae/better-genshin-impact and files-community/Files reach that wall instead of the
# build error, which is a truer refusal and not a number. louthy/language-ext gets past
# NETSDK1100 to NU1201: its own WPF sample asks LanguageExt.Core for net8.0-windows7.0 and
# the library ships net10.0 only, so that solution does not restore as the project ships it.
WINDOWS_TARGETING = "-p:EnableWindowsTargeting=true"

# NuGet's audit, off, for the same reason the panel driver turns it off on every restore: it
# compares the restore graph against an advisory feed fetched while restoring, so a repository
# that also sets TreatWarningsAsErrors fails its whole build on the date an advisory is
# published rather than on anything in the commit. kgrzybek/modular-monolith-with-ddd stops on
# "error NU1902: Warning As Error: Package 'IdentityServer4' 4.1.2 has a known moderate
# severity vulnerability". Nothing of theirs is edited and no package moves; what stops is a
# check whose answer depends on the day.
NO_AUDIT = "-p:NuGetAudit=false"

# What the .NET toolchain leaves running after a run, and why this harness says no to it.
# MSBuild keeps its worker nodes alive to be reused by the next invocation, and Roslyn keeps a
# compiler server, VBCSCompiler, alive on purpose. Both outlive the `dotnet test` that started
# them, and an orphaned node holds a core.
#
# Counted on bigvps on 2026-11-11, with four language harnesses sharing 24 cores: 181 dotnet
# processes alive, 48 of them orphaned to init, the oldest 10 hours 15 minutes old, while 11
# builds were actually in flight; two parentless VBCSCompilers were at 149 and 104 per cent of
# a core. Killing the 21 orphans older than 20 minutes took the load average from 364 to 252.
#
# This is a measurement problem and not only a housekeeping one. A suite that runs beside
# dozens of orphans is slow, and a slow suite hits the timeout, and the row then says the
# repository's tests could not be measured in 900 seconds. StockSharp needs about 1200 seconds
# for coverage on an idle machine, so the difference decides whether it is measured at all.
# java_trace says the same thing to Gradle with `--no-daemon`, for the same reason.
#
# Three sentences, because no one of them covers the ground. The environment variable is read
# by every MSBuild the run starts, including the ones a platform-runner `dotnet test` starts
# for itself, where an unknown command-line switch would be refused outright. The switch is
# belt and braces on the commands this harness knows take MSBuild arguments. The shutdown is
# what collects what still got away, and it runs when a repository is finished with.
NO_NODE_REUSE = {"MSBUILDDISABLENODEREUSE": "1"}
NO_NODE_REUSE_FLAG = "-nodeReuse:false"


def naming(target: str, testing_platform: bool) -> list[str]:
    """The arguments that tell `dotnet test` what to build, in the spelling its runner takes,
    and the two switches every run of either runner carries.

    VSTest takes the path as a positional argument. Microsoft.Testing.Platform takes
    `--solution` for a solution and `--project` for a project, and refuses a bare path.

    `-nodeReuse:false` goes only to VSTest. `dotnet test` hands MSBuild arguments through on
    that path, and the platform runner parses its own command line and refuses a switch it
    does not know; it is told not to reuse nodes by the environment instead."""
    if not testing_platform:
        return [target, WINDOWS_TARGETING, NO_AUDIT, NO_NODE_REUSE_FLAG]
    flag = "--project" if target.endswith(".csproj") else "--solution"
    return [flag, target, WINDOWS_TARGETING, NO_AUDIT]
