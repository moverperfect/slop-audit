"""What a JavaScript test runner printed, read for the few facts a row can carry.

Three runners print three different things, and every pattern that reads them lives here: the
markers that say a suite ran at all, the two spellings of a failing count, and the colour codes
that have to come off a line before anything can be matched in it. A row says whether tests ran
and how many failed, and both facts come out of text somebody wrote for a terminal.

Both indicators read this output, so the patterns sit below both rather than inside one of them.
Split out of `js_trace` on 2026-11-16, when that module crossed the god-file line.
"""

from __future__ import annotations

import re

from l1_analyzer import js_targets
from l1_analyzer.harness import _first_line

# A marker that the runner actually executed its suite, so a nonzero exit is read as test
# failures rather than the runner never running (missing binary, build error, no tests).
_RAN_MARKERS = {
    "vitest": ("Test Files", "Tests "),
    "jest": ("Tests:", "Test Suites:"),
    # node's own reporters: the spec one writes `ℹ tests 5`, the TAP one `# tests 5`.
    js_targets.NODE_RUNNER: ("ℹ tests ", "# tests ", "ℹ pass ", "# pass "),
}


def _suite_ran(runner: str, output: str) -> bool:
    return any(marker in output for marker in _RAN_MARKERS[runner])


# vitest prints "Tests  2 failed" and jest prints "Tests:  2 failed". A non-zero count is a
# test that failed; a non-zero exit code with no such count is the run itself.
_FAILING_COUNT = re.compile(r"[1-9]\d*\s+failed")

# node writes `ℹ fail 2` rather than `2 failed`, so its own count needs its own spelling or
# every failing node run reads as a broken build rather than as failing tests.
_NODE_FAILING = re.compile(r"(?:ℹ|#)\s*fail\s+[1-9]")


# What a runner's own output looks like when it is reporting a failure, strongest first: its
# summary count, the line it marks a failed file with, and the error it printed.
#
# "fail" ANYWHERE IN THE LINE WAS THE TEST UNTIL 2026-11-11, and portainer's row then quoted
# `✓ should show error notification when download fails 313ms` as its evidence of a failing
# run: a PASSING test whose name contains the word. Three of its five seeds cited a line with
# a tick on it, which reads as a harness that cannot tell a pass from a failure.
_FAILURE_LINES = (_FAILING_COUNT, _NODE_FAILING, re.compile(r"^\s*(FAIL|✗|×|✖|❯|⨯)\s"),
                  re.compile(r"\b(AssertionError|TypeError|ReferenceError|SyntaxError)\b"),
                  re.compile(r"^\s*Error:"))

# The colour a runner writes around its own words. It has to come off before a line is
# measured or published: a published row carrying \u001b[32m is unreadable, and a tick in
# green is a pass whatever the escape codes around it say.
_COLOUR = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def plain(text: str) -> str:
    """The text without the escape codes a runner coloured it with."""
    return _COLOUR.sub("", text)


def _failure_summary(output: str) -> str:
    """A line that names the failure, so a nonzero run surfaces a reason a reader can act on
    rather than a bare score."""
    lines = [plain(line).rstrip() for line in output.splitlines()]
    for pattern in _FAILURE_LINES:
        for line in lines:
            if pattern.search(line):
                return line.strip()[:200]
    return plain(_first_line(output))
