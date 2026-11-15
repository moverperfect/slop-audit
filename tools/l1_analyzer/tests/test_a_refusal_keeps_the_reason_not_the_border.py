"""The last lines a tool printed, when the tool drew a box around its error.

Every runner rules off its failures - vitest with `⎯`, pytest with `=` and `_`, jest with
`-` - and a rule is a non-empty line. Keeping the last five lines therefore kept the border
and threw the reason away: TryGhost/Ghost, vitejs/vite and toeverything/AFFiNE all refused
with `⎯⎯⎯⎯⎯⎯⎯ Startup Error ⎯⎯⎯⎯⎯⎯⎯⎯` and nothing else on 2026-11-09, which names the
shape of the failure and not the failure.
"""

from l1_analyzer import disclosure

_VITEST_STARTUP_ERROR = """RUN v4.1.11 /repo
Error: Cannot find module './dist/node/index.js'
    at packages/vite/src/node/index.ts:3:1
⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯
⎯⎯⎯⎯⎯⎯⎯ Startup Error ⎯⎯⎯⎯⎯⎯⎯⎯
⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯
"""


def test_the_reason_survives_the_rules_drawn_around_it():
    said = disclosure.tail(_VITEST_STARTUP_ERROR, "")
    assert "Cannot find module './dist/node/index.js'" in said
    # The banner carries words, so it is kept; the bare rules around it are not lines a
    # reader can learn anything from.
    assert "Startup Error" in said
    assert "⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯" not in said


def test_a_tool_that_printed_only_rules_says_nothing():
    """Empty, as it already was for a tool that printed nothing: a refusal reading "...: "
    is worse than the refusal alone."""
    assert disclosure.tail("=====\n-----\n", "") == ""


def test_both_streams_are_still_read_with_stderr_last():
    said = disclosure.tail("ran 3 files\n", "the test host needs a .NET 7 runtime\n")
    assert said == "ran 3 files | the test host needs a .NET 7 runtime"
