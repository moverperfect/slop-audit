"""Runtime harness for L1.19 and L1.20 on a repository built by make and tested by jtreg.

WHAT FORCED IT. openjdk/jdk is in the Paper A panel and nothing in this harness could start
it. It is configured by a shell script, built by make, and tested by jtreg, which is
Oracle's own regression harness and not a JUnit runner: a test is a `.java` file carrying
`@test` tags in its comment header, and jtreg compiles and runs each one in its own JVM.
`java_trace` knows Maven and Gradle and had nothing to run, and the panel driver's install
step has no command that would configure a build.

WHAT THIS MEASURES, AND WHAT IT DOES NOT. Two of the four readings, and the two it does not
take are both limits of OURS, stated as ours.

- **The install is verified**, by running the JDK the build produced. `make images` writes a
  whole JDK, so `bin/java -version` from the build directory is the plainest possible proof
  that it worked, and a stronger one than make's exit code.

- **The suite executes.** `make test TEST=<tier>` runs jtreg, and make prints its own summary
  table, which carries TOTAL, PASS, FAIL and ERROR per test group. `JTREG="OPTIONS=-xml"`
  also asks jtreg for ant/junit XML in its work directory, which is the machine-readable
  report this harness would otherwise have none of.

- **L1.19 branch coverage is out of reach here, and the reason is ours and not the
  project's.** Measured rather than argued, on 2026-11-13, by attaching the agent to a
  16-test jtreg group against the JDK this build produced. JaCoCo recorded 2,920 classes and
  not one of them was a `java/*`, `jdk/internal/*` or `sun/*` class; what it recorded was
  jtreg's own agent, because the code under test here is the JDK itself and its classes are
  loaded by the bootstrap loader before any agent runs. Pointing JaCoCo's reporter at the
  built `java.base` module then fails outright with "Can't add different class with same
  name: java/util/OptionalLong". OpenJDK's own build integrates JCov for coverage, through
  `make/Coverage.gmk` and `configure --with-jcov`, and this harness does not supply JCov, so
  the reading is owed rather than refused.

  AND THE AGENT IS NOT ATTACHED BY THIS DRIVER, which settles a hazard an earlier version of
  this file left open. That probe set JAVA_TOOL_OPTIONS on a command line by hand, and every
  JVM it started printed `Picked up JAVA_TOOL_OPTIONS:` on stderr, which a jtreg test
  comparing a child process's output would read. No run this driver makes can see that
  variable: `_env` hands a run TMPDIR and LANG and nothing else, `environment.PASSED_THROUGH`
  does not carry the name so the parent's copy cannot reach the child, and the panel driver
  never sets it. The hazard was in the probe and not in the measurement path.

- **L1.20 is not measurable with jtreg**, and that is a fact about the runner. `jtreg -help
  all` is 449 lines on jtreg 8.3 and names no seed, no shuffle and no ordering option at
  all; the only concurrency control is `-conc:<factor>`, which varies when tests finish and
  not the order they are started in. So this returns n/a naming jtreg rather than running one
  fixed order five times.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from l1_analyzer import disclosure, jvm_coverage, supplied
from l1_analyzer.boundary import boundary
from l1_analyzer.pytest_trace import L1Result

# What this repository has to carry for its build to be make's and its tests jtreg's. All
# three, because each alone is ordinary: plenty of projects ship a `configure`, and a
# `TEST.ROOT` is jtreg's marker but appears inside a vendored copy of the JDK's tests too.
_CONFIGURE = "configure"
_MAIN_MAKEFILE = Path("make") / "Main.gmk"
_TEST_ROOT_GLOB = "test/*/TEST.ROOT"

# Which test group is run. tier1 is the project's own name for the group it asks every
# contributor to run before posting a change, and it is OUR choice of scope among the tiers
# the project declares, so every sentence here names it.
TIER = "tier1"

# jtreg, supplied by this harness rather than asked of the target, on the same footing as
# JaCoCo for Maven and coverlet for .NET. OpenJDK's build requires it and does not vendor it:
# `make/autoconf/lib-tests.m4` only checks the version of a jtreg it is pointed at. The
# version and digest are this harness's pins, read with sha1sum on 2026-11-13 from the
# archive that URL served.
JTREG_VERSION = "8.3+1"
_JTREG_URL = "https://builds.shipilev.net/jtreg/jtreg-8.3%2B1.zip"
_JTREG_SHA1 = "e266adc5d2c7322d9ccda80e5d2a9991708789e8"

# googletest, which OpenJDK's own hotspot gtest suite is built from and which this
# repository does not vendor. `configure` takes it with `--with-gtest=<prefix>` and checks
# for `googletest/include/gtest/gtest.h`, `googlemock/include/gmock/gmock.h` and a
# `set(GOOGLETEST_VERSION ...)` line in the prefix's CMakeLists.txt.
#
# WHY IT IS SUPPLIED AND NOT OPTIONAL. The first run of this driver configured without the
# flag, and six of the ten non-passing results in the hotspot tier1 group on 2026-11-13 were
# gtest wrappers, each failing with "TESTBUG: the library has not been found in
# .../images/test/hotspot/jtreg/native. Did you forget to use --with-gtest to configure?".
# Those six are this harness's omission and not OpenJDK's code, and a row that counted them
# as failures would have published our gap as the project's answer.
#
# THE VERSION IS THE PROJECT'S OWN NUMBER. `make/autoconf/lib-tests.m4` sets
# GTEST_MINIMUM_VERSION, which was 1.14.0 on 2026-11-13, and this fetches exactly that so
# the choice is the project's rather than ours. `_gtest_minimum` reads it and the install
# says so rather than fetching an archive configure would refuse.
#
# THE DIGEST IS AN INTEGRITY CHECK AND NOT A SIGNATURE. GitHub generates a source archive
# for a tag on demand and has regenerated such archives before, so this sha256 is the one
# this machine measured on the archive it fetched on 2026-11-13. A mismatch means re-pin it
# after looking, not that somebody tampered with it.
GTEST_VERSION = "1.14.0"
_GTEST_URL = f"https://github.com/google/googletest/archive/refs/tags/v{GTEST_VERSION}.tar.gz"
_GTEST_SHA256 = "8ad598c73ad796e0d8280b082cebd82a630d73e73cd3c70057938a6501bba5d7"
_GTEST_MINIMUM = re.compile(r"^GTEST_MINIMUM_VERSION=(\S+)", re.MULTILINE)
_LIB_TESTS = Path("make") / "autoconf" / "lib-tests.m4"


def version_at_least(have: str, want: str) -> bool:
    """Whether `have` is `want` or newer, compared the way configure compares them.

    configure pads each part to five digits and compares the strings, which is the same
    answer as comparing the parts as numbers. Pure, so the comparison can be asserted."""
    def parts(text: str) -> list[int]:
        return [int(one) for one in text.split(".") if one.isdigit()]
    return parts(have) >= parts(want)


@boundary
def gtest_minimum(repo: Path) -> str | None:
    """The googletest version this project says it needs, or None when it does not say."""
    conf = repo / _LIB_TESTS
    if not conf.is_file():
        return None
    found = _GTEST_MINIMUM.search(conf.read_text())
    return found.group(1) if found else None


def gtest_source(repo: Path) -> Path | str:
    """googletest on disk, at the prefix `--with-gtest` wants, or the reason there is none.

    The project's own minimum is checked against what this harness pins, and a pin older
    than the minimum is reported rather than handed to configure, which would refuse it with
    a message about our archive."""
    wanted = gtest_minimum(repo)
    if wanted is not None and not version_at_least(GTEST_VERSION, wanted):
        return (f"this project needs googletest {wanted} or newer and this harness pins "
                f"{GTEST_VERSION}, so its gtest tests cannot be built here")
    into = supplied.cache_dir("googletest", GTEST_VERSION)
    archive = supplied.fetched(_GTEST_URL, into / f"v{GTEST_VERSION}.tar.gz", _GTEST_SHA256,
                               "sha256")
    if isinstance(archive, str):
        return archive
    unpacked = supplied.unpacked(archive, into / "unpacked",
                                 f"googletest-{GTEST_VERSION}")
    if isinstance(unpacked, str):
        return unpacked
    return _gtest_prefix_or_reason(unpacked)


@boundary
def _gtest_prefix_or_reason(prefix: Path) -> Path | str:
    """The unpacked prefix, when it holds the two headers configure checks for."""
    gtest = prefix / "googletest" / "include" / "gtest" / "gtest.h"
    gmock = prefix / "googlemock" / "include" / "gmock" / "gmock.h"
    missing = [str(one) for one in (gtest, gmock) if not one.is_file()]
    return prefix if not missing else (
        f"{prefix} is not a googletest prefix: it has no {', no '.join(missing)}")


# Where the project itself declares the boot JDK it builds with, and under which names. A
# build of OpenJDK n needs a JDK of n-1 to compile it, and this machine's newest is older
# than that for a repository at the tip of mainline: openjdk/jdk was version 28 on
# 2026-11-13 and bigvps carried up to 26. The project's own CI configuration names the exact
# archive and its sha256, so fetching that is reading a dependency the project declares
# rather than choosing one.
_BOOT_JDK_CONF = Path("make") / "conf" / "github-actions.conf"
_BOOT_JDK_URL = re.compile(r"^(\w+)_BOOT_JDK_URL=(\S+)$", re.MULTILINE)
_BOOT_JDK_SHA = re.compile(r"^(\w+)_BOOT_JDK_SHA256=(\S+)$", re.MULTILINE)

# make's own summary table, which it prints after a test run. One row per test group.
#
# WRITTEN AGAINST THE REAL TABLE, after the invented one let this read zero from a run of
# 11,514 tests. The first version of this pattern expected four counts and allowed a
# trailing `<<`, and the fixture in the test file was written to match the pattern rather
# than the tool. make prints FIVE counts, TOTAL PASS FAIL ERROR SKIP, and marks a group that
# had failures by wrapping the whole row, `>> ` before the name and ` <<` after the last
# count. So the pattern matched nothing and `how_far` reported "no count of any kind, so no
# test ran" about openjdk/jdk's completed tier1 on 2026-11-13. A fixture somebody invented
# is a test of the invention; the captured table is in the test file now.
_SUMMARY_ROW = re.compile(
    r"^\s*(?:>>\s*)?(\S+:\S+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*(?:<<)?\s*$",
    re.MULTILINE)

# jtreg's own count for one test group, which it prints as that group finishes. Better than
# make's table because it arrives before the whole run ends, and better than counting the
# per-test lines below because it is the runner's own arithmetic. Read off the hotspot tier1
# group on bigvps on 2026-11-13: "Test results: passed: 3,704; failed: 6; error: 4;
# skipped: 8; excluded: 21". The counts carry thousands separators, so the commas come out
# before the number is read.
_GROUP_RESULTS = re.compile(
    r"^Test results: passed: ([\d,]+)(?:; failed: ([\d,]+))?(?:; error: ([\d,]+))?",
    re.MULTILINE)

# jtreg's own line per test, which it prints as the run goes. The last resort of three,
# because the two counts above arrive only when a group or the whole run has finished, and a
# run this harness stopped at its own bound has neither: without these, a tier of 3,000 tests
# that our clock cut short would have reported "no test ran", which is our limit stated as
# the project's answer.
#
# A TEST NAME AND NOT A SENTENCE. jtreg ends a group that had failures with "Error: Some
# tests failed or other problems occurred.", and a pattern of `^Error: \S+` counted that as
# an errored test: the hotspot group's four errors read as five on 2026-11-13. A jtreg test
# is a `.java` file, optionally with a `#id`, so the name is what the pattern requires.
_PASSED_LINE = re.compile(r"^Passed: \S+\.java\b", re.MULTILINE)
_FAILED_LINE = re.compile(r"^FAILED: \S+\.java\b", re.MULTILINE)
_ERROR_LINE = re.compile(r"^Error: \S+\.java\b", re.MULTILINE)

# What a jtreg test prints when the native library its wrapper needs was never built, and the
# configure flag that builds it. OUR configure omitted `--with-gtest` on 2026-11-13, so six
# of the hotspot tier1 group's ten non-passing results were gtest wrappers failing with this
# message, and a row that counted them as the project's failures would have blamed OpenJDK
# for a flag this harness did not pass. The repair is to supply googletest and pass the flag;
# until then the row names the cause.
_NO_GTEST = "Did you forget to use --with-gtest to configure?"

# How long the two halves of this install may take, as separate numbers because they are
# separate jobs. Configuring is a shell script reading the machine. Building is a compile of
# a whole JDK: `make images test-image` on bigvps with eight jobs and four other measurement
# lanes on the box took over 20 minutes on 2026-11-13.
CONFIGURE_TIMEOUT = 1800.0
BUILD_TIMEOUT = 14400.0


@boundary
def recognises(repo: Path) -> bool:
    """Whether this repository is built by make and tested by jtreg.

    All three markers, so that a project shipping a vendored copy of the JDK's tests, or an
    unrelated `configure`, is not taken from the lane that already measures it."""
    return ((repo / _CONFIGURE).is_file()
            and (repo / _MAIN_MAKEFILE).is_file()
            and any(repo.glob(_TEST_ROOT_GLOB)))


def host_key() -> str:
    """The prefix this machine's boot JDK is declared under in the project's CI configuration.

    The names are the project's: LINUX_X64, LINUX_AARCH64, MACOS_AARCH64, MACOS_X64,
    WINDOWS_X64. Pure, so the mapping can be asserted without a machine of each kind."""
    system = {"Linux": "LINUX", "Darwin": "MACOS", "Windows": "WINDOWS"}.get(
        platform.system(), platform.system().upper())
    machine = {"x86_64": "X64", "AMD64": "X64", "arm64": "AARCH64",
               "aarch64": "AARCH64"}.get(platform.machine(), platform.machine().upper())
    return f"{system}_{machine}"


def declared_boot_jdk(conf_text: str, key: str) -> tuple[str, str] | None:
    """(url, sha256) of the boot JDK this project declares for this machine, or None.

    Pure, and the whole reason this is a function: the file is 60 lines of five platforms'
    archives and the choice between them is a decision, which belongs out of the read."""
    urls = dict(_BOOT_JDK_URL.findall(conf_text))
    digests = dict(_BOOT_JDK_SHA.findall(conf_text))
    if key in urls and key in digests:
        return urls[key], digests[key]
    return None


@boundary
def boot_jdk(repo: Path) -> Path | str:
    """The boot JDK this project declares, on disk, or the reason there is none.

    Fetched rather than looked for on the machine, because the version a mainline JDK build
    needs is newer than any release a Linux distribution carries. `supplied.fetched` checks
    the digest the project itself published before it writes anything."""
    conf = repo / _BOOT_JDK_CONF
    if not conf.is_file():
        return (f"this repository declares no boot JDK: {_BOOT_JDK_CONF} is not in it, and a "
                f"JDK build needs a JDK one release older than the one it is building")
    declared = declared_boot_jdk(conf.read_text(), host_key())
    if declared is None:
        return (f"{_BOOT_JDK_CONF} names no boot JDK for {host_key()}, so this machine is "
                f"not one the project publishes a boot JDK for")
    url, digest = declared
    name = url.rsplit("/", 1)[-1]
    into = supplied.cache_dir("openjdk-boot", name)
    # The digest is sha256 because that is how the project published it, and `supplied`
    # implements sha1 and sha512-base64 and raises on any other name. A raise here would end
    # the install with a traceback and no row, so the name it does not implement is returned
    # as the reason instead: the information is kept and the caller decides. The request to
    # add sha256 beside the other two is filed with the owner of that file, and until it
    # lands this is the sentence a reader gets.
    try:
        archive = supplied.fetched(url, into / name, digest, "sha256")
    except ValueError as unimplemented:
        return (f"this project declares its boot JDK with a sha256 digest and this harness "
                f"cannot check one: {unimplemented}")
    if isinstance(archive, str):
        return archive
    unpacked = supplied.unpacked(archive, into / "unpacked", "")
    if isinstance(unpacked, str):
        return unpacked
    home = next((one for one in sorted(unpacked.glob("*")) if (one / "bin" / "javac").is_file()),
                None)
    return home if home is not None else f"{archive} unpacked with no bin/javac under it"


@boundary
def jtreg_home() -> Path | str:
    """jtreg on disk, or the reason it is not there."""
    into = supplied.cache_dir("jtreg", JTREG_VERSION)
    archive = supplied.fetched(_JTREG_URL, into / "jtreg.zip", _JTREG_SHA1, "sha1")
    if isinstance(archive, str):
        return archive
    unpacked = supplied.unpacked(archive, into / "unpacked", "jtreg")
    if isinstance(unpacked, str):
        return unpacked
    return unpacked if (unpacked / "lib" / "jtreg.jar").is_file() else (
        f"{unpacked} holds no lib/jtreg.jar")


# DEBUG SYMBOLS, AND WHY THIS LIST IS EMPTY RATHER THAN SAYING "none".
#
# The first version of this configure passed `--with-native-debug-symbols=none`, to save the
# disk a shared machine was short of. Three of openjdk/jdk's own gtest cases then failed, and
# they failed for our flag rather than for their code: `os_linux::decoder_get_source_info_
# valid`, `_valid_overflow` and `_valid_overflow_minimal` each call
# `Decoder::get_source_info` on a known function and assert it returns a source FILE NAME and
# a LINE NUMBER, which only debug information can supply. `test/hotspot/gtest/runtime/
# test_os_linux.cpp` lines 399, 426 and 437 are where they assert it.
#
# The fourth case in that file is the proof rather than the hypothesis:
# `decoder_get_source_info_invalid` expects NO source info for a bad address, and it passed
# in the same run. The three that need debug info failed and the one that does not need it
# passed, so the flag is the cause and not the code.
#
# Measured over two runs of that group on 2026-11-13. Without googletest the six gtest
# wrappers failed with "Did you forget to use --with-gtest to configure?". With googletest
# and with symbols stripped they failed with "gtest execution failed; exit code = 2. the
# failed tests: [os_linux::decoder_get_source_info_valid_vm, ...]". Two of our own flags,
# one after the other, recorded as that project's failures.
_DEBUG_SYMBOLS: tuple[str, ...] = ()


def _env(scratch: Path) -> dict[str, str]:
    """What a make or configure run gets. No JAVA_HOME: the build is told which JDK to use by
    `--with-boot-jdk`, and a JAVA_HOME pointing somewhere else is one more thing for configure
    to disagree with."""
    return {"TMPDIR": str(scratch), "LANG": "C"}


@boundary
def configuration(repo: Path) -> Path | str:
    """The build directory configure made, or the reason there is none.

    One directory per configuration, named for the platform and build type, and a tree that
    has been configured once holds exactly one. More than one is this harness having
    configured the same clone twice, which it does not do, so the newest is taken and said."""
    found = sorted((repo / "build").glob("*/spec.gmk"))
    if not found:
        return f"{repo / 'build'} holds no configured build: no spec.gmk under it"
    return found[-1].parent


@boundary
def install(repo: Path, scratch: Path, timeout_seconds: float) -> dict[str, object]:
    """Configure and build this JDK, and prove it by running the JDK it produced.

    `timeout_seconds` is the caller's bound on the whole install and is spent on the build,
    which is the part that takes the time. Configure gets its own smaller bound because a
    configure that has not finished in half an hour is not going to.
    """
    # MAKE FIRST, for the reason `ant_trace.usable_jdk` gives: the shared runner raises
    # FileNotFoundError when a program is not on the machine, so a host without make would
    # have raised out of the install rather than saying what was missing.
    if shutil.which("make") is None:
        missing = ("make is not installed on this machine, so this repository's own build "
                   "cannot be run here at all")
        return {"installed": False, "verified": missing, "by": None,
                "attempts": [missing], "jdk": None}
    boot = boot_jdk(repo)
    if isinstance(boot, str):
        return {"installed": False, "verified": boot, "by": None, "attempts": [boot],
                "jdk": None}
    jtreg = jtreg_home()
    if isinstance(jtreg, str):
        return {"installed": False,
                "verified": f"jtreg {JTREG_VERSION} is not on this machine, and this "
                            f"repository's tests are jtreg tests: {jtreg}",
                "by": None, "attempts": [jtreg], "jdk": str(boot)}
    jobs = max(1, (os.cpu_count() or 2) // 3)
    # googletest, so that this tier's gtest wrappers can be built. Without the flag they
    # fail with a message naming it, and those failures are ours. See `GTEST_VERSION`.
    gtest = gtest_source(repo)
    said_gtest = (f"; googletest {GTEST_VERSION} was supplied, so this tier's gtest wrappers "
                  f"were built" if isinstance(gtest, Path) else
                  f"; googletest was NOT supplied and this tier's gtest wrappers therefore "
                  f"cannot pass, which is this harness's gap and not this project's: {gtest}")
    configured = jvm_coverage.run_untrusted(
        ["bash", _CONFIGURE, f"--with-boot-jdk={boot}", f"--with-jtreg={jtreg}",
         *([f"--with-gtest={gtest}"] if isinstance(gtest, Path) else []),
         "--disable-warnings-as-errors", *_DEBUG_SYMBOLS, f"--with-jobs={jobs}"],
        cwd=repo, env=_env(scratch), timeout_seconds=min(timeout_seconds, CONFIGURE_TIMEOUT))
    # OUR OWN CLOCK FIRST. `run_untrusted` returns 124 for a run this harness stopped, and a
    # row that read only the exit code would say "`bash configure` exited 124", which a reader
    # cannot tell from a configure that refused the machine. See `jvm_coverage.stopped_by_us`.
    ours = jvm_coverage.stopped_by_us(configured.returncode,
                                      min(timeout_seconds, CONFIGURE_TIMEOUT),
                                      "`bash configure`")
    if ours is not None:
        return {"installed": False, "verified": ours, "by": "bash configure",
                "attempts": ["bash configure"], "jdk": str(boot), "ours_ran_out": True}
    if configured.returncode != 0:
        return {"installed": False,
                "verified": f"`bash configure` exited {configured.returncode} with the boot "
                            f"JDK this project declares: "
                            f"{disclosure.tail(configured.stdout, configured.stderr)}",
                "by": "bash configure", "attempts": ["bash configure"], "jdk": str(boot)}
    built = jvm_coverage.run_untrusted(
        ["make", "images", "test-image"], cwd=repo, env=_env(scratch),
        timeout_seconds=min(timeout_seconds, BUILD_TIMEOUT))
    stopped = jvm_coverage.stopped_by_us(built.returncode, min(timeout_seconds, BUILD_TIMEOUT),
                                         "`make images test-image`")
    if stopped is not None:
        return {"installed": False, "verified": stopped, "by": "make images test-image",
                "attempts": ["bash configure", "make images test-image"], "jdk": str(boot),
                "ours_ran_out": True}
    where = configuration(repo)
    if isinstance(where, str):
        return {"installed": False,
                "verified": f"`make images test-image` exited {built.returncode} and {where}: "
                            f"{disclosure.tail(built.stdout, built.stderr)}",
                "by": "make images test-image", "attempts": ["bash configure", "make images"],
                "jdk": str(boot)}
    produced = where / "images" / "jdk" / "bin" / "java"
    ran = jvm_coverage.run_untrusted([str(produced), "-version"], cwd=repo, env=_env(scratch),
                                     timeout_seconds=120) if produced.is_file() else None
    if ran is None or ran.returncode != 0:
        said = "the build produced no bin/java" if ran is None else disclosure.tail(
            ran.stdout, ran.stderr)
        return {"installed": False,
                "verified": f"`make images test-image` exited {built.returncode} and the JDK "
                            f"it was meant to produce does not run: {said}",
                "by": "make images test-image",
                "attempts": ["bash configure", "make images test-image"], "jdk": str(boot)}
    test_image = where / "images" / "test"
    return {"installed": True,
            "verified": f"the JDK this build produced runs: "
                        f"{disclosure.plain(ran.stderr).splitlines()[0] if ran.stderr else ''}"
                        f"; the test image is "
                        f"{'present' if test_image.is_dir() else 'absent'} at {test_image}"
                        f"{said_gtest}",
            "by": f"bash configure --with-boot-jdk --with-jtreg; make images test-image "
                  f"(jtreg {JTREG_VERSION}, boot JDK declared by the project itself)",
            "attempts": ["bash configure", "make images test-image"], "jdk": str(boot)}


def counted(output: str) -> tuple[int, int, int, int]:
    """(total, pass, fail, error) summed over every group in make's own summary table.

    Pure, so the reader can be asserted against a captured table. Summed because `make test`
    prints one row per test group and a run of a tier covers several."""
    rows = _SUMMARY_ROW.findall(output)
    return (sum(int(row[1]) for row in rows), sum(int(row[2]) for row in rows),
            sum(int(row[3]) for row in rows), sum(int(row[4]) for row in rows))


def results(output: str) -> tuple[int, int, int]:
    """(passed, failed, errored) summed over every test group jtreg has finished.

    Pure. A group that has not finished contributes nothing, which is why `seen` below exists
    for a run our clock cut short in the middle of one."""
    rows = _GROUP_RESULTS.findall(output)

    def total(index: int) -> int:
        """One column of jtreg's group counts, with its thousands separators removed."""
        return sum(int((row[index] or "0").replace(",", "")) for row in rows)

    return total(0), total(1), total(2)


def ours_among(output: str) -> str:
    """What in this run's failures this harness caused, said so the row does not blame the
    project for it, or nothing when there is none.

    Pure. One cause so far and it is named rather than inferred: a gtest wrapper says in its
    own message which configure flag was missing."""
    return (f"some of these failures are this harness's: a test reported "
            f"\"{_NO_GTEST}\", which is a flag this run's configure did not pass, so the "
            f"gtest wrappers in this tier could not pass"
            if _NO_GTEST in output else "")


def seen(output: str) -> tuple[int, int, int]:
    """(passed, failed, errored) from the lines jtreg prints as it goes.

    Pure. This is what a run that did not reach its summary table still knows about itself,
    and it is the difference between reporting our own stopwatch and reporting that nothing
    ran."""
    return (len(_PASSED_LINE.findall(output)), len(_FAILED_LINE.findall(output)),
            len(_ERROR_LINE.findall(output)))


# Where jtreg leaves its own count for each test group it ran, one file per group under the
# configured build. The file holds exactly the `Test results:` line `results` already reads,
# so the count on a row is the runner's own arithmetic read off disk rather than ours.
_STATS = Path("text") / "stats.txt"


@boundary
def reported_tests(where: Path) -> tuple[int | None, str]:
    """(how many tests jtreg reported for this repository, where the count came from).

    READ OFF DISK AND NOT FROM A RUN OF OUR OWN, because L1.20 for this repository runs
    nothing: jtreg has no seed, so there is no run here to count. The suite did run, under
    L1.19, and jtreg wrote its own count for each group into
    `test-results/<group>/text/stats.txt`. A verdict that could not see that count read
    `DID NOT RUN` over openjdk/jdk's 11,118 passing tests, which is the contradiction the
    fourth verdict word exists to end.

    None, never zero, when no group wrote a stats file: a zero would say this repository's
    suite ran nothing, which is a claim about the project that nothing established.

    WHAT THE NUMBER IS A COUNT OF, said because it is not quite "this suite's size". It is
    what jtreg LAST wrote on this checkout. The panel reads it in the same measurement as
    the run that wrote it, so the two agree; a second run on one clone does not, because
    make resets the group it is about to run. Measured on 2026-11-13, when this read 7,426
    while a finished tier1 had reported 11,139: a re-run of the hotspot group had removed
    that group's stats file and not yet written its replacement, and the four remaining
    files summed to exactly 7,426.

    One more thing a reader should not be surprised by: for the langtools group, make's own
    summary table said 4,777 passed and jtreg's own stats line says 4,778. Both are the
    project's own numbers from one run, and this reads the stats line."""
    found = sorted((where / "test-results").glob(f"*/{_STATS}"))
    if not found:
        return None, ""
    passed, failed, errored = results("\n".join(one.read_text() for one in found))
    total = passed + failed + errored
    if total == 0:
        return None, ""
    return total, (f"the count is jtreg's own, read from the {len(found)} group stats "
                   f"file(s) under {where / 'test-results'}, which hold what jtreg LAST "
                   f"wrote on this checkout rather than what any one run reported: the "
                   f"panel reads them in the same measurement as the run that wrote them, "
                   f"and a second run on one clone resets the group it is about to run")


def ran_tests(output: str) -> bool:
    """Whether this run executed a test, by any of the three counts this output can carry."""
    return counted(output)[0] > 0 or results(output)[0] > 0 or sum(seen(output)) > 0


def how_far(output: str) -> str:
    """What this run got through, from the best count its output carries.

    THREE READERS IN ORDER, and the order is the whole of this function. make's summary table
    is the most complete and arrives only when the whole run ends. jtreg's own group count
    arrives as each group finishes and is the runner's own arithmetic. Counting the per-test
    lines is the last resort, for a run stopped in the middle of a group, and it is the only
    one of the three whose arithmetic is ours.

    Pure, so each rung can be asserted against a captured run."""
    total, passed, failed, errored = counted(output)
    if total > 0:
        return (f"make's own summary table reports {total} tests, {passed} passed, {failed} "
                f"failed and {errored} errored")
    passed, failed, errored = results(output)
    if passed > 0:
        return (f"jtreg reports {passed} passed, {failed} failed and {errored} errored over "
                f"the test groups it finished")
    passed, failed, errored = seen(output)
    if passed + failed + errored > 0:
        return (f"jtreg had printed {passed} passed, {failed} failed and {errored} errored "
                f"per test, and finished no group")
    return "no count of any kind, so no test ran"


@boundary
def _scratch() -> Path:
    """A directory of ours, outside the clone, for this run's temporary files."""
    return Path(tempfile.mkdtemp(prefix="slop-audit-jtreg-"))


@boundary
def run_the_suite(repo: Path, where: Path, scratch: Path,
                  timeout_seconds: float) -> subprocess.CompletedProcess[str]:
    """One run of the project's own tier through its own make target.

    `OPTIONS=-xml` asks jtreg for ant/junit XML in its work directory, which is the only
    machine-readable report this repository's tests have. `JOBS` is kept below the core count
    because the panel measures one repository at a time on a machine four lanes share.

    `CONF` names the configuration to run against, which `doc/building.md` documents as the
    selector for one of several configured builds. It is never passed empty: an empty `CONF=`
    means every configuration, which the same page says, and `configuration` returns a real
    directory or a refusal."""
    jobs = max(1, (os.cpu_count() or 2) // 3)
    return jvm_coverage.run_untrusted(
        ["make", "test", f"TEST={TIER}", f"JTREG=OPTIONS=-xml;JOBS={jobs}",
         f"CONF={where.name}"],
        cwd=repo, env=_env(scratch), timeout_seconds=timeout_seconds)


# What a reader is owed about L1.19 here, written once because both indicators would
# otherwise say half of it. See the module docstring for the whole argument.
_NO_JACOCO = (
    "branch coverage was not measured, and the limit is this harness's rather than this "
    "project's. Three readings, all taken on 2026-11-13 against the JDK this build produced. "
    "JaCoCo's agent, attached through JAVA_TOOL_OPTIONS, recorded 2,920 classes over a "
    "16-test jtreg group and not one of them was a java/*, jdk/internal/* or sun/* class: "
    "what it recorded was jtreg's own agent, because the code under test here is the JDK "
    "itself and its own classes are loaded by the bootstrap loader before any agent runs. "
    "JaCoCo's reporter then refuses the built java.base module outright, with \"Can't add "
    "different class with same name: java/util/OptionalLong\". OpenJDK's own build "
    "integrates a different tool for this, JCov, through make/Coverage.gmk and configure "
    "--with-jcov, and the gap is that this harness does not supply JCov rather than anything "
    "about this project. What supplying it costs, established on 2026-11-13: configure wants "
    "a prefix holding lib/jcov.jar and lib/jcov_network_saver.jar, no prebuilt bundle of "
    "those exists to pin the way jtreg and googletest are pinned, since openjdk/jcov "
    "publishes no release assets at all, so it has to be built from source; and the "
    "measurement then means instrumenting the whole JDK image with make jcov-image and "
    "running the tier again under it. The reading is owed, and it is owed by this harness")


@boundary
def decision_space_coverage(repo: Path, timeout_seconds: float,
                            runtime_override: str | None) -> L1Result:
    """L1.19 for a make-and-jtreg repository: the suite is run and the coverage is owed.

    The suite is run anyway, because the run is what establishes that the tests execute and
    how many of them pass, and because a refusal that reports no number should still carry
    the evidence that the thing it could not measure was there to measure. `runtime_override`
    is accepted and not used: the JDK this suite runs under is the one the build produced,
    and no other JDK can run it."""
    where = configuration(repo)
    if isinstance(where, str):
        return jvm_coverage.na(f"{_NO_JACOCO}; and the suite was not run either, because "
                               f"{where}")
    scratch = _scratch()
    done = run_the_suite(repo, where, scratch, timeout_seconds)
    said = done.stdout + done.stderr
    far = how_far(said)
    mine = ours_among(said)
    # OUR OWN CLOCK FIRST, and before anything is read as a verdict. A run this harness
    # stopped never reaches make's summary table, and a row that read only that table would
    # have said "no test ran" about a tier that had run thousands.
    ours = jvm_coverage.stopped_by_us(done.returncode, timeout_seconds,
                                      f"`make test TEST={TIER}`")
    if ours is not None:
        return jvm_coverage.na(f"{ours}, and no reading was taken. {far}"
                               + (f". {mine}" if mine else "") + f". {_NO_JACOCO}")
    if not ran_tests(said):
        return jvm_coverage.na(
            f"{_NO_JACOCO}; and `make test TEST={TIER}` exited {done.returncode} with "
            f"{far}: {disclosure.tail(done.stdout, done.stderr)}")
    return jvm_coverage.na(
        f"{_NO_JACOCO}. The suite itself ran: `make test TEST={TIER}` exited "
        f"{done.returncode} and {far}, with ant/junit XML in jtreg's work directory under "
        f"{where}" + (f". {mine}" if mine else ""))


def test_determinism(repo: Path, runs: int, timeout_seconds: float,
                     runtime_override: str | None) -> L1Result:
    """L1.20 for a make-and-jtreg repository: not measurable, naming the runner.

    jtreg has no seed and no shuffle. `jtreg -help all` is 449 lines on jtreg 8.3 and the
    only ordering-adjacent option in it is `-conc:<factor>`, which sets how many tests run at
    once; that varies which test FINISHES first and not which is started, and a suite whose
    order never varies cannot be asked whether its result depends on the order.

    `runs`, `timeout_seconds` and `runtime_override` are accepted so this driver has the same
    signature as every other, and nothing is run under them: five runs of one fixed order
    would report 5/5 about a question nobody asked."""
    said = (f"this harness cannot randomize the order of jtreg {JTREG_VERSION}, which is "
            f"the runner this repository's tests are written for: jtreg takes no seed and "
            f"has no shuffle option, and its only concurrency control varies which test "
            f"finishes first rather than the order they start in. No randomized run was "
            f"made, so {runs} runs would have been {runs} runs of one order")
    where = configuration(repo)
    if isinstance(where, str):
        return jvm_coverage.na(said)
    counted, provenance = reported_tests(where)
    if counted is None:
        return jvm_coverage.na(said)
    verdict = jvm_coverage.na(f"{said}. The suite itself ran: {counted} tests were reported, "
                              f"and {provenance}")
    verdict["tests_reported"] = counted
    return verdict
