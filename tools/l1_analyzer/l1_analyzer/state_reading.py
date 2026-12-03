"""What a reading of a repository's state looks like when it comes back.

Three records, split out of the reader that produces them when that file crossed a thousand
lines and this tool's own god-file rule failed the commit. They are the shapes a caller
holds rather than the walk that fills them, and the card reads eight of their fields.

Every one of those reads was an assumption until these were written down: the reading was
handed over as a mapping of anything to anything, so nothing could say whether the findings
were a list or the counts a table.
"""

from typing import TYPE_CHECKING, NotRequired, TypedDict

from l1_analyzer.scope import BucketedPaths
from l1_analyzer.state_census import Census
from l1_analyzer.state_partition import CaseSummary, Discriminator, Silence
from l1_analyzer.state_sites import Site

if TYPE_CHECKING:
    from l1_analyzer.state_bounds import Finding


class StateReading(TypedDict):
    """L1.18b's whole reading of a repository's state.

    Written out because the card reads eight of these fields and every read was an
    assumption: the result was handed over as a mapping of anything to anything, so nothing
    could say whether `findings` was a list or `counts` a table."""

    # The word a card prints beside the number. Written on every reading and named nowhere,
    # the field the card reads first is the field nothing describes.
    verdict: str
    value: float | int | str
    band: str
    counts: dict[str, int]
    coverage: object
    # A number when the meter ran, and ABSENT when it did not. Declared a number while the
    # refusal writes the string "n/a" into it, the one field that says whether this reading
    # happened at all holds two types and the reader has to ask which it got. The
    # reader's own docstring said so: "may be absent or n/a, which is a fact about the data
    # rather than about the contract." It is a fact about the contract, and this is it.
    resolvable_fraction: NotRequired[float]
    silence: Silence
    partition: dict[str, object]
    census: Census
    findings: list["Finding"]
    # The scope module's own record, not a second copy of it. This file declared the
    # same two fields under another name, and the copy typed each scoped-out path as a
    # mapping of strings to strings where the original names its two fields.
    bucketed: BucketedPaths
    # What exhaustive coverage of this repository would cost, function by function. It is a
    # separate field from `partition` because `partition` is per state and this is per
    # function: two states deciding inside one function multiply, and the product is what a
    # reader asking how many tests it would take is asking for.
    cases: CaseSummary
    details: str


class StateRead(TypedDict):
    """One piece of state: the finding, and the splits it imposes on each function reading it.

    Two records rather than one field on the other, because a finding is one state and a
    split is one state in one function. Returning them together is what lets the splits be
    read while the per-reference reaches still exist."""
    finding: "Finding"
    discriminators: list[Discriminator]


class FileRead(TypedDict):
    """What the classifier made of one file, and what it walked to get there.

    `visited` and `judged` are the two halves the old coverage number could not separate.
    `visited` is every declaration the enumerators reached, admitted or declined; `judged` is
    the subset that yielded a state key which then reached a verdict. A declaration in neither
    is one nothing looked at, and only that is a gap in the reading.

    They are sets of census-vocabulary sites, not counts, because the comparison happens
    against the census's own per-file site set and a count cannot be intersected."""
    findings: list["Finding"]
    # The splits every state in this file imposes, each attributed to the function reading
    # it. Collected per file for the same reason `visited` is: only the walk that built them
    # knows where it went.
    discriminators: list[Discriminator]
    visited: set[Site]
    judged: set[Site]
