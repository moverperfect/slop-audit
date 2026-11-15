"""Which of L1.19's two readings a row publishes, and what it may not put in the share field.

videojs/video.js recorded L1.19 as 10242 on 2026-11-12 and react-hook-form as 1043. Neither
is a percentage: both are counts of decision points, from rows whose own prose said "coverage
not measured". The fallback returned the static enumeration unchanged, including its value,
and run_panel reads L1.19 by one rule it states plainly, that a value means a publishable
number. react-hook-form was recorded RAN because 1043.0 is a number.

Every test here hands both readings in. The first version patched `_compute_decision_space`
and `_runtime_coverage` inside the module, which this package has a test against, for the
right reason: something the code reaches for should be handed in. That refusal is what
produced `published_l19`.
"""

from l1_analyzer import indicators
from l1_analyzer.pytest_trace import L1Result

# The two readings, as the enumerator and a runtime harness really return them.
_ENUMERATED: L1Result = {
    "value": 10242, "band": "n/a",
    "details": "10242 finite decision points enumerated across 2568 files; the share a test "
               "exercises is a different number and needs a test-execution trace"}
_REFUSED: L1Result = {
    "value": "n/a", "band": "n/a",
    "details": "no coverage tool supplied: vitest is not installed in repo/node_modules"}
_MEASURED: L1Result = {
    "value": 77.6, "band": "Not Healthy",
    "details": "7102/9150 decision branches exercised by tests"}


def test_a_refused_coverage_run_publishes_no_number():
    got = indicators.published_l19(_ENUMERATED, _REFUSED)
    assert got["value"] == "n/a", got
    assert "10242 finite decision points" in got["details"]
    assert "coverage not measured: no coverage tool supplied" in got["details"]


def test_the_count_keeps_a_field_named_for_what_it_is():
    """A reader that wants the enumeration has somewhere real to read it, which is where
    run_panel now takes `l1_19_decision_points` from. It read the share's field for a count
    until this fix: wrong before it, and the refusal marker after."""
    got = indicators.published_l19(_ENUMERATED, _REFUSED)
    assert got["decision_points"] == 10242


def test_a_measured_run_publishes_its_share_untouched():
    assert indicators.published_l19(_ENUMERATED, _MEASURED) == _MEASURED


def test_a_withheld_band_over_a_real_number_still_publishes_it():
    """Withholding a band qualifies a number and never deletes it. apple/pkl's row went from
    73.8 per cent to the static count of 5727 when this was keyed on the band instead."""
    partial: L1Result = {"value": 73.8, "band": "n/a",
                         "details": "16271/22058 decision branches exercised by tests; no "
                                    "band, because part of the suite never ran"}
    assert indicators.published_l19(_ENUMERATED, partial) == partial


def test_the_enumeration_handed_in_is_not_modified():
    """The caller's reading is a value, not a buffer to write through. This returned the very
    dict it was given until the extraction, so a second reader of `static` would have seen
    the refusal appended to it."""
    before = dict(_ENUMERATED)
    indicators.published_l19(_ENUMERATED, _REFUSED)
    assert _ENUMERATED == before
