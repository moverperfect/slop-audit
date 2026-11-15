"""The coverage tools this harness supplies, rather than requiring of the project it audits.

L1.19 is a percentage: the share of a project's decision points that its own tests exercise.
Reading it needs branch-level tracing while the suite runs, and until 2026-11-07 this analyzer
got that tracing only from projects that already shipped a coverage plugin. Of the 61
repositories measured by then, 37 of the Java ones reported no percentage at all: 18 Maven
projects that do not declare JaCoCo and 15 Gradle projects refused by name. Nine of 12 C#
projects reported none for the same reason, their test projects not referencing
coverlet.collector. A harness that waits for a project to configure coverage measures which
teams configure coverage, which is a fact about teams and not about code.

So the tracing comes from here. Each language reader asks for the tool it needs, this module
puts it on the machine once, and the reader then drives the project's own build with it. The
registered definition asks for branch-level tracing and says nothing about where it comes
from, so supplying it is the definition being met rather than changed.

Three rules hold for every tool, and they are the reason this is one module rather than a
copy per language.

**The version is pinned.** An instrument whose version moves between repositories is not one
instrument, and a number produced by one version is not comparable with a number produced by
another. Every measured result names the version that produced it.

**The bytes are pinned too.** A digest fetched from the same server as the file proves only
that the server is self-consistent. The expected digest is written here, read once from the
publisher on a date the caller records, so a later change in the bytes fails loudly instead of
quietly measuring something else.

**A tool that cannot be fetched is this harness's fault and says so.** One failed download is
not seventy-five projects with untested code, and a reason that blames the project sends a
reader to configure something that was never missing.

**And every write here is published atomically, because this cache is shared.** One directory
per tool and version serves every language reader and every repository measured beside it, so
two measurements running at once both ask for the same tool at the same time. Until 2026-11-12
both functions below treated a write in progress as a write that had finished: `fetched`
returned the path as soon as the file existed, while another run was still inside
`write_bytes`, and `unpacked` skipped extraction as soon as the directory held one entry,
while another run was still inside `extractall`. The second run then got a truncated archive
or a directory missing the folder it wanted, and the refusal it produced named the tool or the
project rather than the race. So each write lands in a private temporary path and is renamed
into place in one step, and a reader only ever sees a finished copy. The Java lane found the
same shape in a Gradle init script on the same day, with the same cause: a shared cache and a
write nobody made atomic.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tarfile
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

from l1_analyzer.boundary import boundary

# One directory per tool and version, under the user's cache, so a second language reader
# asking for the same tool finds the first one's download instead of fetching it again.
_CACHE = Path.home() / ".cache" / "l1_analyzer"


def cache_dir(tool: str, version: str) -> Path:
    """Where one version of one tool belongs on this machine.

    The version is in the directory name rather than inside it, so a pinned version that
    changes leaves the old download alone rather than overwriting it. Two runs of two
    versions can then be compared, which is the whole reason the version is pinned."""
    return _CACHE / f"{tool}-{version}"


def _digest(payload: bytes, algorithm: str) -> str:
    """The payload's digest, written the way the publisher writes it.

    Maven Central publishes hex and NuGet publishes base64, so the caller says which it
    pinned and the comparison is made in that form rather than converted."""
    if algorithm == "sha1":
        return hashlib.sha1(payload).hexdigest()
    # sha256, because that is how openjdk/jdk publishes the boot JDK its own build needs. A
    # build of OpenJDK n needs a JDK of n-1 to compile it, which is newer than any release a
    # Linux distribution carries, and `make/conf/github-actions.conf` names the archive and
    # its sha256 for five platforms, so fetching it is reading a dependency the project
    # declares. Without this name `fetched` raises, and openjdk/jdk's install read "this
    # project declares its boot JDK with a sha256 digest and this harness cannot check one"
    # on 2026-11-13.
    if algorithm == "sha256":
        return hashlib.sha256(payload).hexdigest()
    if algorithm == "sha512-base64":
        import base64
        return base64.b64encode(hashlib.sha512(payload).digest()).decode()
    raise ValueError(f"no digest named {algorithm!r} is implemented here")


@boundary
def fetched(url: str, into: Path, expected: str, algorithm: str) -> Path | str:
    """The file at `url`, on disk at `into`, or the reason it is not.

    Returns the path straight away when the file is already there: the download happens once
    per machine, not once per repository, and 300 repositories would otherwise fetch the same
    jar 300 times.

    The digest is checked before the file is written, so a download whose bytes do not match
    leaves nothing behind for the next run to trust.

    The bytes go to a private name beside the destination and are renamed onto it, which is one
    step on this filesystem. A reader that finds the file therefore finds all of it, where
    before it could find the first few megabytes of another run's download and hand that to
    `unpacked`, which reported a bad zip."""
    if into.exists():
        return into
    try:
        with urllib.request.urlopen(url, timeout=180) as response:
            payload = response.read()
    except (OSError, urllib.error.URLError) as exc:
        return f"{url} could not be fetched ({exc})"
    got = _digest(payload, algorithm)
    if got != expected:
        return (f"{url} does not match the digest pinned for it "
                f"(got {got}, expected {expected})")
    into.parent.mkdir(parents=True, exist_ok=True)
    partial = into.with_name(f"{into.name}.{uuid.uuid4().hex}.partial")
    try:
        partial.write_bytes(payload)
        os.replace(partial, into)
    except OSError as exc:
        partial.unlink(missing_ok=True)
        return f"{url} could not be written to {into} ({exc})"
    return into


@boundary
def unpacked(archive: Path, into: Path, inside: str) -> Path | str:
    """The directory `inside` the extracted archive, or the reason it is not there.

    Returns it straight away when the destination already holds something, on the same
    once-per-machine rule as `fetched`.

    `inside` is required rather than defaulted, because every caller wants a particular
    directory out of the package and naming it here is what keeps the check in the one
    function that touches the filesystem. A caller that wants the whole tree asks for ".".

    The extraction refuses any member whose path climbs out of the destination. These archives
    come from a package registry over the network, and an archive that can write outside the
    directory it was given is the one thing an extraction must not permit, whoever published
    it."""
    wanted = into / inside
    if not wanted.is_dir():
        building = into.with_name(f"{into.name}.{uuid.uuid4().hex}.building")
        try:
            if archive.name.endswith((".tar.gz", ".tgz")):
                # A gzipped tarball, because that is how every JDK vendor publishes one for
                # Linux and macOS, and openjdk/jdk's own CI configuration names such an
                # archive as the boot JDK its build needs. `filter="data"` is tarfile's own
                # refusal of a member with an absolute path, a `..` component, a device node
                # or a link that leaves the destination, which is the check the zip arm below
                # makes by hand; it is the default from Python 3.14 and is named here so the
                # behaviour is the same on 3.12 and 3.13. Without this arm the boot JDK came
                # back as "openjdk-27_linux-x64_bin.tar.gz could not be unpacked (File is not
                # a zip file)", measured 2026-11-13.
                with tarfile.open(archive) as tarball:
                    tarball.extractall(building, filter="data")
            else:
                with zipfile.ZipFile(archive) as bundle:
                    for member in bundle.namelist():
                        target = (building / member).resolve()
                        if (building.resolve() not in target.parents
                                and target != building.resolve()):
                            return (f"{archive.name} holds a member that writes outside the "
                                    f"directory: {member}")
                    bundle.extractall(building)
            # One step, and the loser of a race keeps the winner's copy. `os.replace` of a
            # directory onto a directory that already holds files is refused by the operating
            # system, which is exactly the answer wanted: another run published first, its
            # copy came from the same pinned bytes, and this one throws its own away.
            try:
                os.replace(building, into)
            except OSError:
                shutil.rmtree(building, ignore_errors=True)
        except (OSError, tarfile.TarError, zipfile.BadZipFile) as exc:
            shutil.rmtree(building, ignore_errors=True)
            return f"{archive.name} could not be unpacked ({exc})"
    if not wanted.is_dir():
        return f"{archive.name} carries no {inside} directory"
    return wanted


@boundary
def discard(tool: str, version: str) -> None:
    """Throw away one tool's download, so the next run fetches it again.

    Nothing in a measurement run calls this. It exists so a person who suspects the cached
    copy can clear one tool by name without deleting the others, and so the tests that cover
    the fetch can start from an empty machine."""
    shutil.rmtree(cache_dir(tool, version), ignore_errors=True)
