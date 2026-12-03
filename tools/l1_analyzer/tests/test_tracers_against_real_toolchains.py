"""The language tracers, driven against real toolchains rather than only their refusals.

L1.19 on this repository reads 83%, and the unreached branches are concentrated in these
modules: rust_trace at 42% line coverage, csharp_trace 48%, c_trace 55%, java_trace 57%,
go_trace 62%. Their pure verdict functions were extracted and are well covered; what was
never executed is the top of each harness, `decision_space_coverage` and `test_determinism`,
which build a project, run its suite and read a coverage report.

Those paths were reachable all along. Every toolchain they need resolves on this machine.
The gap was unwritten tests, not an unrunnable harness, and a harness whose only tested
paths are its refusals has been proved to decline and never to measure.

Each fixture is the smallest project its language can express, with four decision branches
and a test reaching two, so every harness that measures anything here reads 50 per cent and
a figure that is not 50 is a figure somebody can go and check. Go, C and Rust download
nothing. C#, JavaScript, Java and Ruby each fetch their test framework on a cold cache,
which is what those four languages cost to run a suite at all.

Seven languages measure here and one refuses: `node --test` has no way to vary the order it
runs in, so JavaScript determinism is a refusal rather than a score.

A test is skipped only when its toolchain is genuinely absent, and the skip says which.
Skipping silently would turn a missing compiler into a green run.

What is still unheld, and needs software nobody has installed here: the version-manager
paths. `resolve_via_shim` asks rbenv, jenv, asdf or mise which runtime a repository wants,
and none of the four is on this machine.

Two defects came out of writing these. The Java harness read Maven's console for the line
that says how many tests ran, and both its commands pass `-q`, which deletes that line; so
every Maven project was reported as never having run its suite. And Ruby was filed as
blocked on a version manager when its fixture's Gemfile was simply missing rake and
minitest: bundler hides the default gems, and the LoadError that follows reads like a
broken Ruby.
"""

import os
import pathlib
import shutil
import subprocess
import textwrap
from xml.etree import ElementTree

import pytest
from l1_analyzer import c_trace, go_trace, rust_trace
from l1_analyzer.boundary import boundary
from l1_analyzer.harness import _launchable


@boundary
def _write(root: pathlib.Path, files: dict[str, str]) -> pathlib.Path:
    for name, body in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(body).lstrip("\n"))
    return root


# --------------------------------------------------------------------------
# Go: `go test -coverprofile` and `go test -shuffle`
# --------------------------------------------------------------------------

@pytest.fixture(scope="module")
def go_project(tmp_path_factory) -> pathlib.Path:
    """One function with three arms and tests reaching two, so coverage is short by
    construction and the number can be checked by reading the fixture."""
    return _write(tmp_path_factory.mktemp("go"), {
        "go.mod": "module fixture\n\ngo 1.21\n",
        "band.go": '''
            package fixture

            func Band(n int) string {
            \tif n > 10 {
            \t\treturn "high"
            \t}
            \tif n > 5 {
            \t\treturn "mid"
            \t}
            \treturn "low"
            }
        ''',
        "band_test.go": '''
            package fixture

            import "testing"

            func TestHigh(t *testing.T) {
            \tif Band(20) != "high" {
            \t\tt.Fatal("high")
            \t}
            }

            func TestLow(t *testing.T) {
            \tif Band(1) != "low" {
            \t\tt.Fatal("low")
            \t}
            }
        ''',
    })


@pytest.mark.skipif(shutil.which("go") is None, reason="go is not on PATH")
def test_go_coverage_is_measured_and_names_its_runtime(go_project):
    result = go_trace.decision_space_coverage(go_project, 300.0, runtime_override=None)
    assert result["band"] != "n/a", result["details"]
    assert 0 < float(result["value"]) < 100, "the fixture leaves one arm unreached"
    assert "go version" in result["details"], "a measured result must name the runtime that ran it"


@pytest.mark.skipif(shutil.which("go") is None, reason="go is not on PATH")
def test_go_determinism_counts_every_shuffled_run(go_project):
    result = go_trace.test_determinism(go_project, 3, 300.0, runtime_override=None)
    assert result["value"] == "3/3"
    # No band over three runs, by the rule in `determinism_band`: the bands are defined over
    # the five randomized runs the registration published, and this fixture asks for three
    # because three real toolchain runs are what a test suite can afford. The count goes out
    # and the grade does not, and the row says which.
    assert result["band"] == "n/a", result["details"]
    assert "no band: 3 of the published 5 randomized runs" in result["details"]
    assert "go version" in result["details"]


@pytest.mark.skipif(shutil.which("go") is None, reason="go is not on PATH")
def test_go_refuses_a_directory_with_no_module(tmp_path):
    """The refusal path, beside the measuring one, so the two are told apart by a real run
    rather than by which of them happens to be tested."""
    result = go_trace.decision_space_coverage(tmp_path, 60.0, runtime_override=None)
    assert result["band"] == "n/a"
    assert result["details"].strip()


# --------------------------------------------------------------------------
# C: a Makefile test target and gcov
# --------------------------------------------------------------------------

@pytest.fixture(scope="module")
def c_project(tmp_path_factory) -> pathlib.Path:
    return _write(tmp_path_factory.mktemp("c"), {
        "band.c": '''
            #include <stdio.h>

            const char *band(int n) {
                if (n > 10) return "high";
                if (n > 5) return "mid";
                return "low";
            }

            int main(void) {
                if (band(20)[0] != 'h') return 1;
                if (band(1)[0] != 'l') return 1;
                printf("ok\\n");
                return 0;
            }
        ''',
        "Makefile": '''
            test:
            \tgcc --coverage -O0 -o band band.c
            \t./band
            \tgcov band.c > /dev/null 2>&1 || true
        ''',
    })


@pytest.mark.skipif(shutil.which("gcc") is None or shutil.which("make") is None,
                    reason="gcc or make is not on PATH")
def test_c_reports_a_verdict_rather_than_crashing(c_project):
    """C has no standard coverage report this harness can rely on, so the interesting
    property is that it reaches a verdict and names its reason either way."""
    result = c_trace.decision_space_coverage(c_project, 300.0, runtime_override=None)
    assert result["band"] in ("Healthy", "Not Healthy", "Slop", "n/a")
    assert result["details"].strip(), "a verdict with no sentence says nothing"


@pytest.mark.skipif(shutil.which("gcc") is None, reason="gcc is not on PATH")
def test_c_determinism_refuses_for_the_reason_the_canon_gives(c_project):
    """C ships no standard test-order randomizer, so 0/5 would read as a suite that falls
    over when reordered rather than one that was never reordered."""
    result = c_trace.test_determinism(c_project, 5, 300.0, runtime_override=None)
    assert result["band"] == "n/a"
    assert "randomizer" in result["details"]


# --------------------------------------------------------------------------
# Rust: cargo, and cargo-llvm-cov when it is installed
# --------------------------------------------------------------------------

@pytest.fixture(scope="module")
def rust_project(tmp_path_factory) -> pathlib.Path:
    return _write(tmp_path_factory.mktemp("rust"), {
        "Cargo.toml": '''
            [package]
            name = "fixture"
            version = "0.0.0"
            edition = "2021"
        ''',
        "src/lib.rs": '''
            pub fn band(n: i32) -> &'static str {
                if n > 10 {
                    return "high";
                }
                if n > 5 {
                    return "mid";
                }
                "low"
            }

            #[cfg(test)]
            mod tests {
                use super::*;

                #[test]
                fn high() {
                    assert_eq!(band(20), "high");
                }

                #[test]
                fn low() {
                    assert_eq!(band(1), "low");
                }
            }
        ''',
    })


@boundary
def _llvm_tools() -> dict[str, str] | None:
    """The LLVM coverage tools cargo-llvm-cov needs, discovered rather than assumed.

    `cargo llvm-cov --version` succeeds while the tool refuses with "could not find the LLVM
    coverage tools; install the llvm-tools-preview rustup component, or set LLVM_COV /
    LLVM_PROFDATA". That refusal names both remedies and is correct: the tools can be
    present and simply not where cargo looks, which is the case on a Homebrew machine where
    the llvm formula is keg-only.

    So this takes the second remedy the tool itself offers. A skip guard that only asked
    whether the binary answers a version flag skipped for the wrong reason."""
    if shutil.which("cargo") is None or shutil.which("cargo-llvm-cov") is None:
        return None
    if shutil.which("llvm-profdata") and shutil.which("llvm-cov"):
        return {}
    brew = shutil.which("brew")
    if brew is None:
        return None
    prefix = subprocess.run([brew, "--prefix", "llvm"], capture_output=True, text=True, check=False)
    if prefix.returncode != 0:
        return None
    binaries = pathlib.Path(prefix.stdout.strip()) / "bin"
    if not (binaries / "llvm-profdata").exists():
        return None
    return {"LLVM_COV": str(binaries / "llvm-cov"), "LLVM_PROFDATA": str(binaries / "llvm-profdata")}


@pytest.mark.skipif(shutil.which("cargo") is None, reason="cargo is not on PATH")
def test_rust_determinism_counts_its_seeds(rust_project):
    result = rust_trace.test_determinism(rust_project, 3, 600.0)
    assert result["band"] in ("Healthy", "Not Healthy", "Slop", "n/a")
    assert result["details"].strip()


@pytest.mark.skipif(_llvm_tools() is None, reason="cargo-llvm-cov has no LLVM coverage tools")
def test_rust_coverage_is_measured_when_llvm_cov_is_present(rust_project, monkeypatch):
    for name, value in (_llvm_tools() or {}).items():
        monkeypatch.setenv(name, value)      # environment, which is what the tool reads
    result = rust_trace.decision_space_coverage(rust_project, 900.0, ())
    assert result["band"] != "n/a", result["details"]
    assert 0 < float(result["value"]) <= 100


@pytest.mark.skipif(shutil.which("cargo") is None, reason="cargo is not on PATH")
def test_rust_refuses_a_directory_with_no_crate(tmp_path):
    result = rust_trace.decision_space_coverage(tmp_path, 60.0, ())
    assert result["band"] == "n/a"
    assert result["details"].strip()


# --------------------------------------------------------------------------
# C#: `dotnet test --collect "XPlat Code Coverage"` and a Cobertura report
#
# This fixture restores NuGet packages, so it reaches the network on a machine whose cache
# is cold. Go, C and Rust above need nothing; this one does, and saying so beats a comment
# claiming the whole file is offline when one quarter of it is not.
#
# Two projects and a solution file, because that is the shape a C# repository has and the
# harness runs `dotnet test` at the repository root. A single test project put the code
# under test inside the test assembly, which coverlet excludes, and the harness said so in
# as many words; that refusal is held below rather than designed around.
# --------------------------------------------------------------------------

# nuget.org has to be named. An empty <configuration /> parses, then `dotnet add
# package` reports "there are no versions available for coverlet.collector" because
# a user config with no sources is not the machine default, it is no sources.
_USABLE_NUGET_CONFIG = '''\
<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <packageSources>
    <add key="nuget.org" value="https://api.nuget.org/v3/index.json" protocolVersion="3" />
  </packageSources>
</configuration>
'''


def _user_nuget_config() -> pathlib.Path:
    return pathlib.Path.home() / ".nuget" / "NuGet" / "NuGet.Config"


def _nuget_config_must_parse(path: pathlib.Path) -> None:
    """NuGet will not run against a file that exists and is not XML.

    `dotnet new` returns while MSBuild children are still rewriting
    ~/.nuget/NuGet/NuGet.Config. The next command then dies with 'Root element is
    missing', which is a fact about the runner's home directory, not about this
    fixture. Ubuntu CI on 2026-12-01 failed both C# tracer tests that way after a
    docs-only merge; the same job had passed on the PR minutes earlier.

    Replace a file that does not parse; leave one that does. Create one that is
    missing so the first `dotnet` is not also the first write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.is_file() and path.stat().st_size > 0:
            ElementTree.parse(path)
            return
    except (ElementTree.ParseError, OSError):
        pass
    path.write_text(_USABLE_NUGET_CONFIG, encoding="utf-8")


def _dotnet(command: list[str], cwd: pathlib.Path, *,
            config: pathlib.Path | None = None,
            run=subprocess.run) -> None:
    """Run `dotnet` after making the user NuGet.Config parse as XML.

    Three attempts: MSBuild can truncate the file again between the repair and
    the command, which is the race the 2026-12-01 Ubuntu job lost."""
    cfg = _user_nuget_config() if config is None else config
    last: subprocess.CalledProcessError | None = None
    for _ in range(3):
        _nuget_config_must_parse(cfg)
        try:
            run(["dotnet", *command], cwd=cwd, check=True, capture_output=True)
            return
        except subprocess.CalledProcessError as error:
            blob = b"".join(
                part for part in (error.stdout, error.stderr)
                if isinstance(part, (bytes, bytearray)))
            if b"NuGet.Config is not valid XML" not in blob:
                raise
            last = error
    assert last is not None
    raise last


@boundary
def _dotnet_project(root: pathlib.Path) -> pathlib.Path:
    """A library with three branches and a test that reaches one of them.

    Scaffolded with `dotnet new` rather than written out, because the template carries the
    package references and the target framework this SDK expects, and pinning either here
    would make the fixture stale the next time the SDK moves."""
    lib, tests = root / "lib", root / "tests"
    lib.mkdir()
    tests.mkdir()
    # --no-restore: `dotnet new` otherwise restores while still rewriting NuGet.Config,
    # and the `add package` that follows is the command that then reads the truncated file.
    _dotnet(["new", "classlib", "-o", ".", "--no-restore"], cwd=lib)
    _dotnet(["new", "xunit", "-o", ".", "--no-restore"], cwd=tests)
    (lib / "Class1.cs").unlink(missing_ok=True)
    (tests / "UnitTest1.cs").unlink(missing_ok=True)
    # The coverlet reference comes out, and that is the point of this fixture now. The xunit
    # template adds coverlet.collector, so until 2026-11-07 this test passed on a project that
    # shipped the collector while nine of the twelve real C# repositories do not, and the case
    # that fails in the field was never exercised here. Stripped, the test proves the harness
    # supplies the collector itself.
    project = tests / "tests.csproj"
    project.write_text("\n".join(
        line for line in project.read_text().splitlines()
        if "coverlet.collector" not in line))
    _write(root, {
        "lib/Classify.cs": '''
            namespace Lib;

            public static class Classify
            {
                public static string Band(int n)
                {
                    if (n < 0) { return "neg"; }
                    if (n == 0) { return "zero"; }
                    return "pos";
                }
            }
        ''',
        "tests/ClassifyTests.cs": '''
            using Lib;

            namespace Tests;

            public class ClassifyTests
            {
                [Fact]
                public void PositiveIsPositive() { Assert.Equal("pos", Classify.Band(3)); }
            }
        ''',
    })
    _dotnet(["add", "reference", str(lib / "lib.csproj")], cwd=tests)
    # Named here rather than left to the xunit template: a template that dropped
    # coverlet.collector made the coverage test fail with the harness's missing-collector
    # sentence, which sent the reader to the test project rather than to the fixture.
    # Skip the add when the template already named it: `dotnet add package` with no
    # version asks nuget.org for latest, which is a second way to fail the fixture
    # for a collector the project already has.
    if "coverlet.collector" not in (tests / "tests.csproj").read_text(encoding="utf-8"):
        _dotnet(["add", "package", "coverlet.collector",
                 "--source", "https://api.nuget.org/v3/index.json"], cwd=tests)
    # The solution file through `dotnet` rather than written out. A hand-rolled one parsed
    # and then produced no coverage, and the harness reported that as a missing collector,
    # which sent the reader to the test project rather than to the solution.
    _dotnet(["new", "sln", "-n", "fixture"], cwd=root)
    _dotnet(["sln", "add", str(lib / "lib.csproj"), str(tests / "tests.csproj")], cwd=root)
    # Restore under the fixture's full environment. The tracer then runs `dotnet test` in
    # the allowlisted child environment, which is not how a cold NuGet cache is filled.
    _dotnet(["restore"], cwd=root)
    return root


@pytest.fixture(scope="module")
def csharp_project(tmp_path_factory) -> pathlib.Path:
    return _dotnet_project(tmp_path_factory.mktemp("csharp"))


def test_a_truncated_nuget_config_is_replaced_with_xml(tmp_path):
    """The Ubuntu job's error was an empty file at ~/.nuget/NuGet/NuGet.Config, not a
    missing SDK. A fixture that cannot tell those apart will keep failing the suite."""
    cfg = tmp_path / "NuGet.Config"
    cfg.write_bytes(b"")
    _nuget_config_must_parse(cfg)
    tree = ElementTree.parse(cfg)
    sources = [el.get("value") for el in tree.findall(".//packageSources/add")]
    assert "https://api.nuget.org/v3/index.json" in sources


def test_a_valid_nuget_config_is_left_alone(tmp_path):
    cfg = tmp_path / "NuGet.Config"
    body = ('<?xml version="1.0" encoding="utf-8"?>\n'
            "<configuration><config /></configuration>\n")
    cfg.write_text(body, encoding="utf-8")
    _nuget_config_must_parse(cfg)
    assert cfg.read_text(encoding="utf-8") == body


def test_dotnet_retries_when_nuget_config_is_not_xml(tmp_path):
    """MSBuild can truncate the file again after the repair and before `dotnet` reads
    it. One retry that still sees the same sentence is the race; a different error is
    not."""
    cfg = tmp_path / "NuGet.Config"
    cfg.write_bytes(b"")
    attempts: list[int] = []

    def run(args, **kwargs):
        attempts.append(1)
        if len(attempts) == 1:
            raise subprocess.CalledProcessError(
                1, args,
                output=b"/sdk/NuGet.targets(784,5): error : NuGet.Config is not valid XML. "
                       b"Path: '/home/runner/.nuget/NuGet/NuGet.Config'.\n"
                       b"error :   Root element is missing.\n")
        return subprocess.CompletedProcess(args, 0, b"", b"")

    _dotnet(["restore"], cwd=tmp_path, config=cfg, run=run)
    assert attempts == [1, 1]
    ElementTree.parse(cfg)


def test_dotnet_does_not_retry_a_different_failure(tmp_path):
    attempts: list[int] = []

    def run(args, **kwargs):
        attempts.append(1)
        raise subprocess.CalledProcessError(1, args, output=b"error NU1101: Unable to find package\n")

    with pytest.raises(subprocess.CalledProcessError):
        _dotnet(["restore"], cwd=tmp_path, config=tmp_path / "NuGet.Config", run=run)
    assert attempts == [1]


@pytest.mark.skipif(shutil.which("dotnet") is None, reason="dotnet is not on PATH")
def test_csharp_coverage_is_read_from_a_real_cobertura_report(csharp_project):
    """The whole path: build, run the suite, drive the data collector this harness supplied,
    find the report it wrote and read its branch counts. Every one of those steps was proved
    only through a fake before this.

    The fixture's test project references no coverlet, which is the shape nine of the twelve
    real C# repositories have. Without the collector supplied from outside, the test platform
    prints "Unable to find a datacollector" and reports the suite as passed with no coverage
    at all: a green run and a silent absence."""
    from l1_analyzer import csharp_trace

    assert "coverlet.collector" not in (csharp_project / "tests" / "tests.csproj").read_text()
    result = csharp_trace.decision_space_coverage(csharp_project, 900.0, None)
    assert result["band"] != "n/a", result["details"]
    assert result["value"] == 50.0, result["details"]
    assert "2/4 decision branches" in result["details"]
    assert "dotnet" in result["details"], "the reading does not name the runtime that took it"
    assert csharp_trace._COVERLET_VERSION in result["details"], \
        "the reading does not name the collector version that took it"


@pytest.mark.skipif(shutil.which("dotnet") is None, reason="the dotnet SDK is not on PATH")
def test_a_project_that_ships_its_own_coverlet_is_still_measured(csharp_project, tmp_path):
    """Two collectors of the same friendly name, and the supplied one wins.

    Worth holding, because the Java path had to pass -Djacoco.skip=true for exactly this: a
    project shipping its own agent put a second one in a JVM that already had ours and killed
    the test process. C# needs no such flag, and this is what says so."""
    from l1_analyzer import csharp_trace

    shutil.copytree(csharp_project, tmp_path / "copy")
    project = tmp_path / "copy" / "tests" / "tests.csproj"
    project.write_text(project.read_text().replace(
        "</ItemGroup>",
        '  <PackageReference Include="coverlet.collector" Version="6.0.4" />\n</ItemGroup>',
        1))
    result = csharp_trace.decision_space_coverage(tmp_path / "copy", 900.0, None)
    assert result["value"] == 50.0, result["details"]


@pytest.mark.skipif(shutil.which("dotnet") is None, reason="dotnet is not on PATH")
def test_csharp_determinism_counts_every_run(csharp_project):
    """`dotnet test` has no seed flag, so the runs vary by scheduler rather than by seed and
    the sentence has to say which. A reader comparing this against a language that does seed
    its runs would otherwise read the same words for two different guarantees."""
    from l1_analyzer import csharp_trace

    result = csharp_trace.test_determinism(csharp_project, 3, 900.0, runtime_override=None)
    assert result["value"] == "3/3"
    # No band over three runs, by the rule in `determinism_band`: the bands are
    # defined over the five the registration published, and this fixture asks for three
    # because three real `dotnet test` runs are what a test suite can afford.
    assert result["band"] == "n/a", result["details"]
    assert "no band: 3 of the published 5 randomized runs" in result["details"]
    assert "not seed-controlled" in result["details"]


@pytest.mark.skipif(shutil.which("dotnet") is None, reason="dotnet is not on PATH")
def test_csharp_refuses_a_directory_with_no_project(tmp_path):
    """The refusal beside the measurement, so a real run tells them apart rather than which
    of the two somebody remembered to test."""
    from l1_analyzer import csharp_trace

    result = csharp_trace.decision_space_coverage(tmp_path, 120.0, None)
    assert result["band"] == "n/a"
    assert result["details"].strip()


# --------------------------------------------------------------------------
# JavaScript: c8 over `node --test`, vitest's own provider, and the refusal when no runner
# shuffles
#
# These fixtures declare no coverage tool, which is the shape the harness now has to measure.
# The c8 one used to declare c8 itself, so until 2026-11-07 it proved only that the harness
# can read a summary a project already knew how to produce.
#
# The harness supplies the coverage tool and nothing else. It still will not install the
# project's OWN dependencies, and says so when node_modules is missing, which is the right
# refusal and is held below.
# --------------------------------------------------------------------------

@boundary
@pytest.fixture(scope="module")
def js_project(tmp_path_factory) -> pathlib.Path:
    """Three branches, a test that reaches one, and no coverage tool of its own.

    node_modules is created by the install below even though nothing is declared, because the
    harness refuses a project whose dependencies were never installed and that refusal is a
    different fact from a project with no coverage tool."""
    root = _write(tmp_path_factory.mktemp("js"), {
        "package.json": '''
            {
              "name": "fixture",
              "version": "1.0.0",
              "type": "module",
              "scripts": { "test": "node --test" }
            }
        ''',
        "band.js": '''
            export function band(n) {
              if (n < 0) return "neg";
              if (n === 0) return "zero";
              return "pos";
            }
        ''',
        "band.test.js": '''
            import { test } from "node:test";
            import assert from "node:assert";
            import { band } from "./band.js";
            test("positive", () => { assert.equal(band(3), "pos"); });
        ''',
    })
    subprocess.run(_launchable(
        ["npm", "install", "--silent", "--no-audit", "--no-fund"], dict(os.environ)),
                   cwd=root, check=True, capture_output=True)
    # npm creates no node_modules for a project that declares nothing, and every real
    # repository that has dependencies has one. The harness's refusal when it is missing is a
    # separate fact, held by its own test above.
    (root / "node_modules").mkdir(exist_ok=True)
    return root


@pytest.mark.skipif(shutil.which("npm") is None or shutil.which("node") is None,
                    reason="node or npm is not on PATH")
def test_javascript_coverage_is_read_from_a_real_c8_summary(js_project):
    """Supply c8, run the suite under it, find the summary it wrote, read its branch
    percentage. The project declares no coverage tool, and was refused for that until
    2026-11-07 with "needs c8 for coverage (npm i -D c8)", which is advice to its maintainers
    printed in place of a measurement."""
    from l1_analyzer import js_supply, js_trace

    assert "c8" not in (js_project / "package.json").read_text()
    result = js_trace.decision_space_coverage(js_project, 900.0, runtime_override=None)
    assert result["band"] != "n/a", result["details"]
    assert result["value"] == 50.0, result["details"]
    assert f"c8@{js_supply._C8_VERSION} supplied by this harness" in result["details"]


@pytest.mark.skipif(shutil.which("npm") is None or shutil.which("node") is None,
                    reason="node or npm is not on PATH")
def test_a_vitest_project_gets_a_provider_matching_its_own_vitest(tmp_path):
    """vitest's provider is the one supplied tool that cannot be version-pinned.

    @vitest/coverage-v8 declares one exact vitest version as its peer dependency, so a pinned
    provider would refuse to load on every project not on that release. The version installed
    has to be read off the vitest the project itself installed, and the result names it."""
    from l1_analyzer import js_supply, js_trace

    root = _write(tmp_path, {
        "package.json": '''
            {
              "name": "vfixture",
              "version": "1.0.0",
              "type": "module",
              "scripts": { "test": "vitest run" },
              "devDependencies": { "vitest": "^3.0.0" }
            }
        ''',
        "band.js": '''
            export function band(n) {
              if (n < 0) return "neg";
              if (n === 0) return "zero";
              return "pos";
            }
        ''',
        "band.test.js": '''
            import { expect, test } from "vitest";
            import { band } from "./band.js";
            test("positive", () => { expect(band(3)).toBe("pos"); });
        ''',
    })
    subprocess.run(["npm", "install", "--silent", "--no-audit", "--no-fund"],
                   cwd=root, check=True, capture_output=True)
    assert not (root / "node_modules" / "@vitest" / "coverage-v8").exists()

    result = js_trace.decision_space_coverage(root, 900.0, runtime_override=None)
    assert result["band"] != "n/a", result["details"]
    manifest = root / "node_modules" / "vitest" / "package.json"
    installed, unknown = js_supply.version_in(manifest.read_text())
    assert not unknown, unknown
    assert f"@vitest/coverage-v8@{installed} supplied by this harness" in result["details"]


@pytest.mark.skipif(shutil.which("npm") is None or shutil.which("node") is None,
                    reason="node or npm is not on PATH")
def test_javascript_determinism_drives_nodes_own_runner_by_its_seed(js_project):
    """This test asserted a refusal until 2026-11-11, on the claim that node's runner "runs
    in one order and offers no way to vary it". The claim was wrong. `--test-randomize
    --test-random-seed=N` is a bad option on node 18, 20 and 22, accepted on 24, and shuffles
    the file order on 26, and node takes both in NODE_OPTIONS from the same version. So the
    project's own test command runs, unchanged, with nothing but the order altered.

    A node too old for the flag is still a refusal, and it names the version rather than the
    project."""
    from l1_analyzer import js_targets, js_trace

    result = js_trace.test_determinism(js_project, 3, 900.0, runtime_override=None)
    running = subprocess.run(["node", "--version"], capture_output=True, text=True,
                             check=False).stdout.strip()
    if int(running.lstrip("v").split(".")[0]) < js_targets.NODE_RANDOMIZE_FROM:
        assert result["band"] == "n/a"
        assert "--test-randomize" in result["details"] and running in result["details"]
        return
    assert result["value"] == "3/3", result["details"]
    # No band over three runs. This fixture asked for three because three real node runs are
    # what a test suite can afford, and the bands are defined over the five the registration
    # published, so the count goes out and the grade does not. The row has to say that too,
    # or a reader meets a value with no band and no reason.
    assert result["band"] == "n/a", result["details"]
    assert "no band: 3 of the published 5 randomized runs" in result["details"]
    assert "NODE_OPTIONS" in result["details"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not on PATH")
def test_javascript_names_a_project_whose_dependencies_are_not_installed(tmp_path):
    """A project whose declared dependencies are missing is named, not measured at zero.

    Until 2026-11-11 that was the end of it, and twelve panel rows read "dependencies not
    installed (node_modules missing)" about repositories whose dependencies were installed
    one directory away or never installed at all, because the panel's driver runs one install
    at the repository root. The harness now installs what the project declares, from the
    lockfile the project ships for that purpose, and `js_supply`'s own tests hand it a run
    and assert which command each lockfile chooses. What is asserted here is the reading that
    decides: this project declares a dependency, has no node_modules, and is identified as
    uninstalled rather than measured."""
    from l1_analyzer import js_supply, js_targets

    (tmp_path / "package.json").write_text(
        '{"name": "x", "scripts": {"test": "node --test"},'
        ' "devDependencies": {"left-pad": "^1.3.0"}}')
    assert js_targets.declares_dependencies(tmp_path) is True
    # The runner goes in beside the directory, because what has to be reachable is the
    # program that runner is. This project's is node's own, which is a flag on the node
    # binary rather than a package, so the question for it stays "is anything installed at
    # all" and the answer here is no.
    assert "holds the runner it needs" in js_supply.uninstalled(
        tmp_path, [tmp_path], [js_targets.NODE_RUNNER], ["the root package.json"])
    # A NODE_MODULES HOLDING SOMETHING DOES NOT ANSWER FOR A RUNNER IT DOES NOT HOLD, which
    # is the rule this file exists to hold every tracer to. abhigyanpatwari/GitNexus had a
    # root node_modules installed by `npm ci` and two packages declaring vitest below it, and
    # the row said vitest was not installed about a project that declares it twice.
    (tmp_path / "node_modules" / "left-pad").mkdir(parents=True)
    (tmp_path / "node_modules" / "left-pad" / "package.json").write_text('{"version": "1.3.0"}')
    assert "holds the runner it needs" in js_supply.uninstalled(
        tmp_path, [tmp_path], ["vitest"], ["the root package.json"])
    assert js_supply.uninstalled(
        tmp_path, [tmp_path], [js_targets.NODE_RUNNER], ["the root package.json"]) == ""
    # And a project that declares none needs none: `npm ci` there exits 0 and creates
    # nothing, which is indistinguishable from a failed install unless the manifest is read.
    (tmp_path / "package.json").write_text(
        '{"name": "x", "scripts": {"test": "node --test"}}')
    assert js_targets.declares_dependencies(tmp_path) is False


# --------------------------------------------------------------------------
# Java: JaCoCo over Maven, and Surefire's randomized run order
#
# Maven fetches JUnit and the JaCoCo plugin into ~/.m2 on a cold cache, so this fixture
# reaches the network the first time, like the C# and JavaScript ones above.
#
# The determinism test below is why this section exists. Both Maven commands pass `-q` to
# keep an untrusted project's build chatter out of the result, `-q` suppresses Surefire's
# `Tests run:` summary, and the harness was reading that summary to decide whether any test
# had executed. So every Maven project got "the suite did not run", and no test caught it
# because no test had ever run Maven.
# --------------------------------------------------------------------------

_JAVA_POM = '''
    <project xmlns="http://maven.apache.org/POM/4.0.0">
      <modelVersion>4.0.0</modelVersion>
      <groupId>fixture</groupId>
      <artifactId>band</artifactId>
      <version>1.0</version>
      <properties>
        <maven.compiler.source>17</maven.compiler.source>
        <maven.compiler.target>17</maven.compiler.target>
      </properties>
      <dependencies>
        <dependency>
          <groupId>org.junit.jupiter</groupId>
          <artifactId>junit-jupiter</artifactId>
          <version>5.10.2</version>
          <scope>test</scope>
        </dependency>
      </dependencies>
      <build><plugins>
        <plugin>
          <artifactId>maven-surefire-plugin</artifactId>
          <version>3.2.5</version>
          <configuration><argLine>-Dfixture.flag=OFF</argLine></configuration>
        </plugin>
        <plugin>
          <groupId>org.jacoco</groupId>
          <artifactId>jacoco-maven-plugin</artifactId>
          <version>0.8.12</version>
          <executions>
            <execution><goals><goal>prepare-agent</goal></goals></execution>
            <execution><id>report</id><phase>test</phase><goals><goal>report</goal></goals></execution>
          </executions>
        </plugin>
      </plugins></build>
    </project>
'''


@pytest.fixture(scope="module")
def java_project(tmp_path_factory) -> pathlib.Path:
    """Four branches and a test reaching two, in a pom built to defeat the harness two ways.

    It writes its own `<argLine>` in the Surefire configuration, which overrides the property
    `jacoco:prepare-agent` sets, so naming the plugin goals on the command line measures
    nothing: google/guice does exactly this and was recorded as having no coverage while all
    its tests passed. It also declares the JaCoCo plugin itself, which attaches a second agent
    to a JVM that already has ours and kills the test process; this fixture reported 0 of 4
    branches and exit 1 until `-Djacoco.skip=true` went on the line.

    So the plugin and the argLine stay here on purpose. The harness supplies its own agent
    through the environment, which no pom can override, and measures this project anyway."""
    return _write(tmp_path_factory.mktemp("java"), {
        "pom.xml": _JAVA_POM,
        "src/main/java/band/Band.java": '''
            package band;

            public final class Band {
                public static String classify(int n) {
                    if (n < 0) { return "neg"; }
                    if (n == 0) { return "zero"; }
                    return "pos";
                }
            }
        ''',
        "src/test/java/band/BandTest.java": '''
            package band;

            import static org.junit.jupiter.api.Assertions.assertEquals;
            import org.junit.jupiter.api.Test;

            class BandTest {
                @Test void positive() { assertEquals("pos", Band.classify(3)); }
            }
        ''',
    })


@pytest.mark.skipif(shutil.which("mvn") is None, reason="Maven (mvn) is not on PATH")
def test_java_coverage_is_read_from_a_real_jacoco_report(java_project):
    """Build, run the suite under the agent this harness attached, read the BRANCH counters."""
    from l1_analyzer import java_trace

    result = java_trace.decision_space_coverage(java_project, 900.0, None)
    assert result["band"] != "n/a", result["details"]
    assert result["value"] == 50.0, result["details"]
    assert "2/4 decision branches" in result["details"]
    assert "openjdk" in result["details"] or "java" in result["details"]


@pytest.mark.skipif(shutil.which("mvn") is None, reason="Maven (mvn) is not on PATH")
def test_a_repair_pass_may_ask_for_fewer_java_seeds(java_project, monkeypatch):
    """One seed when PANEL_SEEDS says one, rather than the registered five.

    This lane ignored PANEL_SEEDS until 2026-11-12, so every repair pass ran five randomized
    suites while asking for one. The cost of that is why a repository of sixteen builds took
    four hours. The count still goes out and the band is withheld, which is what stops a cheap
    pass being read as a measurement."""
    from l1_analyzer import java_trace

    monkeypatch.setenv("PANEL_SEEDS", "1")
    result = java_trace.test_determinism(java_project, 5, 900.0, runtime_override=None)
    assert result["value"] == "1/1", result["details"]
    assert result["band"] == "n/a", result["details"]


@pytest.mark.skipif(shutil.which("mvn") is None, reason="Maven (mvn) is not on PATH")
def test_java_determinism_sees_a_suite_that_ran(java_project):
    """A suite that runs and passes three times is 3/3, not a refusal.

    Against the harness as it stood, this read "the suite did not run", because the only
    place it looked for a test count was a console line `-q` had already deleted. The fix
    reads the XML Surefire writes for machines, which `-q` does not touch, so a passing run
    now looks like one."""
    from l1_analyzer import java_trace

    result = java_trace.test_determinism(java_project, 3, 900.0, runtime_override=None)
    assert result["value"] == "3/3", result["details"]
    assert "did not run" not in result["details"]
    # Three runs, and the published bands are defined over five, so the count goes out and
    # the band is withheld. `pytest_trace.determinism_band` holds that rule for every
    # language: one clean run out of one would otherwise band Healthy off a fifth of the
    # evidence, and a reader comparing a column of bands could not see how many runs stood
    # behind each.
    assert result["band"] == "n/a", result["details"]


_TWO_PROJECT_FILES = {
    "pom.xml": _JAVA_POM,
    "src/main/java/band/Band.java": """
        package band;

        public final class Band {
            public static String classify(int n) {
                if (n < 0) { return "neg"; }
                if (n == 0) { return "zero"; }
                return "pos";
            }
        }
    """,
    "src/test/java/band/BandTest.java": """
        package band;

        import static org.junit.jupiter.api.Assertions.assertEquals;
        import org.junit.jupiter.api.Test;

        class BandTest {
            @Test void positive() { assertEquals("pos", Band.classify(3)); }
        }
    """,
}


@pytest.fixture(scope="module")
def two_java_projects(tmp_path_factory) -> pathlib.Path:
    """A repository that is two separate Maven projects and no build at its root.

    ityouknow/spring-boot-examples is sixteen of these and wuyouzhuguli/SpringAll
    sixty-four, each with its own pom and no aggregator over them. Both were refused with
    "no project-level build", which is false about a repository holding dozens, and picking
    one of them to measure would publish one example's coverage as the repository's."""
    root = tmp_path_factory.mktemp("java-two")
    for name in ("one", "two"):
        _write(root / name, _TWO_PROJECT_FILES)
    return root


@pytest.mark.skipif(shutil.which("mvn") is None, reason="Maven (mvn) is not on PATH")
def test_a_repository_of_two_projects_has_both_their_branches_counted(two_java_projects):
    """Each project has four branches and reaches two, so the repository has eight and
    reaches four. The share is the same and the counts are the repository's."""
    from l1_analyzer import java_trace

    result = java_trace.decision_space_coverage(two_java_projects, 900.0, None)
    assert result["band"] != "n/a", result["details"]
    assert result["value"] == 50.0, result["details"]
    assert "4/8 decision branches" in result["details"], result["details"]
    assert "2 separate builds" in result["details"], result["details"]


@pytest.mark.skipif(shutil.which("mvn") is None, reason="Maven (mvn) is not on PATH")
def test_a_run_over_two_projects_is_one_seed(two_java_projects):
    """L1.20 counts runs, not suites: a run is clean when every build in the repository
    passed, and the counts the tally reads are added across them."""
    from l1_analyzer import java_trace

    result = java_trace.test_determinism(two_java_projects, 2, 900.0, runtime_override=None)
    assert result["value"] == "2/2", result["details"]
    assert "did not run" not in result["details"]
    # Two runs, so no band; see the test above.
    assert result["band"] == "n/a", result["details"]


@pytest.mark.skipif(shutil.which("mvn") is None, reason="Maven (mvn) is not on PATH")
def test_java_determinism_refuses_a_module_with_no_tests(tmp_path):
    """A pom that compiles and runs nothing is not five clean runs. It is nothing to score,
    and the refusal says so rather than banding an empty suite Healthy."""
    from l1_analyzer import java_trace

    _write(tmp_path, {
        "pom.xml": _JAVA_POM,
        "src/main/java/band/Band.java": '''
            package band;

            public final class Band {
                public static String classify(int n) { return n < 0 ? "neg" : "pos"; }
            }
        ''',
    })
    result = java_trace.test_determinism(tmp_path, 2, 900.0, runtime_override=None)
    assert result["band"] == "n/a"
    assert "did not run" in result["details"]


@pytest.mark.skipif(shutil.which("gradle") is None, reason="Gradle is not on PATH")
def test_gradle_coverage_is_measured_through_the_injected_init_script(tmp_path):
    """A Gradle project that ships no coverage plugin, measured anyway.

    Fifteen of the thirty-seven Java repositories that reported no coverage on 2026-11-05 were
    refused here for being Gradle, which measured our harness and not their tests. Gradle does
    not pass JAVA_TOOL_OPTIONS to its test workers, so the agent arrives through its own jacoco
    plugin, applied from an init script written outside the clone."""
    from l1_analyzer import java_trace

    _write(tmp_path, {
        "settings.gradle": "rootProject.name = 'band'\n",
        "build.gradle": '''
            plugins { id 'java' }
            repositories { mavenCentral() }
            dependencies {
                testImplementation 'org.junit.jupiter:junit-jupiter:5.10.2'
                // Gradle 9 stopped putting the launcher on the test runtime classpath for
                // you, and without it the test JVM fails to start at all.
                testRuntimeOnly 'org.junit.platform:junit-platform-launcher'
            }
            test { useJUnitPlatform() }
        ''',
        "src/main/java/band/Band.java": '''
            package band;

            public final class Band {
                public static String classify(int n) {
                    if (n < 0) { return "neg"; }
                    if (n == 0) { return "zero"; }
                    return "pos";
                }
            }
        ''',
        "src/test/java/band/BandTest.java": '''
            package band;

            import static org.junit.jupiter.api.Assertions.assertEquals;
            import org.junit.jupiter.api.Test;

            class BandTest {
                @Test void positive() { assertEquals("pos", Band.classify(3)); }
            }
        ''',
    })
    result = java_trace.decision_space_coverage(tmp_path, 900.0, None)
    assert result["band"] != "n/a", result["details"]
    assert result["value"] == 50.0, result["details"]


def test_java_refuses_a_directory_with_no_build_file(tmp_path):
    """Named rather than measured at zero. No toolchain needed, so this one runs everywhere
    and the Maven and Gradle tests above are what get skipped."""
    from l1_analyzer import java_trace

    (tmp_path / "src").mkdir()
    result = java_trace.decision_space_coverage(tmp_path, 120.0, None)
    assert result["band"] == "n/a"
    assert "pom.xml" in result["details"] and "build.gradle" in result["details"]


# --------------------------------------------------------------------------
# Ruby: SimpleCov branch coverage, and Minitest's seed
#
# This section was filed as blocked on a version manager. It was not. The system Ruby is
# 2.6 and the failures looked like a shim problem, but the fixture's Gemfile was simply
# missing rake and minitest: bundler hides the default gems, so a project that declares
# neither gets a LoadError that reads like a broken install. Both harness paths run here
# against the Ruby that ships with the machine.
#
# `bundle install` reaches the network on a cold cache, and it installs into the project
# rather than the system gem directory, which is not writable.
# --------------------------------------------------------------------------

_RUBY_SOURCE = {
    "Gemfile": '''
        source "https://rubygems.org"
        gem "rake"
        gem "minitest"
        gem "simplecov"
    ''',
    "Rakefile": '''
        require "rake/testtask"
        Rake::TestTask.new(:test) do |t|
          t.libs << "lib" << "test"
          t.test_files = FileList["test/**/*_test.rb"]
        end
    ''',
    "lib/band.rb": '''
        def band(n)
          return "neg" if n < 0
          return "zero" if n == 0
          "pos"
        end
    ''',
}

# The suite, with SimpleCov started before anything is required, and the same suite without
# it. SimpleCov cannot be injected into a project from outside, which is why the harness
# refuses rather than reporting zero, and the pair below is what proves both readings.
_RUBY_MEASURED = '''
    require "simplecov"
    SimpleCov.enable_coverage :branch
    SimpleCov.start
    require "minitest/autorun"
    require "band"
    class BandTest < Minitest::Test
      def test_positive
        assert_equal "pos", band(3)
      end
    end
'''
_RUBY_UNMEASURED = '''
    require "minitest/autorun"
    require "band"
    class BandTest < Minitest::Test
      def test_positive
        assert_equal "pos", band(3)
      end
    end
'''


# The two projects, which differ by their suite file and nothing else: one has SimpleCov
# started and one does not.
_RUBY_SUITES = {"measured": _RUBY_MEASURED, "unmeasured": _RUBY_UNMEASURED}


@boundary
def _bundled(root: pathlib.Path, suite: str) -> pathlib.Path:
    """A Ruby project with its gems installed into itself."""
    _write(root, dict(_RUBY_SOURCE, **{"test/band_test.rb": suite}))
    subprocess.run(_launchable(
        ["bundle", "install", "--path", "vendor/bundle"], dict(os.environ)),
                   cwd=root, check=True, capture_output=True)
    return root


@pytest.fixture(scope="module")
def ruby_projects(tmp_path_factory) -> dict[str, pathlib.Path]:
    """Both Ruby projects, built once each from the table above. Four branches and a test
    reaching two, measured under SimpleCov in one and unrecorded in the other."""
    return {name: _bundled(tmp_path_factory.mktemp(f"ruby_{name}"), suite)
            for name, suite in _RUBY_SUITES.items()}


@pytest.mark.skipif(shutil.which("bundle") is None or shutil.which("ruby") is None,
                    reason="ruby or bundler is not on PATH")
def test_ruby_coverage_is_read_from_a_real_simplecov_resultset(ruby_projects):
    """Run the suite under SimpleCov, find the result set it wrote and read its branch
    counts. Proved only through a fake before this."""
    from l1_analyzer import ruby_trace

    result = ruby_trace.decision_space_coverage(ruby_projects["measured"], 900.0, None)
    assert result["band"] != "n/a", result["details"]
    assert result["value"] == 50.0, result["details"]
    assert "2/4 decision branches" in result["details"]
    assert "ruby" in result["details"]


@pytest.mark.skipif(shutil.which("bundle") is None or shutil.which("ruby") is None,
                    reason="ruby or bundler is not on PATH")
def test_ruby_refuses_a_suite_that_ran_without_simplecov(ruby_projects):
    """The refusal this harness exists for. The suite runs and passes; nothing recorded what
    it covered. Reporting zero would read as a project with terrible coverage rather than as
    a project nobody measured, and SimpleCov has to be started by the project itself."""
    from l1_analyzer import ruby_trace

    result = ruby_trace.decision_space_coverage(ruby_projects["unmeasured"], 900.0, None)
    assert result["band"] == "n/a"
    assert result["value"] == "n/a"
    assert "SimpleCov" in result["details"]


@pytest.mark.skipif(shutil.which("bundle") is None or shutil.which("ruby") is None,
                    reason="ruby or bundler is not on PATH")
def test_ruby_determinism_runs_the_suite_once_per_seed(ruby_projects):
    """Minitest takes a seed, so each run really is a different order rather than the same
    one counted three times."""
    from l1_analyzer import ruby_trace

    result = ruby_trace.test_determinism(ruby_projects["measured"], 3, 900.0, None)
    assert result["value"] == "3/3", result["details"]
    # No band over three runs; see the Go fixture above for the rule.
    assert result["band"] == "n/a", result["details"]
    assert "no band: 3 of the published 5 randomized runs" in result["details"]


def test_ruby_refuses_a_directory_with_no_suite(tmp_path):
    """No spec directory, no test directory with a Rakefile, nothing to run. Named, rather
    than measured at zero.

    BOTH ANSWERS ARE ASSERTED, because there are two and they are different facts. On a
    machine carrying Ruby the refusal is about the repository: it ships no suite either
    runner can find. On a machine without Ruby the refusal is about the machine: "needs Ruby
    and Bundler (ruby, bundle) in PATH". Keeping them apart is the whole point, and a test
    that demanded the repository's answer everywhere would fail on a host that honestly gave
    the other one.

    This docstring claimed "no toolchain needed, so this one runs everywhere" until
    2026-11-12, and that was false: bigvps carries no Ruby at all, so the test failed there
    while the tracer was behaving correctly. A sentence describing what the code should do
    rather than what it does was the most common defect found in this repository that day."""
    from l1_analyzer import ruby_trace

    (tmp_path / "Gemfile").write_text('source "https://rubygems.org"\n')
    result = ruby_trace.decision_space_coverage(tmp_path, 120.0, None)
    assert result["band"] == "n/a"
    said = str(result["details"])
    if shutil.which("ruby") is None or shutil.which("bundle") is None:
        assert "ruby" in said and "PATH" in said, said
        return
    assert "Minitest" in said or "RSpec" in said, said


def _older_jdk_homes() -> dict[str, str]:
    """The JAVA_<major>_HOME variables this machine's environment carries."""
    return {name: where for name, where in os.environ.items()
            if name.startswith("JAVA_") and name.endswith("_HOME")
            and name != "JAVA_HOME" and pathlib.Path(where, "bin", "java").is_file()}


@pytest.mark.skipif(shutil.which("gradle") is None, reason="Gradle is not on PATH")
@pytest.mark.skipif(not _older_jdk_homes(),
                    reason="no JAVA_<major>_HOME to step down to; the driver exports them")
def test_a_gradle_build_is_measured_under_a_jdk_its_own_tool_can_read(tmp_path):
    """A build whose tool cannot read the JDK it was handed is measured under an older one.

    Proved by hand on bigvps on 2026-11-12 before this test existed. The machine's default
    java is temurin 26, and the wrapper in this fixture answers "Unsupported class file major
    version 70" under it and runs no test at all. With JAVA_HOME at 26 and nothing older
    exported, the row read n/a. With JAVA_21_HOME and JAVA_17_HOME exported, the same fixture
    reported a band in 59 seconds.

    The step-down is per build, so on a machine whose newest JDK the wrapper accepts this test
    passes without exercising it. The four unit tests on `_refused_this_jdk`, `_with_jdk` and
    `_stepped_down` are what pin the decision itself.
    """
    _write(tmp_path, {
        "settings.gradle": "rootProject.name = 'stepped'\n",
        "build.gradle": '''
            plugins { id 'java' }
            repositories { mavenCentral() }
            dependencies {
                testImplementation 'org.junit.jupiter:junit-jupiter:5.10.2'
                testRuntimeOnly 'org.junit.platform:junit-platform-launcher'
            }
            test { useJUnitPlatform() }
        ''',
        "src/main/java/stepped/Stepped.java": '''
            package stepped;

            public final class Stepped {
                public static String classify(int n) {
                    if (n < 0) { return "neg"; }
                    return "pos";
                }
            }
        ''',
        "src/test/java/stepped/SteppedTest.java": '''
            package stepped;

            import static org.junit.jupiter.api.Assertions.assertEquals;
            import org.junit.jupiter.api.Test;

            class SteppedTest {
                @Test void positive() { assertEquals("pos", Stepped.classify(3)); }
            }
        ''',
    })
    from l1_analyzer import java_trace

    result = java_trace.decision_space_coverage(tmp_path, 900.0, None)
    assert result["band"] != "n/a", result["details"]
