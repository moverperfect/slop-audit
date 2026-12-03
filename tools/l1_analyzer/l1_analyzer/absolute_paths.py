"""Additive check: hardcoded machine-specific absolute paths in source.

An absolute path baked into source couples the code to one machine's filesystem. It breaks
on every other checkout, and it leaks the author's home directory, user name, or a
throwaway scratch location into a committed artifact. Both are hidden state, which is the
thing the slop audit exists to surface.

This flags the machine-specific roots, not every string that starts with `/`. An HTTP route
(`/api/users`), an XPath, or a JSON pointer starts with `/` and is not a filesystem path, so
none of those match. The flagged roots are home and user directories, temp and scratch
locations, and Windows drive-letter paths, which have no honest place hardcoded in committed
source.

Additive and gated with the other refinements, so a frozen or pre-registered run
(classify_state_bounds=False) never sees it. It is not an L1 indicator and it changes no L1
number.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TypedDict

from l1_analyzer import incomplete
from l1_analyzer.disclosure import listed_note
from l1_analyzer.pytest_trace import L1Result
from l1_analyzer.scope import PRODUCTION

# Roots that identify one machine: a home or user directory, a temp or scratch location, a
# mount point. An API route almost never begins with one of these; `/media/` is the exception
# the web makes, and _FILE_AT_THE_MEDIA_ROOT says how much of it can be told apart.
_UNIX_ROOTS = (
    r"/home/", r"/Users/", r"/root/", r"/tmp/", r"/private/(?:tmp|var)/",
    r"/var/folders/", r"/mnt/", r"/media/", r"/opt/",
)
# The lookbehind stops a root that continues a hostname (inside an http URL) from matching,
# while a quoted or bare home-directory path still does. The Windows arm matches a
# drive-letter path. A path ends at whitespace or a closing quote/paren.
#
# Both arms require the root to be followed by something. A bare root identifies no machine;
# it names a convention, and the only source that carries bare roots is a tool that lists
# them, this module included. One trailing character is enough on the unix arm, because a
# home root plus a single character already names one machine's path.
#
# The Windows arm requires TWO characters after the drive backslash, which is what separates
# a drive path from an escape sequence. A single letter, a colon and a one-character escape
# is a string escape in every language, not a drive. That false positive fired 21 times on
# this repo's own tests before the rule was tightened, and two characters still keeps every
# real drive path, down to a four-character directory at the drive root.
#
# The worked examples live in tests/test_absolute_paths.py, not here. A comment in production
# code that exhibits a machine path is itself a finding, which is how this module came to
# report on its own documentation.
_ABSOLUTE = re.compile(
    r"(?<![A-Za-z0-9._/-])(?:" + "|".join(_UNIX_ROOTS) + r")[^\s\"'`)\]]+"
    r"|(?<![A-Za-z0-9])[A-Za-z]:\\[^\s\"'`)\]]{2,}"
)

_CODE_EXTS = frozenset({".py", ".rs", ".c", ".h", ".cpp", ".hpp", ".js", ".jsx", ".mjs",
                        ".cjs", ".ts", ".tsx", ".java", ".cs", ".rb", ".go", ".sh"})
_CAP = 50


# A path written with its middle cut out. `/Users/.../tools/x/y.py` names no machine: the
# elision is where the user name would be, and that is the part a hardcoded path leaks.
# Nothing can open it either, so it breaks on no checkout.
#
# This is NOT an exemption for prose. A comment carrying a REAL home path is still a finding,
# and the note above says why: it leaks the author's user name into a committed artifact
# whether or not the program reads the line. Only the elision is excused, and only because
# somebody removed the machine from it by hand.
_ELIDED = re.compile(r"/\.{3,}/|\\\.{3,}\\")

# A FILE directly under `/media`, which is where the web keeps uploaded images and where no
# machine keeps a file. The filesystem standard has `/media` hold one directory per mounted
# volume, so `/media/img1.jpg` is inside no volume: an Astro site's one finding on 2026-11-12
# was a mock article's `url: '/media/img1.jpg'`. Only this shape. `/media/images/hero.jpg` and
# `/media/usb/report.csv` look alike and one of them is a mounted disk, so both stay flagged,
# and so does a bare `/media/backup`, which is a volume. `/mnt` gets no such allowance: it is a
# mount point itself, so a file directly under it is a file on a mounted disk.
_FILE_AT_THE_MEDIA_ROOT = re.compile(r"^/media/[^/]+\.[A-Za-z0-9]{1,5}$")


class Site(TypedDict):
    """One hardcoded machine-specific path, and where it is written."""
    file: str
    line: int
    path: str


class Scan(L1Result, total=False):
    """What this scan returns: an indicator result, and the sites behind the count.

    Not `dict[str, object]`, the least precise mapping the language has, which would let
    the panel carry this as an ordinary indicator row while it holds two fields more. `verdict`
    is the word a card prints; `findings` is what a reader follows to fix them.

    The two are absent, not empty, on a refusal. A scan that ran and found nothing carries
    an empty list; a scan that refused to run carries no list at all, and a reader must be
    able to tell those apart. The refusal is built by the package's single handler for a
    measure that declines, which knows a value, a band and a reason and nothing else."""

    verdict: str
    findings: list[Site]



def _matches(text: str) -> list[tuple[int, str]]:
    """(1-based line, matched path) for every machine-specific absolute path in a file."""
    out: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        out.extend((lineno, m.group(0)) for m in _ABSOLUTE.finditer(line)
                   if not _ELIDED.search(m.group(0))
                   and not _FILE_AT_THE_MEDIA_ROOT.match(m.group(0)))
    return out


def scan(repo: Path, lang: str) -> Scan:
    """Flag hardcoded machine-specific absolute paths across the repo's source. Returns
    {verdict, value, band, details, findings}. `lang` is accepted for a uniform additive
    signature; the check is language-agnostic (a leaked home path is the same smell in any
    language). Healthy at zero, Slop otherwise: a hardcoded machine path is never correct."""
    from l1_analyzer.indicators import _read_text_files

    # The production scope, declared once in scope.SCOPES beside the other indicators that
    # measure under it. A test that proves a path detector fires has to contain the path it
    # detects, so scanning the test tree measures the fixtures, not the code. This repo's
    # own tests carried 24 of the 57 findings on the run that prompted the scope fix.
    files, _skipped = _read_text_files(repo, _CODE_EXTS, scope=PRODUCTION)
    # A count of zero over zero files read is not a clean bill, it is no reading at all, and
    # this module returned "no hardcoded machine-specific absolute paths" for both. vacuity.py
    # had already named this module as an instance; secret_scan and thread_surface were
    # repaired at the time and this one was missed.
    if not files:
        raise incomplete.refuse(
            "absolute-path scan",
            f"no production file carried a scanned extension, so nothing was searched ({sorted(_CODE_EXTS)})")
    findings: list[Site] = [
        {"file": path.relative_to(repo).as_posix() if repo in path.parents else path.as_posix(),
         "line": lineno, "path": matched}
        for path, text in files
        for lineno, matched in _matches(text)
    ]
    count = len(findings)
    files_hit = len({f["file"] for f in findings})
    band = "Healthy" if count == 0 else "Slop"
    details = ("no hardcoded machine-specific absolute paths"
               if count == 0
               else f"{count} hardcoded machine-specific absolute path(s) across {files_hit} file(s)"
                    + listed_note(_CAP, count))
    return {
        "verdict": "clean" if count == 0 else "flagged",
        "value": count,
        "band": band,
        "details": details,
        "findings": findings[:_CAP],
    }
