"""Every measure the panel publishes answers to a row in the spec, or it is written down here.

What Layer 1 measures has two owners: the catalog in `spec/03-layer1-indicators.md`, which
carries twenty rows, and `panel.Panel`, which declares the thirty keys the tool publishes.
This file is the referee. Without it, adding a measure costs one edit in the tool and none
in the spec, so the spec can only fall behind, and a reader holding a panel beside the spec
meets numbers that cannot be looked up.

`test_the_panel_says_which_rows_it_holds` checks the tool against itself: every code the
producer emits is a key the declaration names. This file checks the tool against the
normative document, which is the other half.

The list below is a ratchet rather than a bar. A bar demanding zero fails the suite until
every outstanding methodology ruling lands, and a suite that fails for a reason nobody can
fix today gets switched off. So the unregistered keys are named here with what each one is
owed, anything new fails immediately, and the list may shrink but never grow.
"""

import pathlib
import re
import typing

import pytest
from l1_analyzer.boundary import boundary
from l1_analyzer.panel import Panel

SPEC = pathlib.Path(__file__).resolve().parents[3] / "spec" / "03-layer1-indicators.md"

def rows_in(spec_text: str) -> frozenset[str]:
    """The row labels the catalog carries, read out of the catalog's own markup.

    Restating the twenty labels here would make this file a third owner of the fact it
    exists to referee.
    """
    return frozenset(re.findall(r"<td>(L1\.[0-9]+[a-z]?)</td>", spec_text))


def reported_beside_in(spec_text: str) -> frozenset[str]:
    """The keys Section 3.6 registers, which are published but are not indicators.

    Read out of the first column of that section's table, so the specification stays the
    one owner. A list spelled here instead would be the second owner this file exists to
    catch.
    """
    heading = "### 3.6 What the panel reports beside the twenty indicators"
    if heading not in spec_text:
        return frozenset()
    section = spec_text.split(heading, 1)[1]
    keys = frozenset(re.findall(r"^\| `([A-Za-z0-9_.]+)` \|", section, re.MULTILINE))
    # `race`, `proofs` and `lang` are prose in that section rather than table rows, because
    # they are not measures. They are still published, so they are still registered.
    prose = frozenset(re.findall(r"`(race|proofs|lang)`", section))
    return keys | prose


@boundary
def catalog_text() -> str:
    """The one read, and the only function here that touches the disk.

    A missing catalog raises rather than returning an empty string, so the comparisons
    below cannot pass by measuring nothing. That silent pass is the failure this instrument
    reports in other people's suites.
    """
    return SPEC.read_text()


@pytest.fixture(scope="module")
def registered() -> frozenset[str]:
    """Everything the specification accounts for: the catalog rows and Section 3.6's keys.

    Both halves are asserted non-empty before anything is compared against them. A
    comparison against an empty set passes while proving nothing, which is the failure this
    instrument reports in other people's suites.
    """
    text = catalog_text()
    rows, beside = rows_in(text), reported_beside_in(text)
    assert len(rows) == 20, (
        f"read {len(rows)} rows from the catalog; the row markup changed and this check "
        "is now measuring the wrong thing")
    assert beside, (
        "Section 3.6 registered nothing; its heading or its table changed and this check "
        "is now measuring the wrong thing")
    return rows | beside


def _panel_keys() -> frozenset[str]:
    return frozenset(typing.get_type_hints(Panel))


def test_two_rows_are_read_out_of_ordinary_catalog_markup():
    """The reader that decides what counts as a catalog row, against text rather than
    against the file."""
    assert rows_in("<td>L1.7</td> prose <td>L1.18b</td>") == frozenset({"L1.7", "L1.18b"})


def test_the_keys_beside_the_indicators_are_read_out_of_their_own_section():
    """The other reader. It takes the first column of Section 3.6's table, and the three
    rows that section names in prose because they are not measures."""
    text = catalog_text()
    beside = reported_beside_in(text)
    assert "path_cover" in beside
    assert "coverage_proofs" in beside
    assert {"race", "proofs", "lang"} <= beside
    assert "L1.1" not in beside


def test_every_measure_the_panel_publishes_is_accounted_for(registered):
    """The check this file exists for. A key the specification does not account for is a
    number a reader cannot look up, and it fails here rather than reaching a client's
    report."""
    unregistered = _panel_keys() - registered
    assert unregistered == frozenset(), (
        "the panel publishes these and spec/03-layer1-indicators.md accounts for none of "
        f"them: {sorted(unregistered)}. Give each one a catalog row in Section 3.2, or a "
        "row in Section 3.6 saying what it measures and whether it bands.")


def test_the_specification_claims_nothing_the_panel_does_not_publish(registered):
    """The other direction. A measure the specification describes and the tool does not
    publish is a promise to a reader that no run can keep."""
    unpublished = reported_beside_in(catalog_text()) - _panel_keys()
    assert unpublished == frozenset(), (
        "Section 3.6 describes these and the panel publishes none of them: "
        f"{sorted(unpublished)}. Either the tool dropped a measure, or the section names "
        "one it never had.")


def test_the_two_halves_do_not_overlap():
    """A key in both places has two owners again, which is the defect this file reports."""
    text = catalog_text()
    both = rows_in(text) & reported_beside_in(text)
    assert both == frozenset(), (
        f"these are registered twice, as a catalog row and again in Section 3.6: "
        f"{sorted(both)}. One of the two has to go.")
