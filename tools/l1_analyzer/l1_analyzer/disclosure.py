"""The notes a result owes its reader when it did less than it looks like it did.

Two of them, and they were in two places: `_with_skipped` in indicators and `_listed_note`
in absolute_paths, which is a module about hardcoded paths and no home for a general
reporting rule. They are the same kind of sentence and they answer the same question, so
they sit together.

Both are silent when there is nothing to say, and that is the rule they share. A note on
every result is one a reader learns to skip, which is how the one that mattered would be
missed. They speak only when the thing they disclose actually happened.

This module imports nothing from the package. A disclosure that needed the analyzer to
compute it would be a measurement, and a measurement can be wrong; these only restate
numbers their caller already has.
"""

from __future__ import annotations

import re

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

# How many of a tool's last lines a refusal carries. Named rather than passed, because no
# caller has ever wanted a different number and a parameter would invent an input region
# nothing exercises.
#
# Three until 2026-11-11, and the line that mattered was the fourth: Devolutions/UniGetUI
# refused with a download URL and two blank-ish lines while "Could not find 'dotnet' host for
# the 'ARM64' architecture" sat three lines above the end.
_KEEP = 5

# A line with nothing in it to read. Every runner draws rules around its errors - vitest
# uses `⎯`, pytest `=` and `_`, jest `●` and `-` - and those rules are non-empty lines, so
# they fill the five kept below and push the reason out. Three TypeScript rows refused with
# `⎯⎯⎯⎯⎯⎯⎯ Startup Error ⎯⎯⎯⎯⎯⎯⎯⎯` and nothing else (TryGhost/Ghost, vitejs/vite,
# toeverything/AFFiNE, 2026-11-09), which names the shape of the failure and not the
# failure. A line is dropped only when it carries no letter and no digit, so the banner
# itself, which says `Startup Error`, is kept.
_NOTHING_TO_READ = re.compile(r"[A-Za-z0-9]")


def plain(text: str) -> str:
    """One string with its terminal colour codes removed.

    Every runner colours its output and eight of the nine languages publish rows carrying the
    escape sequences verbatim, so a row reads `\u001b[32m3 passed\u001b[0m`. js_trace strips
    them itself, which is one language solving a problem all nine have. `tail` below uses this,
    and any reader quoting a tool should.
    """
    return _ANSI.sub("", text or "")


def tail(stdout: str, stderr: str) -> str:
    """The last few lines a tool printed, for a refusal that names an outcome.

    A refusal that reports what happened and keeps no evidence for it is a label wearing the
    clothes of a finding, and the only way to learn anything from it is to reproduce the
    failure. 68 of the 75 C# repositories in the Paper A panel refused with "no Cobertura
    report was written ... so the suite did not build or ran no tests", which offers two
    causes and separates neither, and 34 Python rows refused with "the run was interrupted",
    which pytest returns for a KeyboardInterrupt, for `pytest.exit()` called by the target's
    own code, for a collection-time abort and for a signal from outside. Three diagnoses made
    off those strings on 2026-11-10 were all wrong.

    The LAST lines, not the first. A runner prints its banner first and its reason last, so
    the first line of a suite that ran for a minute names the platform.

    BOTH streams, read as one, stderr last. This returned the tail of stdout and looked at
    stderr only when stdout was empty, which lost the reason every time a tool chattered on
    stdout and explained itself on stderr: Cysharp/UniTask ended stdout with "A total of 1
    test files matched the specified pattern" while stderr said its test host needed a .NET 7
    runtime nobody had installed, and UniGetUI and Captura lost their reasons the same way.

    Empty when the tool printed nothing, because a refusal reading "...: " is worse than the
    refusal alone. This restates output its caller already holds and computes nothing, which
    is the rule this module keeps.
    """
    spoken: list[str] = []
    for text in (stdout, stderr):
        spoken.extend(line.strip() for line in plain(text).splitlines())
    # A rule drawn around an error is a line, and five of them is a refusal that shows the
    # reader the border and not the reason. See `_NOTHING_TO_READ`.
    kept = [line for line in spoken if _NOTHING_TO_READ.search(line)][-_KEEP:]
    # THE END of those five lines, not the start. `kept` is already the last five, and
    # slicing the join from the left then threw away the reason a tool printed last whenever
    # they were long: STranslate's row on the Windows runner read four xUnit FAIL lines cut
    # off mid-word, with no summary and nothing saying why the suite stopped. This docstring
    # argues that a runner prints its banner first and its reason last, and the code kept the
    # banner.
    return " | ".join(kept)[-400:] if kept else ""


def with_skipped(details: str, skipped: int) -> str:
    """Name the files a scan could not read, so a count over a subset is not read as a
    count over the tree."""
    return details if skipped == 0 else f"{details}; {skipped} file(s) unreadable and excluded"


def listed_note(shown: int, total: int) -> str:
    """Name a finding list that was cut, so it stops disagreeing with the count beside it.

    The count was always honest and the LIST was short, so two fields of one result said
    different things: a reader counting the findings got the cap where the value said the
    total. The only way to notice was to compare the two, which is what nobody does when
    one of them is a list they are iterating."""
    return "" if total <= shown else f"; {shown} of them listed below"


def timeout_note(seconds: float) -> str:
    """Name the time a run was given and the flag that gives it more.

    Every refusal in this package names its repair: a missing C compiler says which
    commands it looks for, a missing sanitizer says which rustup command installs it, Ruby
    with no branch data says the line to add to the spec_helper. Fifteen timeout refusals
    said only that something timed out. Not how long it was given, not that the caller
    chooses that number, not which flag raises it.

    It is the refusal an adopter is most likely to meet, because the default is three
    hundred seconds for one execution of their whole suite. It cost this repository its own
    two runtime indicators: our suite takes about five minutes, so every audit we ever ran
    reported branch coverage and determinism as not measured, and both are real numbers
    behind that sentence.

    It closes the sentence it is joined to. Every refusal it appends to ends without
    punctuation, so the note supplies the full stop and starts a new sentence rather than
    running two together.

    Seconds without a decimal point where there is nothing after it. The flag takes seconds
    and a reader types the number back, so the point is noise in a sentence about a
    stopwatch."""
    shown = f"{seconds:g}"
    return f". It was allowed {shown}s; raise it with --timeout."
