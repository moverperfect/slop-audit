"""The published grade computation: the single A-F grade, the verifiability verdict
(CAN / COARSE / CANNOT), the finitely-testable share, and the basis that can withhold all
three. One source, read by the CLI and by the site through card.py.

This module renders nothing. It held two renderers and the model that fed them until
2026-08-15, when they were deleted: neither had a production caller, card.py has always been
the one that ships, and three tests were asserting published content against output nobody
ran. Migrating those assertions to the card is what exposed the content that reached no
reader at all - the note saying what the composed case count is worth, and the reason beside each silent
site - and both now live in card.py. The mapping function went with the renderers, since
nothing was left to render its model.

The grade rule (published, not hidden): verifiability first. CANNOT is F, COARSE is D, and
above the silence floor there is no grade at all. When every piece of state is finitely
testable and coverable, A/B/C is the weighted health of the audit checks - god-files and
type-escapes weigh most.
"""

from __future__ import annotations

from typing import TypedDict

from l1_analyzer import incomplete, state_census, state_partition
from l1_analyzer.panel import Panel
from l1_analyzer.state_census import Census
from l1_analyzer.state_partition import Finding
from l1_analyzer.state_reading import StateReading

_HYGIENE_WEIGHTS = {"L1.17": 3, "L1.15": 3, "L1.10": 2, "L1.11": 1, "L1.9": 1, "L1.16": 1}
_BAND_POINTS = {"Healthy": 1.0, "Not Healthy": 0.5, "Slop": 0.0}
_A_MIN, _B_MIN = 0.85, 0.60

# Above this share of undecided state, no grade is issued at all. The number is measured,
# not chosen: see ../../../research/candidates/silence-index-for-finite-testability.md for the
# distribution it comes from. It gates only the good grades - a proven unbounded state is
# still F above the floor, because a proof stands whatever else went unread.
#
# It sits just above the worst silence the analyzer produces on the pinned corpus, so no
# repository is refused a grade for a limit of OUR reading. That makes it a ratchet, not a
# quality bar: every builtin we teach the analyzer lowers observed silence, and this number
# comes down with it.
#
# 0.50 from 2026-08-15 to 2026-08-18, set against libuv at 0.458. It did not come down with
# the reading, and the rule inverted: by 2026-08-18 SEVEN of the eight pinned repositories
# sat above it, so it refused a grade to almost the whole corpus, libuv included. A ratchet
# nobody turns is a quality bar on our own eyesight, which is the exact thing this number
# was written not to be.
#
# 0.52 from 2026-08-18, set against psf/requests at 0.511, which is the worst of the eight
# after ten classifier rules landed the same day. Measured, not chosen: libuv 0.466,
# junit4 0.477, json-c 0.451, gson 0.399, RestSharp 0.318, Newtonsoft.Json 0.218,
# requests 0.511, click 0.376. `scripts/cardinality_distribution.py` prints the provenance
# of any such run, and a test beside this asserts the rule rather than the value, so the
# next drift fails a build instead of surviving three days.
SILENCE_FLOOR = 0.52

# Why the floor above cannot catch a repository the analyzer never read, and what does.
#
# Silence, the resolvable fraction and the section-7 partition count are all computed over
# the state the classifier RECOGNIZED. Nothing measured over the enumerated set can see
# non-enumeration: zero undecided of zero total is 0%, so the floor structurally cannot fire
# on a repository that produced no findings at all, and the card read that empty denominator
# as maximum confidence and issued an affirmative "none of the data this code keeps can grow
# without limit". The state_census module supplies the independent denominator - state-bearing
# declarations counted straight from the parse tree - and `basis` below is what the comparison
# decides.
#
# THE GAP IS AN EMPTY REACHABLE DENOMINATOR, AND NO FRACTIONAL BOUND IS SET. That is the
# measurement result, not an omission.
#
# The threshold is not zero admitted against declared, which conflates two opposite facts,
# because no rule existing and every rule saying no both produce zero. `struct Store
# { int cache[256]; }` in C declares one field and admits none, and the C enumerator has no
# field rule at all, so refusing is right. The analyzer package in this repository declares
# 480 and admits none, of which 231 are TypedDict bodies and 249 are all-caps module
# constants the enumerator read and declined; a planted `self.cache = {}` beside them is
# admitted. Same two numbers, opposite facts. Four repositories were refused a grade on the
# second reading, this tool's own package among them.
#
# The denominator is therefore `visited`, the declarations the classifier's own walk reached,
# recorded by the enumerators as they go and matched to the census site by site. Narrowing
# `declared` instead was tried and measured - raw, minus TypedDict shapes, minus immutables,
# over ten Python trees - and it moves nothing, because shrinking a denominator never turns
# an admitted count of zero into anything else.
#
# Not `reachable`, a count of declarations whose KIND the enumerator has a rule for, taken
# from one fixture per (language, kind). Once the classifier knows every kind, that count
# equals `declared` on every repository and the branch it guards is dead code. A kind is
# not a property of a repository: a C struct used in the file that declares it is read and the same
# kind in a header is not, and a Rust or Go field no method touches was never looked at at
# all. Measured over the sixteen trees below, `visited` reaches zero on none of them, so the
# correction refuses nothing that graded before.
#
# admitted/declared over the same seventeen trees the silence floor
# was measured on (the six pinned corpus repositories, this repository, the analyzer package,
# and nine local Python trees):
#
#   gson 1.000  junit4 0.997  Newtonsoft.Json 0.471  json-c 0.348  RestSharp 0.280
#   multicardz 0.161  libuv 0.158  declaro 0.139  honest-starter 0.069  slop-audit-web 0.068
#   honest-framework 0.036  open-vrm-app 0.034  umbra 0.007
#   slop-audit 0.000  l1_analyzer 0.000  weights-watch 0.000  challenge 0.000
#
# The positive values are a continuum from 0.007 to 1.0 with no gap to cut at. The widest
# interior gap is 0.471 to 0.997, which would put a bound near 0.7 and refuse to grade fifteen
# of the seventeen - measuring the reach of our reading rather than the obscurity of their
# code, which is the same argument that rejected a 0.10 silence floor. A bound at 0.10 refuses
# eight of seventeen on the same grounds. Any number in that range would be invented here.
#
# An empty visited denominator is not a small fraction, it is a different fact: no rule
# reached anything this code declares, so the reading never started and the report has no
# evidence to grade. That boundary is where the defect lives and it needs no number.
# The residual blind spot is named rather than closed: a repository that declares one
# visited site and a hundred nothing reached is graded on the one, and only teaching the
# enumerator the missing construct fixes that. What would settle a fractional bound is a
# labelled set - repositories where a human has enumerated the state by hand - so the ratio
# could be scored against a known truth instead of against itself. Until that exists, a thin
# reading and a thorough one are told apart only at zero, and the census publishes the ratio
# on every report so a reader can see how thin the reading was.
NO_SOURCE, UNREAD, SILENT, MEASURED = "no-source", "unread", "silent", "measured"

# A repository that keeps no state at all. Its own case, because a reading over nothing is
# not the same kind of answer as a reading over something, and one word for both is what let
# the card print "100% of its state is finitely testable" against zero pieces. Run on this
# package, which keeps none by design, that headline made a claim about an empty set while
# the three zeroes sat underneath it.
NO_STATE = "no-state"

# A finite, unordered partition wider than this is D. NO NUMBER IS SET, and that is the
# measurement result, not an omission.
#
# Measured over the six pinned corpus repositories and nine supplementary Python trees:
# 36 unordered partitions over state that decides something, distributed
# {2:6, 3:7, 4:7, 5:4, 6:1, 7:2, 8:4, 12:2, 13:2, 14:1}. The widest anything reached was 14.
# There is no upper tail at all. The distribution therefore fixes a FLOOR for any bound - a
# bound of 14 or less would put ordinary production state in D, which would be measuring our
# impatience rather than their testability - and says nothing whatever about where above 15
# to put it. Picking 20, or 100, would be inventing the number the data was supposed to give.
#
# The reason the tail is empty is worth stating, because it is a limit of the instrument and
# not a fact about code. The five-hundred-string-key dispatch table the rule was written for
# reaches this meter as a keyed read with a VARIABLE key, which is unbounded and already F.
# A partition is only counted here when the literals are written out one at a time, and
# nobody writes five hundred of those. So D as specified is close to unreachable by the
# current measurement, and a bound would be a rule with no observed instances.
#
# Set an integer here (or pass one to grade_summary) to switch D on. Until the measurement
# can see the shape the rule is about, None keeps the analyzer from issuing a grade it
# cannot support.
UNORDERED_CLASS_BOUND: int | None = None

# What this module reads. A tally is the state census's counts and a reading is one
# indicator's row. Both were written `dict`, which means dict[Any, Any], and our own escape
# counter charged thirteen of them here once it learned to see a bare one.
#
# The panel comes from l1_analyzer.panel, and is declared neither here nor in the card.
# Two mappings of anything to anything give the shape every reader reads two owners, and
# neither says what it holds.
Tally = dict[str, int]

# `Reading` stood here and named two different shapes: the whole L1.18b reading of a
# repository, and ONE state finding inside it. Both are declared elsewhere, by the code that
# builds them, so this module names them rather than inventing a third word for two things.

# The state reading for a run that produced none: an absent row and an empty one answer the
# same here, and writing the empty one down keeps every reader below off `isinstance`. Each
# of those checks distrusted the type its own signature declared, which is what a panel of
# `object` obliged them to do.
_NO_STATE_READING: StateReading = {
    "verdict": "n/a", "value": "n/a", "band": "n/a", "counts": {}, "coverage": {},
    "silence": {"count": 0, "fraction": 0.0, "by_reason": {}, "sites": []},
    "partition": {}, "census": state_census.uncounted(0),
    "findings": [], "bucketed": {"counts": {}, "paths": []},
    "cases": {"functions": 0, "counted": 0, "uncounted": 0, "cases": 0, "widest": []},
    "details": "no state reading was produced",
}



def _meter_ran(l18b: StateReading) -> bool:
    """Whether the finite-testability meter produced a fraction.

    It trusts the declared type. A check on `l18b` itself re-tests what
    the signature promises, and a caller passing a string got a quiet False instead of an
    error. The VALUE check stays: `resolvable_fraction` arrives from a panel and may be
    absent or "n/a", which is a fact about the data rather than about the contract."""
    return isinstance(l18b.get("resolvable_fraction"), (int, float))


def silence_fraction(counts: Tally) -> float:
    """The share of state whose disposition the analyzer could not decide.

    Derived from the same counts the status is derived from, rather than read from a
    second key, so the number that suppresses a grade and the number that sets it can
    never disagree about the same repository."""
    total = sum(counts.values())
    # Zero recognised states gives 0.0 here, which reads as "nothing undecided" and so can
    # never trip the above-half rule that withholds a grade. That is one of the two doors the
    # "100% finitely testable" defect came through. It stays 0.0 rather than refusing, because
    # a package that genuinely holds no mutable state has genuinely nothing silent, and
    # refusing here would fail that package too. The door is shut in `grade_summary` instead,
    # where L1.18 and the census are both in scope and can contradict a classifier that
    # recognised nothing: this function cannot tell "no rule existed" from "every rule said
    # no", and the check belongs where the evidence to tell them apart exists.
    return (counts["unresolved"] / total) if total else 0.0


def census_unread(census: object) -> bool:
    """True when the parser found state-bearing declarations, the classifier's enumerator
    reached NONE of them, and it produced no finding whatever. The two counts come from
    different readings on purpose: a shared enumerator would make them agree by construction
    and this gap could never open.

    THE DENOMINATOR IS `visited`, AND THE TWO CORRECTIONS THAT GOT IT THERE ARE THIS
    FUNCTION'S WHOLE HISTORY. The first version asked whether `admitted` was zero against
    `declared`, which conflates two opposite facts: no rule reached it, and every rule read it
    and said no. A C struct field was the first, so refusing is right. A codebase whose state
    is TypedDict shapes and all-caps constants is the second - the enumerator walked every one
    of them and declined them on the merits - and refusing there reported a limit of ours that
    was not there. It refused this repository's own analyzer package, and three more.

    `reachable` replaced `declared` and answered the middle clause from a capability table
    keyed by (language, declaration kind), one fixture each. Then the record rules taught the
    classifier the three kinds it had no rule for, every pair measured readable, `reachable`
    equalled `declared` on every repository, and this function could not return True at all.
    A kind is not a property of a repository. `visited` is the classifier's own record of the
    declarations it reached, on the repository being audited, so it separates read-and-declined
    from never-looked-at where the difference actually lives.

    `admitted == 0` stays in the conjunction for the invariant `_basis` relies on: a
    repository with any finding at all, a promiscuous proof included, is never UNREAD.

    A census without `visited` is not a census, and reads here as "not counted", the same as
    `declared` of None. Nothing downstream may treat a missing visit record as a visit."""
    if not isinstance(census, dict):
        return False
    declared, visited = census.get("declared"), census.get("visited")
    return (isinstance(declared, int) and declared > 0
            and isinstance(visited, int) and visited == 0
            and census.get("admitted") == 0)


def unread_kinds_phrase(census: object) -> str:
    """The declaration kinds this repository spells that the enumerator reached nothing of, in
    prose. Read from the census rather than re-derived, so the sentence a reader acts on and
    the count that withheld the grade come from one measurement."""
    kinds = census.get("unread_kinds") if isinstance(census, dict) else None
    return state_census.kind_phrase(kinds)


def _basis(band: str, counts: Tally, meter_ran: bool, census: object) -> str:
    """What evidence the report actually has. Five cases, and three of them forbid a grade.

    The order is the argument. A promiscuous finding is a PROOF, and a proof does not need
    coverage of everything else to stand: one state that provably reaches an unbounded
    decision means no finite suite covers the code, however much of the rest went unread.
    So the silence floor is consulted after it. The floor exists to stop obscurity buying a
    GOOD grade; letting it erase a proven bad one would be the same error backwards.

    The census check sits above the proof and does not compete with it. `admitted == 0` is
    part of the condition, so a repository with any finding at all - a proof included - is
    never UNREAD, and the two branches cannot both apply to one repository."""
    if not meter_ran or band == "n/a":
        return NO_SOURCE
    if census_unread(census):
        return UNREAD
    # Subscripted. `counts` is either the analyzer's own, which carries all three verdicts,
    # or the named complete fallback its caller builds; neither can be missing a key, and a
    # default here would read a broken count as "none promiscuous".
    # No state at all, which is not silence and not a gap: the census above has already
    # confirmed the reader reached every declaration site. The honest sentence is that there
    # is nothing here that can grow without limit, which is a STRONGER claim than a
    # percentage rather than a weaker one.
    if not any(counts.values()):
        return NO_STATE
    if counts["promiscuous"] > 0:
        return MEASURED
    if silence_fraction(counts) > SILENCE_FLOOR:
        return SILENT
    return MEASURED


def _status(basis: str, counts: Tally, coarse: bool) -> str:
    """The verifiability status, decided on OBSERVED state only.

    An undecided state producing `might` grades D, so one call the analyzer cannot read
    would cap a whole repository at D and report a limit of ours as a defect in their code.
    Undecided state leaves the status alone and is published as the silence index instead.

    The two ways of showing the analyzer nothing are the poka-yoke, and they are the part
    that cannot be dropped. Grading on observed state alone would hand an A to code that
    shows the analyzer nothing, because zero observed state is vacuously clean. Hiding state
    behind an unreadable boundary trips the silence floor; hiding it in a construct the
    enumerator does not know about trips the census. Either way there is no grade, so
    obscurity buys silence rather than a good letter.

    NO STATE is not one of those two, and it grades. The census has already confirmed the
    reader reached every declaration site and found nothing that outlives a call, which is
    the strongest finite-testability result there is: not "every piece is bounded" but "there
    are no pieces". Sending it to `na` told a reader we could not read their code, which is
    the opposite of what happened."""
    if basis == NO_STATE:
        return "can"
    if basis != MEASURED:
        return "na"
    if counts["promiscuous"] > 0:
        return "cannot"
    # D, now that silence has vacated it: the reaching partition is finite and countable,
    # its members are unordered, and there are more of them than the bound. Limit testing
    # defeats a large ORDERED domain with a handful of boundary values and defeats a large
    # unordered one with nothing, so cardinality alone was never the test.
    if coarse:
        return "coarse"
    return "can"


def _band_of(results: Panel, key: str) -> str | None:
    """One indicator's band, by a key decided at runtime.

    A panel answers a variable key with `object`, and it is right to: it holds a state
    reading and a proof sweep alongside twenty indicator rows, and cannot know which one a
    loop is about. The band is what the caller wants, so the band is what comes back, and a
    row without one answers None the way an absent row already did.

    Checked, not asserted. Nothing here claims the value is a band; it reports what is
    there, and the caller's own table of bands decides whether it means anything."""
    row = dict(results).get(key)
    return str(row["band"]) if isinstance(row, dict) and "band" in row else None


def _hygiene(results: Panel) -> float | None:
    num = den = 0.0
    for key, weight in _HYGIENE_WEIGHTS.items():
        points = _BAND_POINTS.get(_band_of(results, key) or "")
        if points is None:
            continue
        num += weight * points
        den += weight
    return (num / den) if den else None


def testable_share(neutral: int, decided: int) -> int:
    """The share of classified state that is finitely testable.

    100 OVER ZERO IS DELIBERATE, and it is what vacuity.check flags at the call site. It is
    a FALSE POSITIVE, on the same footing as the one state_partition.silence_summary
    documents, and the reasoning was measured on 2026-08-19 by trying the other answer.

    Making it absent looked right by this package's own rule, since a share of an empty set
    is absent and `incomplete.ratio` refuses a zero denominator everywhere else. It is
    wrong here, and two tests say why. A codebase with no mutable state by design is the
    outcome this whole framework aims at, and refusing to grade it was a defect once
    already: test_a_codebase_with_no_mutable_state_by_design_is_graded_not_refused was
    written for exactly that, where the enumerator looked at every declaration, admitted
    none because none was state, and the report called its own successful reading
    insufficient basis.

    Nor is the top grade reachable by hiding state. Three readings have to agree before
    this is reached: the classifier decided nothing, L1.18 read zero, and the census
    declared candidates and admitted none. The caller refuses outright when L1.18
    disagrees, which is the case
    test_a_classifier_that_decided_nothing_beside_a_non_zero_l1_18_refuses covers. Two
    measures disagreeing is a missing rule; three agreeing is a reading."""
    return 100 if decided == 0 else round(neutral / decided * 100)


def _grade(status: str, pct: int | None, hygiene: float | None) -> str | None:
    if status == "na" or pct is None:
        return None
    if status == "cannot":
        return "F"
    if status == "coarse":
        return "D"
    if hygiene is None:
        return "A"
    return "A" if hygiene >= _A_MIN else "B" if hygiene >= _B_MIN else "C"


def coarse_states(l18b: StateReading, bound: int | None) -> list[Finding]:
    """State whose reaching partition is finite, unordered, and wider than the bound.

    The bound lives here rather than in the classifier because it is a reporting decision:
    the classifier measures the cardinality, and how many unordered cases are too many to
    cover is a judgement about who is doing the testing. A finding whose count could not be
    recovered is excluded, because an unknown count is a limit of ours, not a finding about
    their code. `bound` of None is the explicit "no bound configured" case: D is switched
    off and no state is coarse, which is different from every state being fine and is why
    absence is a case here rather than a default filled in somewhere out of sight."""
    if bound is None:
        return []
    flagged = [
        f for f in (l18b.get("findings") or [])
        if f["verdict"] == "neutral"
        and state_partition.is_coarse(f["partition"], bool(f["drives_decision"]), bound)
    ]
    # Finding is a total TypedDict, so every field here is present. The sort key already
    # subscripted the partition; the other three defaulted, which would have ordered a
    # broken finding to the top of the report as line 0 of file "".
    flagged.sort(key=lambda f: (-f["partition"]["classes"], f["file"], f["line"]))
    return flagged


class GradeSummary(TypedDict):
    status: str                 # can | coarse | cannot | na
    basis: str                  # measured | unread | silent | no-source: why na, when na
    counts: dict[str, int]      # neutral / promiscuous / unresolved
    testable_pct: int | None    # share of DECIDED state that is finitely testable
    hygiene: float | None       # weighted health of the audit checks, 0..1
    grade: str | None           # A/B/C (can), D (coarse), F (cannot), None (na)
    silence: float              # share of state the analyzer could not decide
    # Declared against admitted: the independent denominator. The census module's own
    # record, not a mapping of names to anything, so the fractions that decide whether a
    # grade is issued are read through the shape that publishes them.
    census: Census
    coarse: list[Finding]          # the states that made the verdict coarse, widest first


def grade_summary(results: Panel, unordered_class_bound: int | None) -> GradeSummary:
    """The published grade computation - the SINGLE SOURCE of the A-F grade, used by both
    the CLI report and the web card. Verifiability first: CANNOT is F, COARSE is D, above
    the silence floor no grade at all, and when every piece of state is finitely testable
    and coverable, A/B/C is the weighted health of the audit checks.

    `unordered_class_bound` is policy, not a fact about the repository, so it is passed in
    rather than read from here: how many unordered cases are too many depends on who is
    doing the testing, and that answer belongs to whoever is publishing the grade."""
    l18 = results.get("L1.18") or {"band": "n/a"}
    band = str(l18["band"])          # the `or` above already supplied the absent case
    # Resolved ONCE, here, where the untyped panel arrives. Four isinstance checks on one
    # value inside one function was the smell that said this step was missing, and each
    # reader below then had to distrust the type its own signature declares.
    # Resolved COMPLETELY here, not merely narrowed. A payload can be a partial reading as
    # well as no reading at all: an older panel, or one assembled by hand, carries some
    # fields and not others, and every reader below would then have to ask about each one.
    # Laid over the empty reading, so what is there wins and what is missing is the absence
    # this module already spells out once.
    panel_l18b = results.get("L1.18b")
    l18b: StateReading = ({**_NO_STATE_READING, **panel_l18b}
                          if isinstance(panel_l18b, dict) else _NO_STATE_READING)
    counts = l18b.get("counts") or {"neutral": 0, "promiscuous": 0, "unresolved": 0}
    coarse = coarse_states(l18b, unordered_class_bound)
    census = l18b["census"]
    basis = _basis(band, counts, _meter_ran(l18b), census)
    status = _status(basis, counts, bool(coarse))
    # The denominator is DECIDED state, not all state. Undecided state is no longer held
    # against the grade, so holding it against the published percentage would put the same
    # blind spot back through a second door.
    decided = counts["neutral"] + counts["promiscuous"]
    # `100 if decided == 0` stood here until the 2026-08-16 sweep, and it printed "100% of its
    # state is finitely testable" over a 14-line Ruby file whose whole state was an unbounded
    # @@cache and an unbounded $seen that the classifier had no rule for.
    #
    # The refusal cannot key on `decided == 0` alone. This file's own census tests draw the
    # line: zero decided means either NO RULE EXISTED or EVERY RULE SAID NO, and refusing on
    # the second reports a limit that does not exist. A package built from TypedDicts and
    # immutable constants genuinely holds no mutable state, and it must be graded.
    #
    # So the two independent measures have to agree. L1.18 walks for functions touching
    # unbounded external state and the census walks for state-bearing declarations; either
    # finding something the classifier recognised nothing of means a rule is missing, not that
    # the code is clean. Disagreement between two measures of the same thing is INCOMPLETE
    # CODE, and it is the one signal available here that the Ruby case trips and the
    # stateless case does not: L1.18 read that file as 1/2 functions, 50.0, Slop.
    # The census cannot serve as the second measure. Its `declared` counts candidates, and
    # `judged: 0` over `declared: n` is the ordinary result for code that genuinely holds no
    # mutable state: the stateless-by-design fixture reads 3 declared and 0 judged, and this
    # analyzer's own package reads 532 and 0. Both are correct outcomes, so that pair proves
    # nothing. L1.18 is the one genuinely independent reading, because it walks for functions
    # touching unbounded external state rather than for declarations that might be state.
    # Read once and checked once. `l18["value"]` is a number or the string "n/a", and
    # comparing the string with zero raises, so the isinstance was the only thing between
    # this line and a TypeError while sitting where nothing could confirm it covered the
    # read below it.
    found = l18.get("value")
    l18_found = isinstance(found, (int, float)) and found > 0
    if status != "na" and decided == 0 and l18_found:
        raise incomplete.refuse(
            "finitely-testable share",
            f"the classifier decided nothing about this repository's state, while L1.18 read "
            f"{found} ({l18.get('details', 'no detail')}). Two measures of the same code "
            f"disagree, so a rule is missing rather than the code being clean")
    pct = None if status == "na" else testable_share(counts["neutral"], decided)
    hygiene = _hygiene(results)
    return {"status": status, "basis": basis, "counts": counts, "testable_pct": pct,
            "hygiene": hygiene, "grade": _grade(status, pct, hygiene),
            "silence": silence_fraction(counts),
            "census": census, "coarse": coarse}
