"""Which JDK on this machine runs a Java build, what to do when the build refuses the one it
was handed, and what the build said when it refused.

Two subjects, and neither one is the repository being measured. The first is this host: which
JDKs it carries, which `java` a build will actually start, what a version manager has to be
told to pin one, and where the build caches live. The second is reading a build's own output
for the few lines a person can act on, which is how a step down to an older JDK gets decided
and how a refusal gets a sentence a reader can audit.

Split out of `java_trace` on 2026-11-16, when that module crossed the god-file line a second
time, at the seam `dotnet_host` took out of `csharp_trace` four days earlier: what this machine
can and cannot do belongs in one place, rather than beside the drivers that measure a project.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Literal, TypedDict

from l1_analyzer import disclosure, toolchain
from l1_analyzer.boundary import boundary
from l1_analyzer.harness import L1Result, _na, _run_untrusted, resolve_via_shim
from l1_analyzer.java_build import JavaBuilds, _builds


@boundary
def _pin_jdk(repo: Path, timeout_seconds: float) -> tuple[dict[str, str], str]:
    """(env, provenance): pin the JDK via a version manager (jenv/asdf/mise which java) when
    one resolves it for this repo, setting JAVA_HOME so Maven uses it rather than letting a
    homebrew java ahead of the shim on PATH silently win. Empty env and no provenance suffix
    when none resolves (the ambient java is used)."""
    java_path, note = resolve_via_shim(repo, "java", timeout_seconds)
    if java_path is None:
        return {}, ""
    bindir = Path(java_path).parent
    return {"JAVA_HOME": str(bindir.parent),
            "PATH": str(bindir) + os.pathsep + os.environ.get("PATH", "")}, f", {note}"


# Where Gradle keeps what it downloads, as the launching environment named it.
#
# `l1_analyzer.environment` hands a child GOCACHE, GOMODCACHE, CARGO_HOME, NUGET_PACKAGES,
# GEM_HOME and MAVEN_OPTS for exactly this reason, and has no entry for Gradle's. So a Gradle
# build this harness starts ignored GRADLE_USER_HOME and wrote to $HOME/.gradle instead. On
# the research host on 2026-11-11 that was 17 GB on a root filesystem at 92 per cent, while
# the volume the run had been told to use had 155 GB free; a full root filesystem stops the
# machine and not just the run. Maven's downloads landed where they were told because
# MAVEN_OPTS is on the list.
#
# Handed over here as the caller's deliberate word, which is what `child_environment` says
# `extra` is for, until the name sits on the allowlist beside the five above. The value is
# read from this process's environment and never invented: a harness that wrote a cache path
# of its own would move another project's downloads.
_CACHES = ("GRADLE_USER_HOME",)


def _caches() -> dict[str, str]:
    """The cache locations this machine named, or nothing when it named none."""
    return {name: os.environ[name] for name in _CACHES if name in os.environ}


def java_program(env: dict[str, str]) -> str:
    """The `java` the BUILD will run under, which is not always the one on PATH.

    Both `mvn` and `gradlew` prefer $JAVA_HOME/bin/java and fall back to PATH, so a caller
    that sets JAVA_HOME for one repository and leaves PATH alone gets a build on one JDK and,
    until 2026-11-11, a result naming another. Measured that day on alibaba/Sentinel with
    JAVA_HOME pointing at 17 and java 21 first on PATH: Maven built under 17 and the details
    line said "ran under openjdk version 21.0.13". The panel driver pins a JDK per repository
    exactly that way, so every Java row it produced could name the wrong runtime.

    The variable is read from the environment handed to the run, then from this process's own,
    because `child_environment` passes JAVA_HOME through to the child and the child therefore
    sees ours when the caller named none."""
    home = env.get("JAVA_HOME") or os.environ.get("JAVA_HOME")
    return (Path(home) / "bin" / "java").as_posix() if home else "java"


def jdk_in_use(repo: Path, timeout_seconds: float, env: dict[str, str]) -> str:
    """The JDK that runs the build, named so every measured result says which runtime measured
    it. `java -version` prints to stderr, so read it from there."""
    probe = _run_untrusted([java_program(env), "-version"], cwd=repo, env=env,
                           timeout_seconds=min(timeout_seconds, 30))
    return toolchain.named(probe.stderr, probe.returncode, unknown="an unknown JDK")


class JavaTools(TypedDict):
    """A resolved Java toolchain: the builds to run, the environment that pins the JDK,
    and the JDK's name with its provenance for the details line.

    The builds are plural because a repository is not always one project; see
    `java_build._builds`. The JDK is one, resolved at the first build's folder, because a
    version manager answers per directory and a repository's own projects sit side by side
    under one answer."""
    found: JavaBuilds
    env: dict[str, str]
    jdk: str


class Refused(TypedDict):
    """No toolchain, and the result the indicator returns instead."""
    ok: Literal[False]
    refusal: L1Result


class Resolved(TypedDict):
    """A toolchain, and nothing to refuse."""
    ok: Literal[True]
    tools: JavaTools


def java_toolchain(repo: Path, timeout_seconds: float) -> Refused | Resolved:
    """Either a refusal or a usable toolchain, never a half-resolved one.

    It returned the pair `(refusal, tools)` with this docstring promising exactly one of
    them was None. The type permitted (None, None) and (a refusal, a toolchain) equally, and
    nothing enforced the promise. Both indicators then indexed `tools` on the line after the
    refusal check, so the promise was the only thing between them and a stack trace.

    Tagged instead. `ok` says which case it is, the other half is absent rather than None,
    and reading it is a KeyError at the line that read it.

    Both L1.19 and L1.20 carried these six lines. Two copies is two sets of preconditions
    that can drift: one indicator could learn a new one and the other keep running without
    it, and the panel would then report n/a for coverage and a number for determinism on a
    repo where neither could be measured."""
    found = _builds(repo)
    if isinstance(found, str):
        return {"ok": False, "refusal": _na(found)}
    # Asked where the build runs rather than at the repository root, because a version
    # manager answers per directory and the file it answers from sits beside the build.
    first = found["builds"][0]["root"]
    env, prov = _pin_jdk(first, timeout_seconds)
    return {"ok": True,
            "tools": {"found": found, "env": {**_caches(), **env},
                      "jdk": jdk_in_use(first, timeout_seconds, env) + prov}}


# What a Java build prints after it has already said what went wrong. Maven ends every failed
# build with four lines of advice and a resume hint, and Gradle with a scan advertisement and a
# timing, so the last lines of either are the lines that carry no information. They were the
# lines every refusal quoted: xuxueli/xxl-job's read "[ERROR] After correcting the problems,
# you can resume the build with the command | [ERROR] mvn <args> -rf :xxl-job-core", where the
# cause, eight lines higher, was a JUnit 6.0.3/6.1.3 version conflict that stops Surefire
# forking at all.
_ADVICE = ("After correcting the problems", "resume the build with the command", "-rf :",
           "[Help 1]", "To see the full stack trace", "Re-run Maven using",
           "For more information about the errors", "Run with --scan", "Get more help at",
           "BUILD FAILED in", "BUILD SUCCESSFUL in", "Deprecated Gradle features",
           "https://docs.gradle.org")
# What a line looks like when it does carry the diagnosis.
_DIAGNOSIS = ("ERROR", "error:", "What went wrong", "Caused by", "FAILURE", "FAILED",
              "Exception", "Cannot", "cannot find")
# Maven prints bare `[ERROR]` lines as spacing around the real ones. They match the words
# above and say nothing, so a line also has to carry a word of its own.
_A_WORD = re.compile(r"[A-Za-z]{3}")
# A line from the project's OWN logging rather than from the build tool. alibaba/canal's suite
# prints Spring's DEBUG log, and one of those lines carries `testException = [null]`, which
# matches the word `Exception` above. So the refusal for a project whose tests wrote no report
# quoted a Spring context dump as the reason, measured 2026-11-11. A log line at DEBUG or
# TRACE is never a build tool's diagnosis.
_CHATTER = ("DEBUG", "TRACE")
# Gradle's own heading over the cause, which is where Gradle puts it.
_WENT_WRONG = "What went wrong"


def build_said(stdout: str, stderr: str) -> str:
    """What the build said that a reader can act on: its first three lines of diagnosis, or
    its last lines when it printed no diagnosis this reader recognises.

    First rather than last, which is the opposite of the shared reader and the reason this one
    exists. Maven and Gradle both print the cause and then bury it under advice, so the tail of
    a failed Java build is always the same sentences about resuming it.

    Gradle is read by position and Maven by content, because that is how each one writes. A
    Gradle failure puts its cause under a `* What went wrong:` heading and nothing else there,
    and the cause itself can be a sentence with no error word in it at all: bumptech/glide's
    is "SDK location not found. Define a valid SDK location with an ANDROID_HOME environment
    variable", which no keyword would have caught. Maven labels every line it means `[ERROR]`
    and has no heading.

    Every line goes through `disclosure.tail` rather than being cleaned here, so the colour
    codes come off and the length is capped in the one place that owns those rules."""
    for text in (stdout, stderr):
        lines = [disclosure.tail(line, "") for line in (text or "").splitlines()]
        chosen = _under_the_heading(lines) or _labelled(lines)
        if chosen:
            return disclosure.tail("\n".join(chosen), "")
    return disclosure.tail(stdout, stderr)


def _under_the_heading(lines: list[str]) -> list[str]:
    """The lines Gradle writes under `* What went wrong:`, up to three, stopping at the blank
    line or the next `*` heading that ends the section. Empty when there is no such heading."""
    for index, line in enumerate(lines):
        if _WENT_WRONG not in line:
            continue
        said = []
        for following in lines[index + 1:]:
            if not following or following.startswith("* "):
                break
            said.append(following)
            if len(said) == 3:
                break
        return said
    return []


def _labelled(lines: list[str]) -> list[str]:
    """The first three lines Maven labelled as an error and that carry a word of their own."""
    said = []
    for line in lines:
        if not any(word in line for word in _DIAGNOSIS):
            continue
        if any(word in line for word in _ADVICE + _CHATTER):
            continue
        if not _A_WORD.search(line.replace("ERROR", "")):
            continue
        said.append(line)
        if len(said) == 3:
            break
    return said


# What a build tool says when it cannot read the class files of the JDK it was handed. Gradle
# compiles our init script with its own bundled Groovy, and a Groovy older than the JDK answers
# this and then runs no test at all.
_TOO_NEW = "Unsupported class file major version"


def with_jdk(env: dict[str, str], home: str) -> dict[str, str]:
    """The same environment pointed at another JDK, its bin first so a wrapper finds it."""
    return {**env, "JAVA_HOME": home,
            "PATH": f"{home}/bin" + os.pathsep + env.get("PATH", os.environ.get("PATH", ""))}


def _refused_this_jdk(said: str) -> str:
    """Why a build could not run under the JDK it was handed, or empty for any other outcome.

    realm/realm-java, measured 2026-11-12: five of its seven separate Gradle builds answered
    "Could not open init generic class cache ... Unsupported class file major version 65" under
    JDK 21 and ran no test at all, while two of them compiled and ran under that same 21. The
    JDK belongs to the build and this harness was choosing one for the repository."""
    return (f"its build tool cannot read the class files of that JDK ({_TOO_NEW})"
            if _TOO_NEW in said else "")


def _stepped_down(root: Path, major: int, refused: str) -> str:
    """The row's sentence for a build measured under an older JDK than the rest."""
    return (f"{root.name} was measured under JDK {major}, because under the JDK this "
            f"repository was given {refused}")


def run_under_a_jdk_it_accepts(command: list[str], root: Path, env: dict[str, str],
                                extra: dict[str, str], timeout_seconds: float
                                ) -> tuple[subprocess.CompletedProcess[str],
                                           dict[str, str], str]:
    """One build's command, under the newest JDK whose class files its build tool can read.

    Hands back the process, the environment that produced it, and a note for the row that is
    empty when the first JDK worked.

    PER BUILD AND NOT PER REPOSITORY, which is the whole of it. realm/realm-java's two builds
    that run under JDK 21 keep it while the five that cannot step back, and a repository-wide
    retry would have moved all seven: it would have fixed the five and could have broken the
    two. The install already finds a working JDK for each build and keeps one of them.

    Reactive rather than a probe, for the reason the dex2jar probe teaches: learning this needs
    the build tool run, which is what the measurement does anyway, and it costs nothing on a
    build whose first JDK works."""
    run = _run_untrusted(command, cwd=root, env={**env, **extra},
                         timeout_seconds=timeout_seconds)
    refused = _refused_this_jdk(build_said(run.stdout, run.stderr))
    if not refused:
        return run, env, ""
    for major, home in older_jdks(env):
        under = with_jdk(env, home)
        again = _run_untrusted(command, cwd=root, env={**under, **extra},
                               timeout_seconds=timeout_seconds)
        if not _refused_this_jdk(build_said(again.stdout, again.stderr)):
            return again, under, _stepped_down(root, major, refused)
    return run, env, ""


# Every other JDK this machine carries, by the name the driver exports for it.
# `run_panel.other_jdk_homes` sets JAVA_8_HOME, JAVA_17_HOME and the rest from the JDKs it
# found, and `environment.PASSED_THROUGH` carries those names into this process, so the list
# is already here and nothing has to glob for it a second time.
_OTHER_JDK = re.compile(r"^JAVA_(\d+)_HOME$")


@boundary
def older_jdks(env: dict[str, str]) -> list[tuple[int, str]]:
    """The JDKs on this machine older than the one in use, newest first.

    OLDER and not merely other. The driver tries the newest runtime a project's declared
    release permits and stops at the first that COMPILES, so a suite that then fails to
    execute wants something older rather than newer. nostra13/Android-Universal-Image-Loader
    compiled under 11 and its tests only run under 8.

    Read from this process's environment rather than from a glob, so the list of JDKs has one
    owner. Empty when the environment names none, which is every machine that has not been
    told about more than one."""
    home = env.get("JAVA_HOME") or os.environ.get("JAVA_HOME") or ""
    using = next((int(part) for part in re.findall(r"(\d+)", Path(home).name)
                  if 6 <= int(part) <= 30), None)
    found: list[tuple[int, str]] = []
    for name, where in os.environ.items():
        match = _OTHER_JDK.match(name)
        if match and Path(where, "bin", "java").is_file():
            major = int(match.group(1))
            if using is None or major < using:
                found.append((major, where))
    return sorted(found, reverse=True)
