"""Which file to hand `dotnet test`, and which projects that file names.

Everything a .NET repository's own layout says about where its tests are, and nothing about
running them. Each rule here was earned by a repository whose row said its tests did not run:

- `dotnet test` with no argument reads the working directory and nowhere else, so a
  repository keeping its solution one or two folders down failed with MSB1003 while holding
  the solution all along.
- A root holding more than one solution makes `dotnet test` refuse with MSB1011, and the
  platform runner refuses a directory outright, so the file is named every time.
- A solution naming a project the clone does not contain stops the build on MSB3202 before
  anything is compiled.
- A solution naming no test project runs clean with nothing run, which reads on the row
  exactly like a build that failed.
- The runner a repository opts into is not only a root-level setting: a test project that
  carries Microsoft.Testing.Platform makes the SDK refuse the VSTest path outright.
- A repository that pins its package versions centrally and ships that file in another case
  loses every version on a case-sensitive filesystem.

Split out of `csharp_trace` on 2026-11-12, when that file crossed a thousand code lines and
L1.17 named it a god-file. The panel driver states the same ordering rules in its own words,
because it is a separate program; what the two may not do is disagree, since the driver
restores the target it picks and this picks the target the suite is run against.
"""

from __future__ import annotations

import re
from pathlib import Path

from l1_analyzer.boundary import boundary

# How far down the tree a solution is looked for, and which files count. A solution before a
# project, because a solution builds every project it names while a project builds only
# itself; a shallower file before a deeper one. Five levels because QuestPDF keeps its
# solution at `src/dotnet/library/QuestPDF.slnx`, four down, and the three levels this
# searched until 2026-11-11 found nothing there and let `dotnet test` report MSB1003.
TARGET_DEPTHS = ("*", "*/*", "*/*/*", "*/*/*/*", "*/*/*/*/*")
_TARGET_SUFFIXES = (".sln", ".slnx", ".csproj")

# What this says and what it must not say. A bound this harness chose is never a reading about
# the project, so the sentence names what was searched rather than blaming a limit of ours: the
# five-level search runs first and an unbounded search for a test project runs after it, and
# this refusal is reached only when BOTH found nothing. Until 2026-11-12 it read "no .sln,
# .slnx or .csproj lies within five directory levels", which was our depth limit stated as a
# fact about their repository, and dotnet/AspNetCore.Docs carried it while holding 621 project
# files eight levels down.
NO_TARGET = ("the repository holds no .sln, .slnx or .csproj within five directory levels of "
              "its root, and no project file named as a test project at any depth, so `dotnet "
              "test` has nothing to build")

# A project whose name says it holds tests. Capital T, because that is how .NET names these -
# DevToys.UnitTests, MessagePack.Tests, Algo.Testing, Files.InteractionTests - and a
# lower-case match also hits "Latest.csproj".
#
# ONE of the dot-, underscore- or hyphen-separated pieces of the name has to END with Test,
# Tests or Testing. A pattern that accepted Test anywhere in the name read
# louthy/language-ext's WPF sample, Samples/TestBed.WPF.csproj, as a test project, which cost
# an attempt on a project with no tests in it and put an 11 where the denominator was 10.
# Ending rather than equalling, because UnitTests and InteractionTests are pieces of their
# own, and a piece rather than the whole name, because Foo.Tests.Common is a test project.
_TEST_PIECE = re.compile(r"(?:Test|Tests|Testing)$")


def is_test_project(name: str) -> bool:
    """Whether this project file's name says it holds tests. Pure, so it is a value.

    Three callers: the ranking that picks which solution to hand `dotnet test`, the search for
    built test modules the console driver instruments, and the per-project fallback. One rule
    for all three, because a project that is a test project for one of them and not for
    another is how the three disagree about what was measured."""
    stem = name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].removesuffix(".csproj")
    return any(_TEST_PIECE.search(piece)
               for piece in stem.replace("_", ".").replace("-", ".").split("."))

# Every project a solution names, in either spelling: .sln writes the path as the second
# quoted field of a Project line and .slnx as a Path attribute, and both quote it.
_NAMED_PROJECT = re.compile(r"[\"']([^\"'<>\n]+\.csproj)[\"']")


@boundary
def runnable(solution: Path) -> bool:
    """Whether `dotnet test` on this solution could run a test at all.

    A boundary because it reads the file and the project files it names, and `solution`
    below calls it.

    Two things have to hold, and each was a repository that reported no coverage.

    It must name a test project. DevToys keeps four solutions in `src/`, and `Build.sln`, the
    alphabetically first, holds one project: its NUKE build script. A test run over it passes
    with nothing run, which looks the same on the row as a build that failed.

    Every project it names must be on disk. StockSharp keeps three solutions at its root;
    `StockSharp.slnx` names 471 projects and 382 of them live in sibling repositories the
    clone does not contain, so `dotnet test` stopped on "error MSB3202: The project file
    ... was not found" before building anything. `StockSharp_Tests.slnx` names 22 and has
    them all."""
    named = _NAMED_PROJECT.findall(solution.read_text(errors="ignore"))
    if not any(is_test_project(project) for project in named):
        return False
    beside = solution.parent
    return all((beside / project.replace("\\", "/")).is_file() for project in named)


def preferred(found: list[str], runnable: set[str]) -> str:
    """Which of one level's candidates `dotnet test` is handed. No I/O, so it is a value.

    Lifted out of `solution` below on 2026-11-12, because that function carries a boundary
    declaration and a declaration is a claim that the function obtains data and decides
    nothing. This clause is the decision, so it does not belong under the claim.

    One the filesystem says is runnable comes first, and alphabetical order decides the rest.
    When none of them is runnable the alphabet decides alone, so this is never worse than
    naming the first file and is better for the two repositories that taught it: DevToys keeps
    four solutions in `src/` and the alphabetically first holds only its NUKE build script,
    and StockSharp keeps three at its root of which the first names 471 projects that are not
    in the clone.

    `found` is never empty: the caller asks only about a level that holds something."""
    return min(runnable) if runnable else found[0]


@boundary
def solution(repo: Path) -> str | None:
    """The solution or project `dotnet test` must be handed, or None when the tree holds none.

    Declared a boundary, as `_dotnet` above is, because it reads the filesystem and another
    function here calls it. The glob is the whole of what it does.

    `dotnet test` with no argument looks in the working directory and nowhere else, so a
    repository that keeps its solution one or two folders down fails with "MSBUILD : error
    MSB1003: Specify a project or solution file". 68 of the 75 C# repositories in the Paper A
    panel reported no coverage, and the two re-measured on 2026-11-10 both carried that
    MSB1003 line once the refusal started keeping its evidence. Both had installed fine, from
    `Src/Newtonsoft.Json.slnx` and `src/N_m3u8DL-RE.sln`.

    The panel driver already discovers this for `dotnet restore`, and found the same error on
    2026-11-05 on eight repositories. One fact about where a solution lives had two owners and
    only one of them was told, so the install step learned and the coverage step did not. The
    rule is restated rather than shared because the driver is a separate program; what cannot
    differ is the ordering, and that is stated in both places: a solution before a project,
    and a shallower file before a deeper one, because a solution builds every project it names
    while a project builds only itself.

    A file at the root was returned as None until 2026-11-11, on the reading that `dotnet
    test` would find it by itself. It does not, and two repositories said so. StockSharp keeps
    three solutions at its root and `dotnet test` refused with "MSBUILD : error MSB1011:
    Specify which project or solution file to use because this folder contains more than one
    project or solution file". files-community/Files keeps one, `Files.slnx`, and opts into
    Microsoft.Testing.Platform, whose runner refuses a directory outright: "Specifying a
    directory for 'dotnet test' should be via '--project' or '--solution'". So the file is
    named every time, and this returns None only when there is no file to name.

    Among the files at one level the preference is `preferred` below, which is where the one
    decision in this function lives: everything else here is a glob and a read.

    Then, when five levels hold nothing at all, the shallowest test project at ANY depth. The
    depth limit is there to prefer a repository's own solution over one vendored inside it, and
    a repository with no candidate at all is not being protected from anything by it:
    dotnet/AspNetCore.Docs ships 621 project files, ten of them test projects, and the
    shallowest of those sits eight levels down under `aspnetcore/test/integration-tests/`. Its
    row said "no .sln, .slnx or .csproj lies within five directory levels of the repository
    root" about a repository holding 621 of them.
    """
    for depth in TARGET_DEPTHS:
        for suffix in _TARGET_SUFFIXES:
            found = sorted(path.relative_to(repo).as_posix() for path in repo.glob(depth + suffix))
            if found:
                return preferred(found, {name for name in found
                                          if runnable(repo / name)})
    deeper = sorted((len(found.relative_to(repo).parts), found.relative_to(repo).as_posix())
                    for found in repo.rglob("*.csproj") if is_test_project(found.name))
    return deeper[0][1] if deeper else None


# The runner a repository can opt `dotnet test` into, and the two files that opt in.
TESTING_PLATFORM = "Microsoft.Testing.Platform"
_OPT_IN_FILES = ("global.json", "dotnet.config")

# What a test project references when it carries the runner itself. The first is the package
# that refuses the VSTest target under the .NET 10 SDK; the second is xunit v3, which is built
# on the same platform and ships no VSTest adapter of its own.
_PLATFORM_PACKAGES = ("Microsoft.Testing.Platform", "xunit.v3")

@boundary
def testing_platform(repo: Path) -> bool:
    """Whether this repository has opted `dotnet test` into Microsoft.Testing.Platform.

    A boundary for the same reason `solution` is: it reads the filesystem and another
    function here calls it.

    The opt-in changes the command outright. `dotnet test --help` in such a repository says
    "This only supports Microsoft.Testing.Platform and doesn't support VSTest": the positional
    path becomes `--project` or `--solution`, and `--collect` and `--test-adapter-path` stop
    being options at all. files-community/Files opts in through its global.json, and the run
    there died on the collector flags before it built anything.

    The string is looked for rather than the JSON parsed, because both files spell the opt-in
    differently - global.json nests it under "test", dotnet.config under a
    [dotnet.test.runner] table - and both name the runner. A file that merely mentions the
    runner would be read as an opt-in, which costs that repository its coverage number and
    says why; parsing two formats to recover it can wait for a repository that loses one.
    """
    for name in _OPT_IN_FILES:
        opt_in = repo / name
        if opt_in.is_file() and TESTING_PLATFORM in opt_in.read_text(errors="ignore"):
            return True
    # Then the test projects themselves, because the opt-in is not only a repository-wide
    # setting. A test project that references Microsoft.Testing.Platform, or xunit's v3
    # package which is built on it, carries the runner whatever the root files say, and the
    # SDK then refuses the VSTest path outright: BornToBeRoot/NETworkManager failed on
    # 2026-11-12 with "error : Testing with VSTest target is no longer supported by
    # Microsoft.Testing.Platform on .NET 10 SDK and later", which is our choice of driver
    # stated as a build error and nothing a reader of that row could act on.
    for project in repo.rglob("*.csproj"):
        parts = project.relative_to(repo).parts
        if len(parts) > len(TARGET_DEPTHS) or not is_test_project(project.name):
            continue
        text = project.read_text(errors="ignore")
        if any(marker in text for marker in _PLATFORM_PACKAGES):
            return True
    return False



@boundary
def test_modules(repo: Path, target: str) -> list[Path]:
    """Every built test assembly of this target, for the console driver to instrument. Empty
    when nothing was built.

    A boundary because it reads the target file and then the build output beside each project
    it names, and `_platform_run` below calls it.

    The console driver takes directories, not projects: it rewrites the assemblies in a
    directory, runs a command, and reads the hits back. So the question is where `dotnet
    build` put each test project's output. Two layouts answer it, and both are looked for.
    By default the output sits at `<project>/bin/<configuration>/<framework>/`. A repository
    that sets `UseArtifactsOutput` collects it instead at
    `<repo>/artifacts/bin/<project>/<configuration>_<framework>/`, which App-vNext/Polly does,
    or at `<repo>/artifacts/bin/<project>/<configuration>/<framework>/`, which dotnet/efcore
    does: the SDK writes one level or two depending on its version, and looking for only one
    cost efcore its coverage reading while its own build log said
    "ef.Tests -> artifacts/bin/ef.Tests/Debug/net12.0/ef.Tests.dll". Our refusal then read
    "left no built test project for the coverlet console driver to instrument" about a build
    that had just produced one, which is a glob of ours stated as a fact about their build.
    Found on 2026-11-13 by reading that row;
    looking only in the first place would have reported that its build produced no test
    project while the build had just produced eleven. A test project targeting three
    frameworks has three output directories and each holds its own copy of the code under
    test, which is why every one is instrumented rather than the first.

    A target that is itself a .csproj names one project, its own."""
    named = ([target] if target.endswith(".csproj")
             else _NAMED_PROJECT.findall((repo / target).read_text(errors="ignore")))
    beside = (repo / target).parent
    found: list[Path] = []
    for project in named:
        path = beside / project.replace("\\", "/")
        if not is_test_project(path.name):
            continue
        for root, pattern in ((path.parent, f"bin/*/*/{path.stem}.dll"),
                              (repo, f"artifacts/bin/{path.stem}/*/{path.stem}.dll"),
                              (repo, f"artifacts/bin/{path.stem}/*/*/{path.stem}.dll")):
            found.extend(sorted(root.glob(pattern)))
    return found


def named_tests(repo: Path, target: str) -> list[str]:
    """Every test project this target names and the clone holds, as paths from the repository
    root. Empty for a target that is itself a project.

    A boundary because it reads the target file and asks the filesystem for each project it
    names, and `_suite` below calls it.

    The same two spellings `test_modules` reads, and the same capital T: .NET names these
    DevToys.UnitTests, MessagePack.Tests, Prism.Wpf.Modularity.Tests.
    """
    if target.endswith(".csproj"):
        return []
    beside = (repo / target).parent
    named = _NAMED_PROJECT.findall((repo / target).read_text(errors="ignore"))
    found = [beside / project.replace("\\", "/") for project in named
             if is_test_project(project)]
    return [path.relative_to(repo).as_posix() for path in sorted(set(found)) if path.is_file()]


# Central package management, and the one thing that stops NuGet finding it: the case of the
# file name. A repository that pins every version in one file sets
# ManagePackageVersionsCentrally in `Directory.Packages.props`, and NuGet looks for that exact
# name. MaterialDesignInXAML/MaterialDesignInXamlToolkit ships `Directory.packages.props` with
# a lower-case p, which Windows and macOS find and a case-sensitive filesystem does not, so
# every PackageReference in the repository lost its version: "error NU1015: The following
# PackageReference item(s) do not have a version specified: Microsoft.NET.Test.Sdk, Shouldly,
# TUnit". Measured on bigvps on 2026-11-12: with the path given, the same restore finished in
# three seconds.
#
# `DirectoryPackagesPropsPath` is NuGet's own property for saying where that file is. Nothing
# of theirs is renamed or edited; the file this points at is the file they ship, under the
# name they shipped it with. The root only, because that is where the convention puts it and
# where this was found.
CENTRAL_PACKAGES = "Directory.Packages.props"


@boundary
def central_flags(repo: Path) -> list[str]:
    """The flag that tells NuGet where this repository's central package versions are, when
    its file is spelled in a case NuGet will not look for. Empty otherwise.

    A boundary because it lists one directory, and the two run functions below call it.

    The decision comes from the listing and never from asking the filesystem to resolve the
    exact name, because that question is answered by the host rather than by the repository:
    `(repo / "Directory.Packages.props").is_file()` is True on macOS for a file named with a
    lower-case p and False on Linux for the same file, so the harness would behave differently
    on the two machines and a test could only pass on one of them. Reading the entry's real
    name gives one answer everywhere, and pointing at a file NuGet would have found anyway
    costs that repository nothing."""
    exact, cased = None, None
    for found in repo.iterdir():
        if not found.is_file():
            continue
        if found.name == CENTRAL_PACKAGES:
            exact = found
        elif found.name.lower() == CENTRAL_PACKAGES.lower():
            cased = found
    if exact is not None or cased is None:
        return []
    return [f"-p:DirectoryPackagesPropsPath={cased}"]


@boundary
def only_test_projects(repo: Path, target: str) -> bool | None:
    """Whether every project this target names is itself a test project.

    A boundary because it reads the target file and asks `is_test_project` about each name.

    Asked by the coverage refusal, and only so that it stops offering a cause that cannot be
    the cause. "The code under test may be in the test assembly" is a real explanation for a
    report with no branches in it, and it is only possible when the tests have no separate
    project to reference: MahApps/MahApps.Metro passes 2,645 tests, writes reports with no
    branches, and already keeps `src/MahApps.Metro` as a separate project that
    `src/Mahapps.Metro.Tests` references, so a reader who acted on that sentence would change
    nothing and learn nothing. Reported from a Windows runner on 2026-11-12.

    A target that is itself a project names only itself, which is exactly the case the
    sentence is for.

    THREE answers, not two. None is "this target could not be read", which is a different fact
    from "it names more than tests" even though the caller withholds the guess for both: a
    reader of the row would be told the code under test is not in the test assembly, which
    nothing here established. Returning False for an unreadable file said that, and the clause
    check named it on 2026-11-12: an error flattened into an answer."""
    if target.endswith(".csproj"):
        return is_test_project(target)
    try:
        text = (repo / target).read_text(errors="ignore")
    except OSError:
        return None
    named = _NAMED_PROJECT.findall(text)
    return bool(named) and all(is_test_project(project) for project in named)
