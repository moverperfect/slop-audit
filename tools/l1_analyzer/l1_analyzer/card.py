"""The full Slop Audit scorecard - the try.slopaudit.org card, in the engine.

The card model, its prose, the compliance-framework mappings, the Jinja template, and the
CSS all live here, so the CLI and the website render the SAME card from one source. The
grade computation is the same single source too (report.grade_summary).

The one deliberate difference between the two surfaces is the runtime layer. The website
never executes the repo's code, so decision-space coverage and determinism are not
measured there and it says so. The CLI DOES run the test suite, so when build_card is
called with ran_tests=True the card reports the measured coverage and determinism and the
footer says the tests were run.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TypedDict, cast

from l1_analyzer import report
from l1_analyzer.panel import Panel
from l1_analyzer.pytest_trace import L1Result
from l1_analyzer.report import UNORDERED_CLASS_BOUND, grade_summary
from l1_analyzer.state_bounds import Finding as StateFinding
from l1_analyzer.state_bounds import StateReading
from l1_analyzer.state_census import Census
from l1_analyzer.state_partition import Silence
from l1_analyzer.thread_surface import Finding as ThreadFinding


class RuntimeRow(TypedDict):
    """One runtime check the CLI runs, and what it reported about itself.

    Three fields and the footer reads every one. It lived on the card as an untyped entry,
    so the loop that writes one sentence per row was reading three fields nothing had
    described."""

    code: str
    measured: bool
    reason: str


class MetricSpec(TypedDict):
    """One row of the tables that say which indicators a card shows.

    Three keys, and every one is read: the indicator's code, the unit printed after its
    value, and the compliance dimensions it maps to. The tables were typed as a bare tuple
    and each row as a mapping of anything to anything, so all three reads were assumptions
    nothing checked."""

    key: str
    unit: str
    maps_to: list[Dimension]


class Dimension(TypedDict):
    """One compliance dimension an indicator maps to, and the frameworks behind it.

    Written out because a guess got it wrong. Declaring the list as one of strings looked
    right and the checker rejected every row: what it actually holds is a record with a
    dimension and its frameworks, printed as two fields on the card."""

    dimension: str
    frameworks: str


# One reading, written `dict`, which means dict[Any, Any] and is the least precise mapping
# the language has: our own escape counter charged twenty-six of those in this file alone
# once it learned to see a bare one.
#
# The panel comes from l1_analyzer.panel, and is declared neither here nor in the report.
# `dict[str, "L1Result | object"]` is `dict[str, object]` written at length.
Row = dict[str, object]

_TEMPLATES = Path(__file__).parent / "card_templates"
_CSS_PATH = Path(__file__).parent / "card_static" / "scorecard.css"

# All card prose, ported from the site's copy.md so the engine is self-contained.
CARD_COPY: dict[str, str] = {
    "question": "Can this code ever be fully tested?",
    "label.practical": "test runs cover every path through the code, both sides of every yes-or-no. This is the whole list you would work through.",
    "headline.can": "This code definitely CAN be exhaustively tested.",
    "headline.coarse": "This code can be exhaustively tested in principle, but not in practice.",
    "headline.cannot": "This code mathematically CANNOT be exhaustively tested.",
    "detail.can": "None of the data this code keeps can grow without limit, so a fixed number of tests can check every case. The Slop Audit worked out the fewest test runs that reach every path: {cover} runs cover them all.",
    "detail.can_nocover": "None of the data this code keeps can grow without limit, so a fixed number of tests can check every case. Run the [CLI](https://github.com/openhonest/slop-audit) to get the exact number of runs that cover every path.",
    "detail.no_state": "This code keeps no data that outlives a single call, so there is nothing here that could grow without limit and nothing a test would have to enumerate. That is a stronger result than a good score, and it is why no percentage is shown: a share of nothing is not a measurement. We read {declared} {places} where data is declared and none of them holds state between calls.",
    "detail.coarse": "Every piece of data here has a limited set of cases, so a fixed number of tests would cover it. The trouble is how many, and that they have no order. When cases are ordered, such as numbers against a limit, you test each side of the limit and you are done, however wide the range. The cases below are names, and one name is not next to another, so there is no shortcut: covering them means one test each. Cut the number of distinct cases, or give them an order, and the count comes down.",
    "detail.cannot": "{n} {plural} of data here can be almost anything, and the code makes decisions based on it. Because it can be anything, there is always one more case to check, so no fixed number of tests can ever cover them all. Writing more tests will not fix this. The only fix is to limit what that data can be, or stop letting other parts of the code change it.",
    "detail.na": "Point it at a public repository with code in a language the analyzer reads: Python, TypeScript, JavaScript, Java, C#, Rust, Ruby, Go, or C.",
    "detail.na_unread": "We do not have enough to grade this, and we make no claim either way about whether this code can be tested. Reading the source we found {declared} {places} where it keeps data. Our tool did not read any of them, because every one is written as {kinds} and it has not learned that form. That is a limit of our reading rather than a finding about your code: we never got far enough to have an opinion. Every other number we publish is worked out over the data we did read, so on this repository each one is worked out over nothing, and we will not turn that into a good grade. Send us the repository and we will teach the tool to read that form.",
    "census.unread": "{unread} of the {declared} places where this code keeps data {verb} written as {kinds}, and our reading produced no verdict on {verb2}. Nothing in the grade above counts {verb2}, for or against. Some are forms our tool cannot yet read and some are forms it read and does not count as state; the number below does not tell you which, and neither will we until it can.",
    "detail.na_silent": "No grade. We could not work out what {silent} of the {total} pieces of data here are used for, and that is more than half of them. Most often the data is handed to a library we cannot see inside. We will not hand out a good grade on the part we happened to be able to read, because that would reward code that shows us the least. The list below is every place we stopped, so you can see exactly what we could not follow.",
    "culprits.heading.coarse": "What costs too many tests",
    "culprits.heading.cannot": "What makes it impossible",
    "culprits.note.coarse": "Each of these has a countable set of cases with nothing ordering them, and more of them than one test suite reasonably covers. The count shown is for that piece of data on its own: two pieces that decide the same branch multiply, so the real total is larger than any number here.",
    "culprits.note.cannot": "Each of these is data that can be almost anything, used to make a decision. Limit it to a fixed set of values, or stop letting other code change it, and it becomes testable.",
    "share.can": "{slug} passes the Slop Audit: none of its data can grow without limit, so a fixed number of tests can cover every case. slopaudit.org",
    "share.coarse": "{slug} can be fully tested in principle, but some of its data has too many unordered cases to cover in practice. slopaudit.org",
    "share.cannot": "{slug}: fully testing it would take an endless number of tests. Some of its data can be almost anything, and the code makes decisions on it, so no fixed set of tests can cover every case. slopaudit.org",
    "share.na": "I ran {slug} through the Slop Audit. slopaudit.org",
    "silence.heading": "What we could not follow",
    "group.core.title": "Can this code be verified?",
    "group.core.note": "The numbers behind the answer above. They carry no compliance tag on purpose: they set the ceiling on what every check below can ever prove.",
    "group.audit.title": "How it maps to your audit",
    "group.audit.note": "Each row below is matched to the enterprise audit areas and the compliance controls they answer to.",
    "scoped.why": "Docs, build and test tooling, and loose entry-point scripts are not the code under test. Everything set aside is listed so you can check it.",
    "footer.fine": "A full Slop Audit scores all 18 enterprise compliance dimensions and produces SOC 2 evidence as a byproduct. This page runs the static Layer 1 indicators only. It never executes the repo's code.",
    "footer.cli": "Run under the Slop Audit CLI: the repository's test suite was executed, so decision-space coverage (L1.19) and test determinism (L1.20) below are measured, not estimated. try.slopaudit.org runs the static Layer 1 indicators only and never executes your code.",
    # The reason is filled in from what the harness said. Asserting one cause for
    # every failure, that the harness is Python-only, which is true for Rust and Go and was
    # false for the Python repository whose report named it: there, our own coverage session
    # had collided with theirs. A reader could not tell a language we cannot run from a bug
    # in how we ran theirs, and the sentence they were shown blamed them.
    # One sentence per row. Written for both rows at once, it announced that both read n/a
    # and then quoted one of the measurements as the reason, on the first run where coverage
    # worked and determinism did not. That held only while the two always failed together.
    "footer.cli_open": "Run under the Slop Audit CLI, which executes the repository's test suite.",
    "footer.row_ran": "{label} ({code}) was measured: {reason}.",
    "footer.row_missing": "{label} ({code}) was not measured: {reason}.",
    "footer.cli_close": "try.slopaudit.org never executes any repo's code; this is the difference between 'we did not run it' and 'we could not run it here yet.'",
    "footer.cli_na_silent": "the harness did not say why",
    "footer.row.L1.19": "decision-space coverage",
    "footer.row.L1.20": "test determinism",
    "grade.rubric": "The grade is verifiability first, by a rule we publish rather than hide. The verdict sets the tier: <strong>CANNOT &rarr; F</strong> (some state is provably unbounded, so no finite test suite covers it), <strong>COARSE &rarr; D</strong> (some state has a countable but unordered set of cases too wide to cover; a wide ORDERED range costs a handful of boundary tests, a wide unordered one costs one test per case). When every piece of state is finitely testable and coverable, the audit checks below decide <strong>A, B, or C</strong> by weighted health &mdash; god-files and type-escapes weigh most (3 each), then CI (2), then containers, pre-commit, and formatting (1 each). The number is the share of DECIDED state that is finitely testable. No hidden weights.",
    # Migrated from report.py when its renderers were deleted. The claim was published on
    # every report that module produced and on no card, so the surface people actually read
    # never carried it. Same argument as the silence note beside it: a limit disclosed only
    # when it happens to bite is not disclosed.
    "compose.note": "Each count of cases above is per piece of data. The case count for a function multiplies those counts, because two pieces of data deciding inside one function cross: four pieces of three cases each need 81 tests and not twelve. That product is a floor and a ceiling at once, and neither is the figure. It is a floor because the per-piece count adds where the truth multiplies, and a ceiling because it assumes every combination of cases can actually occur, and some cannot. A function reading any piece of data that is unbounded, undecided, or of a width we could not recover carries no count at all, which is a different fact from carrying a small one.",
    # What each silent site means to the reader, and whose move it is next. The two that
    # matter most are opposite: an external boundary is something you can make readable with
    # an explicit contract, and an unmodeled callee is our backlog. A reader who cannot tell
    # them apart goes and fixes ours. The card listed the sites without the reason until the
    # dead renderer that carried these lines was deleted.
    "silence.reason.external_boundary": "handed to code we cannot read; an explicit contract at this boundary would make it decidable",
    "silence.reason.unmodeled_callee": "handed to a plain name we have not taught the reader; ours to fix, not yours",
    "silence.reason.dynamic_dispatch": "the call target is chosen while the program runs, so no reading enumerates it",
    "silence.reason.injected_slot": "an injected callable whose value at the call site is not provably the one injected",
    "silence.reason.unmodeled_construct": "consumed by a piece of syntax the reader has no rule for; ours to fix, not yours",
    "silence.note": "Anything the analyzer could not decide is reported separately, as silence, and never folded into the grade: state we did not read is not evidence about this code. Above half of it undecided, no grade is issued at all, so hiding state from the analyzer buys no letter.",
    "label.L1.19": "Decisions that could be exhaustively checked",
    "tech.L1.19": "L1.19 · decision-space coverage",
    "meaning.L1.19": "How many decisions in the code (branches, lookups, and the like) could be listed and checked one by one. The share your tests actually reach is the real number, and getting it means running your test suite; the value here is n/a until that run measures it.",
    "label.L1.20": "Does the test suite give the same answer twice",
    "tech.L1.20": "L1.20 · test determinism",
    "meaning.L1.20": "How many of five randomized-order suite runs passed cleanly. Flakiness here means shared mutable state leaking between tests, so a green suite is not a stable one.",
    "label.L1.12": "Code nothing can reach and nothing calls",
    "tech.L1.12": "L1.12 · unreachable-code ratio",
    "meaning.L1.12": "The share of production lines that either sit below a return, or define a name nothing in the repository ever uses. AI assistants write helpers nobody calls, because each generation sees only the prompt and not what already exists. Read this as a floor: anything reached by reflection, dynamic dispatch or a framework is reported separately as undecidable, never counted here.",
    "label.L1.14": "Credentials committed into the code",
    "tech.L1.14": "L1.14 · secret-scan hits",
    "meaning.L1.14": "How many distinct API keys, passwords and tokens are sitting in tracked files. In a regulated enterprise any non-zero count is disqualifying. No credential is tested against its issuer, so a hit means credential-shaped, not proven live.",
    "label.L1.15": "Escapes from the type system",
    "tech.L1.15": "L1.15 · type-escape density",
    "meaning.L1.15": "How often the code opts out of its own type checker (any, # type: ignore, interface{}, dynamic) per thousand lines. Each escape is a spot the compiler can no longer protect, so a test has to cover it by hand.",
    "label.L1.17": "“God-files”, files too big to hold in your head",
    "tech.L1.17": "L1.17 · god-file concentration",
    "meaning.L1.17": "The share of files over 1,000 lines, an AI smell. AI assistants pile new code into the biggest file they can find; without a reviewer forcing a split, these grow until every change touches them and merge conflicts multiply.",
    "label.L1.16": "Indications that a human ever edited the file",
    "tech.L1.16": "L1.16 · trailing-whitespace density",
    "meaning.L1.16": "Harmless on its own, but an AI smell: lines left with trailing whitespace mean no editor or formatter touched the file between 'the AI wrote it' and 'it landed on main', which usually means no human reviewed it either.",
    "label.L1.10": "Automated build-and-test pipelines",
    "tech.L1.10": "L1.10 · CI/CD pipelines",
    "meaning.L1.10": "How many of six gates the pipelines run on each change: build, test, static checks, security scan, deploy, and checking the deployment. Each counts once however many files carry it. Zero means every merge is a manual act of faith.",
    "label.L1.11": "A reproducible environment",
    "tech.L1.11": "L1.11 · containerization",
    "meaning.L1.11": "Whether the repo ships a container or orchestration config so it runs the same on every machine. The container is the constraint that keeps an AI's environment-coupling habits from becoming the classic 'it works on *my* machine.'",
    "label.L1.9": "Checks that run before every commit",
    "tech.L1.9": "L1.9 · pre-commit hooks",
    "meaning.L1.9": "Whether automated checks run before code can even be committed, the first gate that catches AI output before a human ever sees it.",
    "interleaving.heading": "Concurrency the model checkers do not cover",
    "interleaving.blurb": "Of the files carrying an exposed thread-safety surface, these are the ones no loom or shuttle model touches: {unmodeled} of {surface}. Each is a place where the compiler's guarantee was set aside by hand and nothing systematically explores the interleavings.",
    "interleaving.blurb.clean": "Every file carrying an exposed thread-safety surface is touched by a loom or shuttle model.",
    "interleaving.note": "Static: it reads which files a model checker names, never whether the model is adequate. A covered file can still hold an unexplored interleaving.",
    "thread.heading": "Thread-safety surface",
    "thread.blurb.exposed": "Places where the compiler's thread-safety guarantee is overridden by hand or absent, with no visible guard: {exposed}. Each is a site to verify under free-threading, not a proven race.",
    "thread.blurb.review": "No hand-overrides of the thread-safety guarantee. Lower-severity footguns worth a look (relaxed atomic ordering, mutable default arguments, shared state that sits behind a lock we could not tie to it): {review}.",
    "thread.blurb.candidate": "No hand-overrides and no review-level footguns. Low-precision candidate shapes only ({candidate}); confirm with the prove stage.",
    "thread.blurb.clean": "No concurrency escape hatches found. Nothing overrides or bypasses the language's own thread-safety guarantee.",
    "thread.blurb.na": "Not analyzed for {lang} yet.",
    "thread.blurb.unread": "Not measured, and no claim either way. We can read this language, but we got no source to read it in: {read} file(s) were in scope and we could parse {parsed} of them. \"Nothing overrides your thread-safety guarantee\" would be counted over no code at all, so we will not say it. What was set aside is listed above; if it should have been read, send us the repository.",
    "thread.note": "This measures audit surface, not races. It shows where a language's thread-safety guarantee is overridden or missing, so a human or a runtime tool knows where to look. It does not detect data races: that needs [ThreadSanitizer](https://doc.rust-lang.org/beta/unstable-book/compiler-flags/sanitizer.html#threadsanitizer) or an equivalent at runtime. A site here means \"verify this\", never \"a race exists\".",
    "pair.note": "These two answer different questions and a high one does not buy the other. Coverage is how much of the code your suite ran. Finite testability is how much of the state could ever be checked exhaustively, however long you ran it for. A suite can exercise every line of a value that fans out past enumeration, and that is the case this instrument was built to name.",
    "pair.unmeasured": "Coverage was not measured on this run, so there is no figure to set beside the state reading",
    "loops.heading": "Prove loops asked for",
    "loops.note": "One line per prove loop this run was told to do, whether or not it kept anything. A loop that could not start says why here. The card used to show only what a loop retained, so a sweep whose build failed produced the same page as a run that never asked for one.",
    "proofs.heading": "Adoptable proofs",
    "proofs.note": "Each proof below is a runnable test slop-audit generated for one located gap and then executed. It is shown only because running it settled the matter: the coverage proof genuinely failed (so it pins a decision your suite never reached), or the concurrency proof fired a data race (so it reproduces the hazard). slop-audit proves the gap; it never writes into your test file. Adopting a surviving proof is your choice. Following Umbra's discipline, an unproven gap is reported but never dressed up as a test.",
    "proofs.blurb.coverage": "Coverage gap: the suite never exercised this decision. The test drives it and asserts the caller-facing behavior; it fails against the current code, so adopting it both closes the gap and documents the expectation.",
    "proofs.blurb.concurrency": "Concurrency hazard: the test reproduces a data race at the flagged site under contention. It is retained only because the race actually fired when run.",
}

_BAND_WORD = {"Healthy": "Clean", "Not Healthy": "Caution", "Slop": "Slop", "n/a": "No data"}
_WANT = {"cannot": "promiscuous", "coarse": "coarse"}


def band_word(band: str) -> str:
    """The reader-facing word for one band, or a sentence naming the band nobody has a
    word for.

    Read by membership rather than with a default. `_BAND_WORD` carries a real `"n/a": "No
    data"` row, so `.get(band, "No data")` rendered a band the card does not recognise
    exactly like a measurement that was refused, and a reader could not tell an indicator
    that declined to grade from one that produced a grade nobody here has a word for."""
    known = _BAND_WORD.get(band)
    return known if known is not None else f"unknown band {band!r}"
_CULPRIT_CAP = 25
_ZERO = {"neutral": 0, "promiscuous": 0, "unresolved": 0}

# The one absent-indicator result. Complete, because L1Result is total: a stand-in for a
# reading that never happened still has to say so in its details line, the same as every
# reading that did. Written once so the next `results.get(key, {...})` cannot invent a
# differently-shaped absence.
ABSENT_INDICATOR = {"value": "n/a", "band": "n/a",
                    "details": "this indicator was not in the panel"}
_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")

# The core (verifiability) metrics and the audit checks, with their framework mappings.
_CORE_STATIC: tuple[MetricSpec, ...] = ({"key": "L1.19", "unit": "", "maps_to": []},)
_CORE_RAN: tuple[MetricSpec, ...] = ({"key": "L1.19", "unit": "", "maps_to": []}, {"key": "L1.20", "unit": "", "maps_to": []})
_AUDIT: tuple[MetricSpec, ...] = (
    # The canon's own mapping: L1.12 triangulates tech debt with L1.5/L1.6/L1.7
    # (../../../spec/dimensions/17-tech-debt-management.md), and L1.14 is the first check of the
    # configuration-and-secrets dimension (../../../spec/dimensions/07-configuration-secrets.md).
    {"key": "L1.12", "unit": "%", "maps_to": [{"dimension": "Tech-debt management · 4.17", "frameworks": "NIST CM-8 / SA-15 · SOC 2 CC7.1 · ISO/IEC 25010"}]},
    {"key": "L1.14", "unit": "", "maps_to": [{"dimension": "Configuration and secrets · 4.7", "frameworks": "NIST IA-5 / SC-28 · SOC 2 CC6.1 · OWASP ASVS V6 · Quebec Law 25"}]},
    {"key": "L1.15", "unit": "/kloc", "maps_to": [{"dimension": "Dependency injection · 4.12", "frameworks": "NIST SA-11 · ISO/IEC 25010 (testability)"}]},
    {"key": "L1.17", "unit": "%", "maps_to": [{"dimension": "Tech-debt management · 4.17", "frameworks": "NIST CM-8 / SA-15 · SOC 2 CC7.1 · ISO/IEC 25010"}]},
    {"key": "L1.16", "unit": "%", "maps_to": [{"dimension": "SDLC with AI safeguards · 4.16", "frameworks": "NIST SA-3 / SA-8 · SOC 2 CC8.1 · OSFI B-13 §4.1.3"}]},
    {"key": "L1.10", "unit": "/6", "maps_to": [{"dimension": "CI/CD · 4.10", "frameworks": "NIST SA-11 / SA-15 / CM-3 · SOC 2 CC8.1 · OSFI B-13 §4.7 · SSDF PW.7"}]},
    {"key": "L1.11", "unit": "", "maps_to": [{"dimension": "Containerization · 4.11", "frameworks": "NIST SP 800-190 · SP 800-53 SA-11 / SI-7"}]},
    {"key": "L1.9", "unit": "", "maps_to": [{"dimension": "CI/CD · 4.10 + SDLC safeguards · 4.16", "frameworks": "NIST SA-11 · SOC 2 CC8.1"}]},
)
_THREAD_KINDS = {
    "unsafe_impl_send": "unsafe impl Send", "unsafe_impl_sync": "unsafe impl Sync", "static_mut": "static mut",
    "relaxed_ordering": "Ordering::Relaxed", "relaxed_guard": "Relaxed gates a branch", "nonatomic_rmw": "non-atomic RMW",
    "check_then_act": "check-then-act", "async_toctou": "async TOCTOU", "goroutine_shared_write": "goroutine captured write",
    "static_mutable_field": "static mutable field", "mutable_default_arg": "mutable default arg",
    "unguarded_shared_state": "shared state, no lock in file", "possibly_unguarded_shared_state": "shared state, lock present",
}
_THREAD_CAP = 12


def _t(key: str, **f: object) -> str:
    v = CARD_COPY.get(key, key)
    return v.format(**{k: str(x) for k, x in f.items()}) if f else v


def _value_str(result: L1Result, unit: str) -> str:
    # Subscripted. L1Result is total and its only caller passes a panel entry it has
    # already found by key, so a default here would print n/a for a result that measured
    # something and lost the field on the way.
    v = result["value"]
    return "n/a" if v == "n/a" else f"{v}{unit}"


def _metric(spec: MetricSpec, result: L1Result, group: str) -> MetricRow:
    band = str(result["band"])
    k = spec["key"]
    return {"label": _t(f"label.{k}"), "tech": _t(f"tech.{k}"), "value": _value_str(result, spec["unit"]),
            "band": band, "band_word": band_word(band), "meaning": _t(f"meaning.{k}"),
            "group": group, "maps_to": spec["maps_to"]}


def _metrics(specs: tuple[MetricSpec, ...], results: Panel, group: str) -> list[MetricRow]:
    # Narrowed once, here, where a reading comes out of the panel. A panel carries an
    # indicator's reading under its code and a few named extras beside them, so the value
    # is genuinely open and every read of it downstream was an assumption. One check at the
    # gate is what makes the rest of this file's annotations mean something.
    out: list[MetricRow] = []
    for spec in specs:
        reading = results.get(spec["key"])
        if isinstance(reading, dict):
            out.append(_metric(spec, cast(L1Result, reading), group))
    return out


def _culprits(l18b: StateReading | None, status: str,
              coarse: list[StateFinding]) -> tuple[list[CulpritRow], int]:
    """What limits the grade. CANNOT is limited by proven unbounded state, COARSE by finite
    state with too many unordered cases. The two lists are selected by different rules - one
    reads the verdict, the other reads the cardinality against a bound - so they cannot
    share a single verdict filter without one of them silently coming back empty."""
    if status == "coarse":
        flagged = coarse
    elif status == "cannot":
        flagged = [f for f in (l18b["findings"] if l18b else []) if f["verdict"] == "promiscuous"]
        flagged.sort(key=lambda f: (not f["drives_decision"], f["file"], f["line"]))
    else:
        return [], 0
    # Subscripted, not defaulted. Finding is a total TypedDict, so every one of these is
    # present on every finding the analyzer produces; a default here would defend a
    # contract the signature already holds, and would render a fabricated line 0 at file
    # "" if the contract ever did break. An absent field must stop the render.
    shown: list[CulpritRow] = [
        {"file": f["file"], "line": f["line"], "state": f["state"],
         "verdict": f["verdict"], "drives_decision": bool(f["drives_decision"]),
         "classes": f["partition"]["classes"]}
        for f in flagged[:_CULPRIT_CAP]]
    return shown, max(0, len(flagged) - _CULPRIT_CAP)


def _scoped_out(l18b: StateReading | None) -> ScopedOut | None:
    # The isinstance guard is the absence: L1.18b may not be in the panel at all. Past it
    # the analyzer always writes a bucketed section carrying its counts and paths, even
    # when both are empty, so those two are subscripted.
    if l18b is None:
        return None
    bucketed = l18b["bucketed"]
    counts = bucketed["counts"]
    paths = [p["path"] for p in bucketed["paths"]]
    total = sum(counts.values())
    if not total:
        return None
    return {"total": total, "reasons": ", ".join(f"{n} {r}" for r, n in sorted(counts.items())),
            "paths": paths[:12], "paths_more": max(0, len(paths) - 12)}


def _honest_code(results: Panel) -> ConformityCard | None:
    """The card's view of L1.21, or None when the caller did not ask for it.

    The share is over the clauses that were DECIDED, so the card prints how many of the
    clauses those were. Without that a reader would take 100% to mean every clause held,
    when it can mean sixteen held and three were never looked at."""
    entry = results.get("honest_code")
    if not isinstance(entry, dict) or entry["band"] == "n/a":
        return None
    counted: dict[str, int] = {}
    for finding in entry["findings"]:
        counted[finding["clause"]] = counted.get(finding["clause"], 0) + 1
    broken = sorted(counted.items())
    return {"verdict": str(entry["band"]), "value": entry["value"],
            "detail": str(entry["details"]),
            "broken": [{"clause": code, "count": n} for code, n in broken[:_THREAD_CAP]],
            "broken_more": max(0, len(broken) - _THREAD_CAP)}


def _interleaving_robustness(results: Panel) -> InterleavingRow | None:
    """The card's view of the interleaving-robustness check, or None when it did not run.

    Computed in cli.py and published into the JSON panel, it has to be rendered here too,
    or a Rust repository with unmodeled concurrency surface shows the finding only to a
    reader who parses `--format json`. The section it was written for lived on a
    renderer with no caller outside the test suite, which has since been deleted.

    test_every_panel_key_is_rendered.py is the invariant that keeps the next section from
    going the same way: a published key is on the card or on a named exclusion list."""
    ir = results.get("interleaving_robustness")
    # The isinstance guard is what handles absence: an indicator that did not run is not
    # in the panel at all. Past it, InterleavingRobustnessResult is a total TypedDict and
    # `verdict` is present, so it is subscripted rather than defaulted to "n/a" - a default
    # there would report not-measured for a result that was measured and malformed.
    if not isinstance(ir, dict) or str(ir["verdict"]) == "n/a":
        return None
    # Fetched once and then checked. Written as a check on one fetch and a use of another,
    # nothing could tie the two together: the value was read twice and only the first read
    # was ever tested.
    listed = ir.get("unmodeled")
    unmodeled: list[str] = listed if isinstance(listed, list) else []
    blurb = (_t("interleaving.blurb.clean") if not unmodeled
             else _t("interleaving.blurb", unmodeled=len(unmodeled),
                     surface=ir.get("surface_files", len(unmodeled))))
    return {"verdict": str(ir.get("verdict")), "blurb": blurb,
            "files": [str(f) for f in unmodeled[:_THREAD_CAP]],
            "files_more": max(0, len(unmodeled) - _THREAD_CAP)}


def _thread_surface(lang: str, results: Panel) -> ThreadSurface | None:
    ts = results.get("thread_surface")
    if not isinstance(ts, dict):
        return None
    verdict = str(ts["verdict"])          # SurfaceResult is total; the guard above is absence
    counts = ts["counts"]
    if verdict == "n/a":
        blurb = _t("thread.blurb.na", lang=lang)
    else:
        # Every blurb gets every field. The unread blurb needs the file counts and the other
        # three need the severity counts, and a per-verdict argument list would be one more
        # place a new verdict can KeyError on a card the reader is looking at.
        blurb = _t(f"thread.blurb.{verdict}", exposed=counts.get("exposed", 0),
                   review=counts.get("review", 0), candidate=counts.get("candidate", 0),
                   read=ts["files_read"], parsed=ts["files_parsed"])
    # Fetched once and then checked, for the same reason as the reading above.
    reported = ts.get("findings")
    findings: list[ThreadFinding] = reported if isinstance(reported, list) else []
    # thread_surface.Finding is total too, so a site's fields are subscripted. Only the
    # kind's DISPLAY name defaults, and to the kind itself: a kind with no copy yet is shown
    # as the analyzer named it rather than as an empty cell.
    sites: list[ThreadSite] = [
        {"file": f["file"], "line": f["line"],
         "kind": _THREAD_KINDS.get(f["kind"], f["kind"]),
         "symbol": f["symbol"], "severity": f["severity"]} for f in findings[:_THREAD_CAP]]
    surface: ThreadSurface = {
        "verdict": verdict, "exposed": counts.get("exposed", 0),
        "review": bool(counts.get("review", 0)), "blurb": blurb, "sites": sites,
        "sites_more": max(0, len(findings) - _THREAD_CAP)}
    return surface


def _detail(status: str, basis: str, promiscuous: int, cover: int | None,
            counts: dict[str, int], census: Census) -> str:
    # Three different things produce `na`, and telling the reader the wrong one wastes their
    # time: "there is no code here I can read" sends them to check the language, "I could not
    # follow most of your state" sends them to the sites, and "I read none of your state"
    # sends them to us. The basis names which, and it is read rather than re-derived from the
    # counts, because the counts are exactly what the unread case has none of: zero neutral,
    # zero promiscuous and zero unresolved is indistinguishable from a clean repository if you
    # only look here, and that indistinguishability was the defect.
    if status == "na":
        if basis == report.UNREAD:
            declared = census.get("declared", 0)
            return _t("detail.na_unread", declared=declared,
                      places="place" if declared == 1 else "places",
                      kinds=report.unread_kinds_phrase(census))
        return _t("detail.na_silent", silent=counts.get("unresolved", 0),
                  total=sum(counts.values())) if sum(counts.values()) else _t("detail.na")
    if status == "cannot":
        return _t("detail.cannot", n=promiscuous, plural="piece" if promiscuous == 1 else "pieces")
    if basis == report.NO_STATE:
        declared = census.get("declared", 0)
        return _t("detail.no_state", declared=declared,
                  places="place" if declared == 1 else "places")
    if status == "can":
        return _t("detail.can", cover=f"{cover:,}") if cover else _t("detail.can_nocover")
    return _t("detail.coarse")


def _census_note(census: Census) -> str:
    """What this repository declares that the reader never reached, on a card that GRADED.

    A refusal firing whenever nothing is admitted catches this case, which caught this case by
    accident; it now fires only when the enumerator reached NOTHING this repository declares,
    so a repository with one visited binding and two hundred nothing looked at is graded.
    Those two hundred have to be said out loud on the card a reader actually gets, or relaxing
    the refusal simply deletes the disclosure.

    The counts and the kind vocabulary come from the census and from
    report.unread_kinds_phrase, so this module keeps its own voice without being able to
    disagree with the measurement.

    It says the count and not the cause. "Our tool has not learned to read those", with a
    promise to teach it, is three claims where the census holds one. On
    crates/buzz-acp on 2026-08-31 it reported 347 unread, and 204 of those were fields on a
    record nothing attaches behaviour to, whose names are never used through a receiver
    anywhere. The reader read those files and found no state held through a receiver, which
    is what it looks for. That is a scoping decision working, not a form nobody taught it,
    and nobody would teach it to read them because they are not what this measure is about.

    Overstating our own ignorance is the safer way to be wrong and it is still being wrong,
    and a promise nobody will keep costs more than a number."""
    declared, visited = census.get("declared"), census.get("visited")
    if not isinstance(declared, int) or not isinstance(visited, int) or declared == visited:
        return ""
    unread = declared - visited
    return _t("census.unread", unread=unread, declared=declared,
              verb="is" if unread == 1 else "are", verb2="it" if unread == 1 else "them",
              kinds=report.unread_kinds_phrase(census))


def _int(v: object) -> int | None:
    return v if isinstance(v, int) else None


_PROOF_CAP = 20


def _proofs(results: Panel) -> list[ProofRow]:
    """The adoptable proofs: runnable tests slop-audit generated for a located gap and
    retained only because running them settled it (Umbra's discipline). Two producers feed
    one surface - the concurrency prove loop (results['proofs']) and the coverage-gap prove
    loop (results['coverage_proofs']) - and each proof carries the test source to adopt."""
    out: list[ProofRow] = []

    concurrency = results.get("proofs")
    if isinstance(concurrency, dict):
        # `.get`, because ProofRun is total=False and a run that REFUSED carries a sentence
        # and no records at all: its own docstring says `detail` is present only on a run
        # that refused and `attempted` only on one that ran. Subscripting the records raised
        # KeyError on any run without a key in the environment, so the card did not merely
        # go quiet about a loop that could not start, it fell over rendering one.
        #
        # Within a record, ProofOutcome is declared and every field but generated_test is
        # guaranteed. That one is None when the model produced nothing, which is a real case
        # and the reason this loop tests it before exposing anything.
        for o in concurrency.get("outcomes") or ():
            if o["verdict"] == "demonstrated" and o["generated_test"]:
                out.append({
                    "layer": "concurrency", "language": "rust",
                    "target": o["symbol"],
                    "location": f"{o['file']}:{o['line']}",
                    "blurb": _t("proofs.blurb.concurrency"),
                    "detail": o["detail"],
                    "test_source": o["generated_test"].rstrip(),
                    # The concurrency loop's record keeps no transcript, and saying so
                    # beats an empty string a reader would take for a clean run.
                    "failure": "",
                })

    coverage = results.get("coverage_proofs")
    if isinstance(coverage, dict):
        # `.get` for the same reason: Sweep is total=False and says so, because a sweep
        # that refuses early carries nothing to count.
        for p in coverage.get("retained") or ():
            if p["test_source"]:
                out.append({
                    "layer": "coverage", "language": p["language"],
                    "target": p["function"],
                    "location": p["location"],
                    "blurb": _t("proofs.blurb.coverage"),
                    "detail": p["explanation"],
                    "test_source": p["test_source"].rstrip(),
                    "failure": str(p.get("failure") or "").rstrip(),
                })
    return out[:_PROOF_CAP]


# Where each prove loop leaves its account, and the count of what it kept. One row rather
# than two readers, because both loops grew a refusal path and neither refusal reached a
# reader; a third loop written tomorrow gets the same treatment by adding a row here.
_PROVE_LOOPS = (("coverage_proofs", "coverage", "retained"),
                ("proofs", "concurrency", "demonstrated"))


def _prove_loops(results: Panel) -> list[ProveLoopRow]:
    """What each prove loop that was ASKED FOR says about its own run.

    The card read the proofs a loop RETAINED and nothing else, so a loop whose precondition
    failed produced a card byte-identical to a run that never asked for one. A reader could
    not tell a suite with no gaps from a sweep that never happened, which is the reading
    this instrument exists to refuse, on its own output for the third time this week.

    Reported on 2026-09-06 by the session auditing turso: two hours under
    --prove-coverage-repo, exit 0, a report matching the static panel to the byte, and no
    model ever called. The whole trace was one clause inside the L1.19 footnote.

    Presence is the request. Neither key is in the panel unless the CLI was told to run that
    loop, so a static run says nothing about a sweep nobody asked for."""
    out: list[ProveLoopRow] = []
    for key, layer, kept in _PROVE_LOOPS:
        loop = results.get(key)
        if not isinstance(loop, dict):
            continue
        held = loop.get(kept)
        # Not `.get("detail", "")`. Both loop records are total=False and each says which of
        # its fields survive which path, so an absent sentence is a real state rather than a
        # blank to fill in. A loop that came back with no account of itself is a defect in
        # that loop, and saying so is the whole point of this function.
        detail = (str(loop["detail"]) if "detail" in loop
                  else "this loop returned no account of its own run")
        out.append({"layer": layer,
                    "retained": len(held) if isinstance(held, list) else int(held or 0),
                    "detail": detail})
    return out


def footer_for(card: CardModel) -> str:
    """The closing sentences, one for each row the CLI runs.

    The site never runs anyone's code, and says so. Otherwise every runtime row gets its own
    sentence saying whether it was measured and why, taken from what that row reported.

    Two failures sit behind this, one inside the other. A footer naming a single cause for
    every unmeasured run tells a Python repository the harness is Python-only on a run a
    coverage session broke. A footer keeping one sentence for two rows means that on a
    run where coverage measured and determinism did not it announced that both read n/a and
    offered the coverage measurement as the reason."""
    if not card["ran_tests"]:
        return _t("footer.fine")
    sentences = [_t("footer.cli_open")]
    rows = card["runtime_rows"]
    for row in cast(list[RuntimeRow], rows if isinstance(rows, list) else []):
        key = "footer.row_ran" if row["measured"] else "footer.row_missing"
        sentences.append(_t(key)
                         .replace("{label}", _t(f"footer.row.{row['code']}").capitalize())
                         .replace("{code}", row["code"])
                         .replace("{reason}", row["reason"] or _t("footer.cli_na_silent")))
    sentences.append(_t("footer.cli_close"))
    return " ".join(sentences)


class MetricRow(TypedDict):
    """One indicator's row in the core or audit table, as a renderer prints it."""
    label: str
    tech: str
    value: str
    band: str
    band_word: str
    meaning: str
    group: str
    maps_to: list[Dimension]


class CulpritRow(TypedDict):
    """One state that limits the grade: proven unbounded, or finite and too wide."""
    file: str
    line: int
    state: str
    verdict: str
    drives_decision: bool
    classes: int


class SilenceSite(TypedDict):
    """One place the reader stopped, and why in the reader's own words."""
    file: str
    line: int
    state: str
    why: str


class ThreadSite(TypedDict):
    """One place shared state is reachable from more than one thread."""
    file: str
    line: int
    kind: str
    symbol: str
    severity: str


class ThreadSurface(TypedDict):
    """The card's view of the thread-safety surface, or nothing when it was not measured."""
    verdict: str
    exposed: int
    review: bool
    blurb: str
    sites: list[ThreadSite]
    sites_more: int


class InterleavingRow(TypedDict):
    """The card's view of interleaving robustness."""
    verdict: str
    blurb: str
    files: list[str]
    files_more: int


class BrokenClause(TypedDict):
    """One L1.21 clause and how many sites broke it."""
    clause: str
    count: int


class ConformityCard(TypedDict):
    """The card's view of L1.21, or nothing when the caller did not ask for it."""
    verdict: str
    value: float | int | str
    detail: str
    broken: list[BrokenClause]
    broken_more: int


class ScopedOut(TypedDict):
    """What the audit did not look at, and why, so a reader can see the denominator."""
    total: int
    reasons: str
    paths: list[str]
    paths_more: int


class ProofRow(TypedDict):
    """One retained proof, with the test source a reader can adopt."""
    layer: str
    language: str
    target: str
    location: str
    blurb: str
    detail: str
    test_source: str
    # What happened when it ran. The source says what was asserted and this says what
    # happened, and one without the other is a claim rather than a proof.
    failure: str


class CoveragePair(TypedDict):
    """The coverage figure that stands beside the testability figure, or why there is none."""
    measured: bool
    value: float | None
    reason: str


def _coverage_pair(results: Panel, ran_tests: bool) -> CoveragePair | None:
    """L1.19's figure, for printing next to the state reading.

    Both numbers were already on the card and they sat pages apart: the grade sentence at
    the top, the coverage figure down in the runtime table, and nothing anywhere saying they
    were different questions. A reader with ninety per cent coverage read the grade as a
    contradiction rather than as the finding.

    None where the suite was never run, which is every card the site publishes. Inventing
    the pairing there would put a blank next to a real number and let a reader take the
    blank for a figure."""
    if not ran_tests:
        return None
    row = results.get("L1.19")
    if not isinstance(row, dict):
        return {"measured": False, "value": None,
                "reason": "the coverage reading did not run"}
    value = row["value"]
    # The band says whether a share was measured, and the value cannot. When the runtime half
    # does not run, L1.19 keeps its static half: the NUMBER of decision points, band n/a. This
    # read any number as a share, and printed an Astro site's 1,443 decision points as "1443.0%
    # of decisions exercised" on a card whose coverage nobody had measured.
    if row["band"] == "n/a" or not isinstance(value, (int, float)):
        return {"measured": False, "value": None, "reason": str(row["details"])}
    return {"measured": True, "value": float(value), "reason": ""}


class ProveLoopRow(TypedDict):
    """What one prove loop reports about its own run, whether or not it kept anything."""
    layer: str
    retained: int
    detail: str


class CardModel(TypedDict):
    """The published scorecard, as the two renderers read it.

    Thirty-eight fields, written by one return statement and read by a Markdown renderer and
    an HTML one. Not `dict[str, object]`, which makes every read an assumption: nothing
    says whether `culprits` is a list or `grade_pct` a number, and twenty of those reads
    index an `object` as far as the checker can see. A field renamed in the builder and
    not in a renderer is a KeyError on the line that prints it, on the run that publishes the
    measurement.

    Several fields are optional in value rather than in presence: `grade` is None when no
    letter could be issued, `paths` when no cover was measured, `honest_code` when the caller
    did not ask for L1.21. Every one of them is always written, and the absence is the value,
    because a renderer must be able to tell "not asked for" from "asked for and empty"."""

    slug: str
    lang: str
    question: str
    status: str
    grade: str | None
    grade_pct: float | None
    ran_tests: bool
    tests_measured: bool
    runtime_rows: list[RuntimeRow]
    headline: str
    basis: str
    census: Census
    census_note: str
    detail: str
    paths: int | None
    band: str
    band_word: str
    testable: str | None
    neutral_count: int
    promiscuous_count: int
    unresolved_count: int
    culprits_heading: str
    culprits_note: str
    culprits: list[CulpritRow]
    culprits_more: int
    silence: Silence | None
    silence_note: str
    compose_note: str
    silence_sites: list[SilenceSite]
    scoped_out: ScopedOut | None
    core: list[MetricRow]
    audit: list[MetricRow]
    thread_surface: ThreadSurface | None
    interleaving_robustness: InterleavingRow | None
    honest_code: ConformityCard | None
    analyzer_version: str
    coverage_pair: CoveragePair | None
    proofs: list[ProofRow]
    prove_loops: list[ProveLoopRow]
    share_text: str


def build_card(slug: str, lang: str, results: Panel, ran_tests: bool,
               analyzer_version: str) -> CardModel:
    """The full scorecard model, identical to the site's. ran_tests=True (the CLI) adds
    the measured runtime metrics (L1.19 coverage, L1.20 determinism); False (the site) omits
    them and the footer says the code was never executed."""
    l18 = results.get("L1.18", ABSENT_INDICATOR)
    band = str(l18["band"])
    # None, not an empty dict. The empty dict was a SECOND spelling of absent, and it was
    # the one that got past every `isinstance(l18b, dict)` guard downstream: the readers
    # then subscripted a result that was never there. Absence has one spelling here.
    # Narrowed once, here, where the state reading comes out of the panel. The check said
    # only "a mapping", which is what the panel already promised, so it narrowed nothing:
    # every read of a field downstream stayed an assumption.
    found = results.get("L1.18b")
    l18b = cast(StateReading, found) if isinstance(found, dict) else None
    counts = l18b["counts"] if l18b else _ZERO
    # The site and CLI are the boundary, so the configured bound is resolved here.
    g = grade_summary(results, UNORDERED_CLASS_BOUND)
    status, pct, grade = g["status"], g["testable_pct"], g["grade"]
    path_cover = results.get("path_cover")
    # The path cover's own record when the panel carries one, and an empty row when it does
    # not. Declared as the row, because the two branches are two shapes and the reads below
    # only ever ask for a value that either may hold.
    pc: Row = dict(path_cover) if path_cover else {}
    # The path-cover figure is coverage of the ENUMERATED state, so on an ungraded card it
    # would be a precise number standing next to a refusal to give one: "1,080 runs cover
    # them all" is a coverage claim over an empty set.
    cover = _int(pc.get("value")) if status != "na" else None
    culprits, culprits_more = _culprits(l18b, status, g["coarse"])
    promiscuous = counts.get("promiscuous", 0)
    core_specs = _CORE_RAN if ran_tests else _CORE_STATIC
    # tests_measured tells the two runtime-CLI cases apart honestly: the suite actually ran
    # and produced a number (Python), versus the CLI tried but the runtime harness does not
    # support this language yet (Rust and the rest), so L1.19/L1.20 read n/a. The footer says
    # which. The site (ran_tests=False) is a third case: it never runs code at all.
    l20 = results.get("L1.20")
    tests_measured = ran_tests and isinstance(l20, dict) and str(l20["band"]) != "n/a"
    # Taken from the harness, never chosen here. A footer naming one cause for every
    # unmeasured run gets it wrong on the first repository that reports one.
    # One row per runtime check, each carrying what it reported. Taken from the row, never
    # chosen here: one footer sentence cannot speak for both rows.
    runtime_rows: list[RuntimeRow] = [
        {"code": code,
         "measured": isinstance(row, dict) and str(row.get("band")) != "n/a",
         "reason": str(row.get("details") or row.get("detail") or "")
                   if isinstance(row, dict) else ""}
        for code, row in ((c, results.get(c)) for c in ("L1.19", "L1.20"))
        if row is not None
    ]
    return {
        "slug": slug, "lang": lang, "question": _t("question"), "status": status, "grade": grade,
        "grade_pct": pct, "ran_tests": ran_tests, "tests_measured": tests_measured,
        "runtime_rows": runtime_rows,
        "headline": "" if status == "na" else _t(f"headline.{status}"),
        "basis": g["basis"], "census": g["census"],
        "census_note": "" if status == "na" else _census_note(g["census"]),
        "detail": _detail(status, g["basis"], promiscuous, cover, counts, g["census"]),
        "paths": cover if status == "can" else None,
        "band": band, "band_word": band_word(band),
        "testable": None if pct is None else f"{pct}%",
        "neutral_count": counts.get("neutral", 0), "promiscuous_count": promiscuous,
        "unresolved_count": counts.get("unresolved", 0),
        "culprits_heading": _t(f"culprits.heading.{status}") if status in _WANT else "",
        "culprits_note": _t(f"culprits.note.{status}") if status in _WANT else "",
        "culprits": culprits, "culprits_more": culprits_more,
        "silence": l18b["silence"] if l18b and isinstance(l18b["silence"], dict) else None,
        "silence_note": _t("silence.note"), "compose_note": _t("compose.note"),
        "silence_sites": _silence_sites(l18b),
        "scoped_out": _scoped_out(l18b),
        "core": _metrics(core_specs, results, "core"),
        "audit": _metrics(_AUDIT, results, "audit"),
        "thread_surface": _thread_surface(lang, results),
        "interleaving_robustness": _interleaving_robustness(results),
        "honest_code": _honest_code(results),
        "analyzer_version": analyzer_version,
        "coverage_pair": _coverage_pair(results, ran_tests),
        "proofs": _proofs(results),
        "prove_loops": _prove_loops(results),
        "share_text": _t(f"share.{status}", slug=slug),
    }


def _copy_for_html() -> dict[str, str]:
    """CARD_COPY with markdown links rendered to <a>, for the template's | safe fields."""
    return {k: _LINK.sub(r'<a href="\2" target="_blank" rel="noopener">\1</a>', v) for k, v in CARD_COPY.items()}


def card_html(card: CardModel) -> str:
    """Render the card via the site's own template + CSS - a standalone page."""
    from jinja2 import Environment, FileSystemLoader, select_autoescape
    env = Environment(loader=FileSystemLoader(str(_TEMPLATES)), autoescape=select_autoescape(["html"]))
    env.globals["copy"] = _copy_for_html()
    fragment = env.get_template("scorecard.html").render(card=card)
    css = _CSS_PATH.read_text()
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>Slop Audit — {card['slug']}</title>"
        f"<style>{css}\nbody{{max-width:860px;margin:2rem auto;padding:0 1.2rem}}</style>"
        f"</head><body>{fragment}</body></html>"
    )


def _silence_sites(l18b: StateReading | None) -> list[SilenceSite]:
    """Every site the analyzer stopped at, with the reason in the reader's words, for the
    HTML card. The model carried `silence` and the template rendered none of it, so the site
    published a grade and named not one place it stopped."""
    sil = l18b["silence"] if l18b else None
    if not isinstance(sil, dict):
        return []
    return [{"file": s["file"], "line": s["line"], "state": s["state"],
             "why": _t("silence.reason." + s["reason"])} for s in (sil.get("sites") or [])]


def _over_what(card: CardModel) -> str:
    """What the graded share was computed over, said in the sentence that carries the share.

    The arithmetic is right and stays: state nobody read is not evidence about this code, so
    folding it into the denominator would charge a repository for this instrument's own
    blindness. What was wrong is that the denominator sat three paragraphs below the number,
    where a quotation leaves it behind.

    Shown on 2026-09-06 on one codebase read by two builds of this tool. 708 locations moved
    out of silence, the testable count rose seventy per cent, the unbounded count rose from
    53 to 88, and the quoted figure did not move to the percentage point: 973 over 1,026 is
    94.83 and 1,659 over 1,747 is 94.96. Two readings that differ by half the codebase and
    read alike in the only line most people see.

    Nothing is added where nothing was undecided. A clause that is always there stops being
    read, and a repository this reader got all the way through has one number and no
    denominator worth printing."""
    decided = card["neutral_count"] + card["promiscuous_count"]
    total = decided + card["unresolved_count"]
    if decided == total:
        return ""
    return f", over the {decided:,} of {total:,} pieces that reached a verdict"


def _silence_lines(card: CardModel) -> list[str]:
    """Every site the analyzer stopped at. On the `na` card this is the whole content: the
    repository was refused a grade because of silence, so the sites ARE the report."""
    sil = card.get("silence")
    if not isinstance(sil, dict) or not sil.get("sites"):
        return []
    return ["", f"## {_t('silence.heading')}", ""] + [
        f"- `{s['file']}:{s['line']}` — `{s['state']}` ({_t('silence.reason.' + s['reason'])})"
        for s in sil["sites"]]


def _verdict_lines(card: CardModel, strip: re.Pattern) -> list[str]:
    """The state verdict and what limits it. Empty on an ungraded card: the grade sentence,
    the capability claim, the three counts and the path-cover figure are all statements about
    state, and an ungraded card is one where no state was read. Printing the counts alone
    would put "0 provably unbounded" under a refusal to grade, which reads as good news."""
    lines: list[str] = []
    if card["basis"] == report.NO_STATE:
        # No percentage. A share of nothing is not a measurement, and the headline said
        # "100% of its state is finitely testable" over zero pieces while the three zeroes
        # sat underneath it as the only thing saying otherwise.
        lines += [f"**Grade: {card['grade']}** — this code keeps no state between calls", ""]
    elif card["grade"] is not None:
        graded = (f"**Grade: {card['grade']}** — {card['grade_pct']}% of its state is "
                  f"finitely testable{_over_what(card)}")
        lines += [graded, ""]
    lines += [card["headline"], "", strip.sub("", card["detail"])]
    if card["grade"] is None:
        # Withheld, which is what the paragraph above says and what the code did not do:
        # the three count lines were appended unconditionally, so an ungraded card rendered
        # "Provably unbounded: 0" under a refusal to grade. Three clean-looking zeroes over
        # state nobody read. Found on 2026-08-20 by rendering an ungraded card, which this
        # repository never produces because it is clean.
        return lines
    lines += ["",
              f"- Finitely testable: {card['neutral_count']}",
              f"- Provably unbounded: {card['promiscuous_count']}",
              f"- Undecided by the analyzer (silence): {card['unresolved_count']}"]
    # Directly under the state counts, where a reader meets the two figures together. They
    # were pages apart, and a reader with a high coverage number read the grade above as a
    # contradiction rather than as the finding.
    pair = card.get("coverage_pair")
    if isinstance(pair, dict):
        if pair["measured"]:
            measured = f"- Decision-space coverage: {pair['value']}% of decisions exercised by the suite"
            lines += ["", measured, "", "> " + strip.sub("", _t("pair.note"))]
        else:
            lines += ["", f"- Decision-space coverage: not measured ({pair['reason']})",
                      "", "> " + strip.sub("", _t("pair.unmeasured")) + "."]
    if card["status"] == "can" and card["paths"]:
        lines.append(f"- {_t('label.practical').split('.')[0]}: {card['paths']:,}")
    # Directly under the counts, because it qualifies those counts. A reader who meets it
    # after the audit table has already read them as the whole story.
    if card["census_note"]:
        lines += ["", "> " + strip.sub("", card["census_note"])]
    if card["culprits"]:
        lines += ["", f"## {card['culprits_heading']}", ""]
        for c in card["culprits"]:
            drives = ", drives a decision" if c["drives_decision"] else ""
            cases = f", {c['classes']} unordered cases" if card["status"] == "coarse" else ""
            lines.append(f"- `{c['file']}:{c['line']}` — `{c['state']}` ({c['verdict']}{cases}{drives})")
        if card["culprits_more"]:
            lines.append(f"- …and {card['culprits_more']} more")
        if card["status"] == "coarse":
            lines += ["", "> " + strip.sub("", _t("culprits.note.coarse"))]
    return lines


def card_markdown(card: CardModel) -> str:
    """The same card as Markdown, for the CLI and agent-facing output."""
    strip = re.compile(r"<[^>]+>")
    lines = [f"# Slop Audit — {card['slug']} ({card['lang']})", ""]
    # Which build made this. A card is a published measurement, and a reader cannot tell
    # whether a number came from the build that fixed L1.13's denominator or the one before
    # it unless the card says so.
    if card["analyzer_version"]:
        lines += [f"_slop-audit-l1 {card['analyzer_version']}_", ""]
    # An ungraded card keeps the checks that WERE measured. Withholding the state verdict is
    # a statement about the state classifier, and god-files, secrets, type escapes and CI were
    # measured by other indicators that the missing state has nothing to do with. The first
    # version of this returned here and printed one paragraph, which threw away eight measured
    # results to avoid publishing the one it did not have.
    lines += [strip.sub("", card["detail"])] if card["status"] == "na" else _verdict_lines(card, strip)
    lines += _silence_lines(card)
    if card["status"] != "na":
        lines += ["", "> " + strip.sub("", _t("compose.note")),
                  "", "> " + strip.sub("", _t("silence.note"))]
    # Named one at a time rather than looped over a variable key. The model knows what
    # `core` and `audit` hold and cannot know what a variable names, which is the whole
    # reason for writing it down: a third group added here would otherwise read as anything.
    for rows, title in ((card["core"], "group.core.title"), (card["audit"], "group.audit.title")):
        if not rows:
            continue
        lines += ["", f"## {_t(title)}", "", "| Check | Value | Band | Counts toward |", "|---|---|---|---|"]
        for m in rows:
            maps = "; ".join(f"{d['dimension']} · {d['frameworks']}" for d in m["maps_to"]) or "—"
            lines.append(f"| {m['tech']} | {m['value']} | {m['band_word']} | {maps} |")
    ts = card.get("thread_surface")
    if ts and ts["verdict"] != "n/a":
        lines += ["", f"## {_t('thread.heading')} — {ts['verdict']}", "", strip.sub("", ts["blurb"])]
        for s in ts["sites"]:
            lines.append(f"- `{s['file']}:{s['line']}` — {s['kind']} ({s['severity']}) `{s['symbol']}`")
        lines += ["", "> " + strip.sub("", _t("thread.note"))]
    ir = card.get("interleaving_robustness")
    if ir:
        lines += ["", f"## {_t('interleaving.heading')} — {ir['verdict']}", "", strip.sub("", ir["blurb"])]
        for f in ir["files"]:
            lines.append(f"- `{f}`")
        if ir["files_more"]:
            lines.append(f"- and {ir['files_more']} more")
        lines += ["", "> " + strip.sub("", _t("interleaving.note"))]
    hc = card.get("honest_code")
    if hc:
        lines += ["", f"## Honest Code conformity (L1.21) — {hc['value']}% ({hc['verdict']})",
                  "", hc["detail"]]
        for entry in hc["broken"]:
            lines.append(f"- {entry['clause']} — {entry['count']} sites")
        if hc["broken_more"]:
            lines.append(f"- and {hc['broken_more']} more clauses")
        lines += ["", ("> The share is over the clauses that were DECIDED. A clause nobody "
                       "could check is outside it, numerator and denominator both, and is "
                       "named above rather than counted as a pass.")]
    loops = card.get("prove_loops") or []
    proofs = card.get("proofs") or []
    if loops:
        lines += ["", f"## {_t('loops.heading')}", "", strip.sub("", _t("loops.note"))]
        for loop in cast(list[ProveLoopRow], loops):
            kept = (f"{loop['retained']} proof(s) retained" if loop["retained"]
                    else "nothing retained")
            said = f": {loop['detail']}" if loop["detail"] else ""
            lines.append(f"- **{loop['layer']}** — {kept}{said}")
    if proofs:
        lines += ["", f"## {_t('proofs.heading')}", "", strip.sub("", _t("proofs.note"))]
        for p in proofs:
            loc = f" (`{p['location']}`)" if p.get("location") else ""
            lines += ["", f"### {p['layer']}: `{p['target']}`{loc}", "", p["blurb"]]
            if p.get("detail"):
                lines.append(f"\n_{p['detail']}_")
            lines += ["", f"```{p['language']}", p["test_source"], "```"]
            if p.get("failure"):
                lines += ["", "It failed like this:", "", "```", p["failure"], "```"]
    lines += ["", "---", "", strip.sub("", footer_for(card))]
    return "\n".join(lines)
