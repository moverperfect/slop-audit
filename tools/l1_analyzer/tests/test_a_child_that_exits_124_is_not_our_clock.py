"""124 means this harness stopped the run, and nothing else may claim it.

The whole instrument reads that one integer to decide whether a reading is missing because of
a limit of ours, and `jvm_coverage.stopped_by_us` states why it matters: a limit of ours is
never an answer about the project. 124 is also GNU `timeout`'s exit status, so a project whose
own test script wraps anything in `timeout` returns 124 on its own account.

Until 2026-12-02 the two were the same number. angular/angular's row read "test suite timed out
before coverage could be measured. It was allowed 3600s" with a verdict of WE STOPPED IT, over a
whole measurement that took 1284 seconds, so no clock of ours had run out. That moved a finding
out of the project's column and into ours, in the one direction that flatters the instrument.

Three runs prove the separation, and every one of them runs a real process, because the thing
under test is which exit status reaches the caller. The clock is not waited out: the timeout is
set below the child's own sleep, so the slow case takes a fraction of a second.
"""

import subprocess
import sys
from pathlib import Path

from l1_analyzer.harness import CHILD_CHOSE_OUR_CODE, WE_STOPPED_IT, _run_untrusted


def _ran(snippet: str, timeout_seconds: float) -> subprocess.CompletedProcess[str]:
    """A real child of this harness. Python rather than `/bin/sh`, because Windows pytest
    is a required check and has no `/bin/sh`."""
    return _run_untrusted([sys.executable, "-c", snippet], Path("."), {}, timeout_seconds)


def probe_a_child_that_exits_124_is_not_our_clock() -> list[str]:
    bad: list[str] = []

    ours = _ran("import time; time.sleep(30)", 0.5)
    if ours.returncode != WE_STOPPED_IT:
        bad.append(
            f"a run this harness stopped at its own bound returned {ours.returncode}, and the "
            f"instrument reads {WE_STOPPED_IT} to mean exactly that; 36 places decide whether a "
            f"reading is missing because of us by asking that question"
        )
    if "timed out" not in (ours.stderr or ""):
        bad.append(
            "a run this harness stopped left no trace of it in the evidence, so a reader has "
            "only the exit status and no sentence"
        )

    forged = _ran(f"raise SystemExit({WE_STOPPED_IT})", 30.0)
    if forged.returncode == WE_STOPPED_IT:
        bad.append(
            f"a child that exited {WE_STOPPED_IT} of its own accord was handed back as "
            f"{WE_STOPPED_IT}, which every reader takes to mean this harness stopped the run; "
            f"that is the angular/angular row, which claimed a 3600 second bound ran out inside "
            f"a 1284 second measurement"
        )
    if forged.returncode != CHILD_CHOSE_OUR_CODE:
        bad.append(
            f"a child that exited {WE_STOPPED_IT} of its own accord was handed back as "
            f"{forged.returncode!r}; it has to be {CHILD_CHOSE_OUR_CODE}, which is outside the "
            f"0 to 255 a process can exit with, so nothing can forge it"
        )
    if str(WE_STOPPED_IT) not in (forged.stderr or ""):
        bad.append(
            f"the evidence for a forged code does not say the child exited {WE_STOPPED_IT} "
            f"itself, so the unfamiliar number in the row is unexplained by the row"
        )

    for code in (0, 1, 2, 5, 123, 125):
        plain = _ran(f"raise SystemExit({code})", 30.0)
        if plain.returncode != code:
            bad.append(
                f"a child that exited {code} was handed back as {plain.returncode}; every "
                f"status but the one this harness reserves passes through unchanged"
            )
    return bad


def test_a_child_that_exits_124_is_not_our_clock() -> None:
    assert probe_a_child_that_exits_124_is_not_our_clock() == []
