"""L1.21: mechanical conformity with the Honest Code principles.

Twenty-two principles, twenty-two subclauses, L1.21.1 through L1.21.22. The numbering is
the Honest Framework's, so a clause number means one thing across every Open Honest
artifact. Two principles have no clause and never will; honest_code_report names them in
every report, because a share over the clauses that exist cannot see a principle nobody
wrote a clause for.

What makes the number worth reading is that it says which clauses it decided. Fifteen are
decidable from a Python syntax tree. Two are questions about a browser and are not
applicable to a Python file at all. One is decidable only in part: a cache is readable, and
whether anyone profiled the query first is not. One is not decidable by anything, ever,
because it is a property of how work is sequenced rather than of code.

A clause nobody could check stays outside the numerator AND the denominator, carrying its
reason. It is never reported as passing. That is the same rule the Silence index follows
and it is the whole reason to trust a conformity share: the score is over the clauses
actually decided, so it cannot be raised by looking away.

The second thing this has to be is FAST. It sits behind a hook that fires on every write,
so it parses one file and runs the clauses as pure functions over the tree. Nothing here starts a
process, reads a second file, or asks the network.
"""

import ast
import re
from collections.abc import Callable
from pathlib import Path
from typing import TypedDict

from l1_analyzer import honest_code_contracts as contracts
from l1_analyzer import honest_code_edges as edges
from l1_analyzer import honest_code_markers as markers
from l1_analyzer import honest_code_references as references
from l1_analyzer import honest_code_rules as rules
from l1_analyzer.boundary import boundary
from l1_analyzer.harness import Reading
from l1_analyzer.honest_code_embedded import Block, Unexamined, unexamined_blocks
from l1_analyzer.honest_code_read import Source, read_tree
from l1_analyzer.honest_code_rules import BROWSER_LANGUAGES, Finding
from l1_analyzer.lang_spec import LANG_SPEC

# Clauses that are ABOUT tests: how many mocks one carries, how much setup a step needs.
# Measured over the test files rather than the production ones, because measuring only
# production left both permanently undecided and two of the nineteen were never checked.
TEST_SCOPED = frozenset({"L1.21.10", "L1.21.15"})

# Every language this reader can parse into a tree. A file in anything else is read as text
# by the two clauses that only need text, and is not applicable to the rest.
_PARSED = frozenset({"python"})

# The door. Every language the shared vocabulary covers has a suffix here, and a test holds
# the two together: a language the vocabulary knows and the door refuses is a port that the
# files it was written for can never reach. A suffix missing from this door turns its
# language into a file no reader here parses, reported before any clause is asked.
# An unknown suffix is refused rather than guessed at, because a tree read with
# the wrong grammar produces findings about a file nobody read.
_SUFFIXES = {
    ".py": "python", ".js": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".html": "html",
    ".java": "java", ".cs": "csharp", ".go": "go", ".rs": "rust",
    ".rb": "ruby", ".c": "c", ".h": "c",
}

# Which languages a clause applies to unless its row says otherwise. Read from the
# vocabulary rather than written out, which is what stopped it being a third copy of the
# same fact: it named Python and the browser three, so a ported clause could have its
# language covered, its file accepted, and its own row still saying it did not apply.
_ALL = frozenset(LANG_SPEC)

# The languages the shared node vocabulary covers. A ported clause can be decided for any
# of them; an unported one is limited to `_PARSED` above.
_VOCABULARY = frozenset(LANG_SPEC)

# What decides each clause. `tree` means a syntax tree decides it; `partly` means half of
# the rule is readable and the checker names the other half; `nothing` means no reading of
# any file at any moment decides it.
_TREE, _PARTLY, _NOTHING = "tree", "partly", "nothing"

# Why a clause was not decided, as a VALUE rather than as prose. `decided: False` was one
# bucket for facts that mean different things: a rule nothing will ever decide, a question
# that did not arise for this file, and a file the audit could not read. The third is a
# failure and the other two are not, and a consumer counting undecided clauses has to be
# able to tell them apart without parsing an English sentence.
#
# Prompted by an adopter finding the same shape in their own reader: it bucketed every
# verdict that was not `fired` into `declined`, so a hook that had just held three files
# displayed as "0 fired (0%)". A third state collapsed into a second reports nothing
# happening about the exact case the instrument exists for.
NEVER, NOT_APPLICABLE, UNREADABLE = "never", "not applicable", "unreadable"
# The file was read, the rule applies to it, and it holds none of what the clause measures.
# The runner had only the two labels above and chose between them by asking whether the
# clause carried a nothing-to-read sentence. That was near enough while One Gherkin Per
# Function read Python's own parser, because the only files it went quiet on were ones it
# genuinely could not read. Porting it made the label false: a JavaScript file with no step
# definitions is read perfectly well, and calling it unreadable claims a gap in the
# instrument that is not there.
NOTHING_TO_READ = "nothing to read"
# Decided somewhere else. A clause reading the whole repository is not undecided when a
# single file cannot settle it: it is answered once, over the tree, and a file-by-file
# reading would report it as a gap in the instrument when the instrument does answer it.
NOT_HERE = "decided over the repository"
UNDECIDED_KINDS = (NEVER, NOT_APPLICABLE, UNREADABLE, NOTHING_TO_READ, NOT_HERE)


# What a clause reads. Two axes, not one: `decides` says whether the RULE is decidable at
# all, and `reads` says what this checker needs in front of it. Conflating them is what let
# seventeen tree clauses run against the empty tree a JavaScript file produces, find
# nothing, and count as holding.
# Three readers, not two, for as long as the port is unfinished.
#
# `_PYTHON_AST` is a clause still written against Python's own parser, so it can be decided
# for Python and nothing else. `_TREE_READER` is a clause read through the shared
# per-language node vocabulary, so it can be decided for every language that vocabulary
# covers. `_TEXT_READER` needs no tree at all.
#
# The middle one is where clauses arrive as they are ported. When none are left in the
# first, that constant and this comment go.
_PYTHON_AST, _TREE_READER, _TEXT_READER = "python-ast", "tree", "text"
# A clause that reads the REPOSITORY rather than one file. References Resolve Statically is
# the case and it is not a quirk: a reference and the thing it names are in different files
# by construction, so a page alone cannot say whether the rule it names exists. The table
# assumed every clause reads one file, which was true for twenty of them and is now false.
_REPOSITORY = "repository"


class Clause(TypedDict):
    """One subclause of L1.21: which principle, what decides it, what it reads, and who
    checks it."""

    code: str
    rule: int
    # The canonical principle this clause measures, as Pnn. The number is the citation and
    # the name below is a copy of the document's current title for it: the canon says a
    # number never changes and a title can be improved, and three were improved on
    # 2026-08-25, which unhooked every clause here from the principle it measures without
    # failing anything.
    principle: str
    name: str
    decides: str
    reads: str
    languages: frozenset[str]
    # The sentence for a clause that found nothing it could read in a file, which is not
    # the same as the question failing to arise. Required of every row and read at two
    # sites, and never declared here: a type checker had not run over this package until
    # 2026-08-29, so nothing said the record and the table disagreed.
    nothing_to_read: str
    # A clause reads one parsed source, or, when `reads` says so, the whole repository. Two
    # signatures, and the record named only the first while one clause took the second, so
    # the odd clause went through unchecked.
    #
    # `...` rather than a union of the two, because `reads` is what says which a clause has
    # and no checker can narrow one field on the value of a sibling. A union would be true
    # and would make every call site an error; this is true and leaves the answer checked,
    # which is where a wrong shape would actually reach a reader.
    check: Callable[..., list[Finding] | None]


class Allowed(TypedDict):
    """One site the author declared an exception, and why.

    Never dropped. An exception nobody can see is indistinguishable from a rule nobody
    checked, which is the thing this instrument is built to name."""

    file: str
    clause: str
    symbol: str
    line: int
    detail: str
    reason: str


class Assessed(TypedDict):
    """One clause after it ran, or the reason it did not."""

    code: str
    # The canonical principle number, carried into the report so a reader can look the
    # finding up in a document whose titles are allowed to change.
    principle: str
    name: str
    decided: bool
    undecided: str
    reason: str
    findings: list[Finding]
    allowed: list[Allowed]
    declared: list[Allowed]










class Assessment(TypedDict):
    """One file, measured against every clause that applies to it."""

    path: str
    language: str
    clauses: list[Assessed]
    conformity: float | None
    band: str
    decided_clauses: int
    unexamined: list[Unexamined]
    unreadable_reason: str


def _clause(rule: int, principle: str, name: str, decides: str,
            check: Callable[..., list[Finding] | None],
            nothing_to_read: str, languages: frozenset[str] = _ALL,
            reads: str = _PYTHON_AST) -> Clause:
    """One row of the table.

    `principle` is the canonical number and `name` is the title that number carries today.
    Both, because a reader needs the title and a citation needs a key the document promises
    not to change. A test compares the pair against the document, so an upstream retitling
    lands here as a failure rather than as a name nobody can find.

    `nothing_to_read` is the sentence for a clause whose check finds nothing it can read in
    a file, where that is NOT the same as the question failing to arise. Clause 15 is the
    case: the rule is a bijection between functions and scenarios, a bijection needs the
    feature files as well as the source, and a file with no step definitions in it told a
    reader "not applicable" when the rule applies to every file in the repository.

    Required, with no default. It had one for about an hour and clause 14 reported it here
    on the next run: a default absorbs the omission, so a row that meant "the generic
    sentence is right for me" could not be told from a row nobody thought about. The empty
    string is passed deliberately by the rows that mean it."""
    return {"code": f"L1.21.{rule}", "rule": rule, "principle": principle,
            "name": name, "decides": decides,
            "nothing_to_read": nothing_to_read,
            "reads": reads, "languages": languages, "check": check}


# The table IS the measure. Adding a principle is adding a row, which is Lookup Polymorphism applied
# to the module that checks Lookup Polymorphism.


CLAUSES: tuple[Clause, ...] = (
    # Ported to the shared vocabulary: decided for every language the spec covers.
    _clause(1, "P01", "Lookup Polymorphism", _TREE, rules.dispatch_chains, nothing_to_read="",
            reads=_TREE_READER),
    _clause(2, "P02", "Pure Functions Over Methods (typed dicts over classes)", _TREE, rules.data_classes, nothing_to_read="",
            reads=_TREE_READER),
    _clause(3, "P02", "Pure Functions Over Methods", _TREE, rules.methods_wearing_a_class, nothing_to_read="",
            reads=_TREE_READER),
    _clause(4, "P03", "I/O at the Boundary", _TREE, edges.io_below_the_boundary,
            reads=_TREE_READER,
            nothing_to_read=(
                "this reader knows no I/O vocabulary for this language, so it had no way to "
                "tell an edge from the interior")),
    _clause(5, "P04", "Composition Over Inheritance", _TREE, rules.inheritance_for_reuse, nothing_to_read="",
            reads=_TREE_READER),
    # The only two that read the file's TEXT, which is why they work on a language this
    # package has no parser for.
    _clause(6, "P05", "DOM as State (DATAOS)", _TREE, rules.client_side_state,
            nothing_to_read="", languages=BROWSER_LANGUAGES, reads=_TEXT_READER),
    _clause(7, "P06", "HTML Attributes Over Imperative DOM Manipulation", _TREE, rules.imperative_dom,
            nothing_to_read="", languages=BROWSER_LANGUAGES, reads=_TEXT_READER),
    _clause(8, "P08", "Typed Exceptions at the Boundary", _TREE, edges.swallowed_exceptions, nothing_to_read="",
            reads=_TREE_READER),
    _clause(9, "P09", "SQL Over Application Caches", _PARTLY, markers.unmeasured_caches,
            nothing_to_read="", reads=_TREE_READER),
    _clause(10, "P10", "Pure Function Assertions Over Mocks", _TREE, contracts.mock_heavy_tests,
            nothing_to_read="", reads=_TREE_READER),
    _clause(11, "P14", "Trust the Contract in the Interior", _TREE,
            contracts.imperative_validation, nothing_to_read="", reads=_TREE_READER),
    _clause(12, "P12", "Context Managers Over Instance State", _TREE, contracts.unscoped_resources,
            nothing_to_read="", reads=_TREE_READER),
    _clause(13, "P13", "Configuration as Parameters", _TREE, rules.hidden_configuration, nothing_to_read="",
            reads=_TREE_READER),
    _clause(14, "P15", "No Implicit Defaults", _TREE, rules.implicit_defaults, nothing_to_read="",
            reads=_TREE_READER),
    _clause(15, "P20", "One Gherkin Per Function", _PARTLY,
            markers.heavy_step_definitions,
            nothing_to_read=(
                "the rule is a bijection between functions and scenarios, and a bijection "
                "needs the feature files as well as the source. This reader sees one file, "
                "so it reads the secondary signal only, the length of a step definition, "
                "and there are none here"),
            reads=_TREE_READER),
    _clause(16, "P22", "Declarative Equivalents Over Framework Lifecycle Hooks", _TREE,
            markers.lifecycle_hooks, nothing_to_read="", reads=_TREE_READER),
    # Reads nothing, and says so. Declaring a reader here named a capability the clause
    # never uses, and the undecided disclosure read that as a port we owe: a JavaScript
    # repository was told this clause "is unported, not silent", promising work that cannot
    # be done. What it decides and what it reads are one answer for this row.
    _clause(17, "P23", "Strangler Pattern for Migration", _NOTHING, rules.strangler_migration,
            nothing_to_read="", reads=_NOTHING),
    _clause(18, "P16", "Dispatch Tables Close Open Input", _TREE, rules.open_dispatch, nothing_to_read="",
            reads=_TREE_READER),
    _clause(19, "P17", "Atomic Test-and-Set Over Check-Then-Act", _TREE, rules.check_then_act, nothing_to_read="",
            reads=_TREE_READER),
    _clause(20, "P18", "Logging Is a Declared Boundary, and an Error Is Returned", _PARTLY,
            edges.undeclared_logging, reads=_TREE_READER,
            nothing_to_read=(
                "nothing here writes a log line through a receiver this reader knows, so "
                "there was no edge to read. A language with no logging convention named in "
                "the vocabulary is undecided rather than clean")),
    # The last two principles to get a clause. A clause short of twenty-two makes "a
    # hundred per cent" a hundred per cent of what we measured, while we publish more
    # than we measured.
    _clause(21, "P07", "References Resolve Statically", _PARTLY, references.unresolved_references,
            reads=_REPOSITORY,
            nothing_to_read=(
                "this file names no template and no class, so there was no emitted "
                "reference here to resolve. A route is passed over wherever it appears: "
                "where a project declares its routes is a convention this reader does not "
                "know, and a guess would report every link in the repository")),
    _clause(22, "P11", "Type Declarations Over Imperative Validation", _PARTLY,
            contracts.copied_constraints, reads=_TREE_READER,
            nothing_to_read=(
                "this file declares no bound for the machinery to enforce, so nothing here "
                "could be a copy of one. A bound declared in a database column, a form "
                "field or another service is outside this file and is not read")),
)

_WHY_NOT = {
    _NOTHING: ("nothing decides this one. It is a property of how work is sequenced over "
               "weeks, and no file carries the sequence of the work that produced it"),
}

_BANDS = ((95.0, "Healthy"), (75.0, "Not Healthy"))

# How an author declares that a clause does not apply at one site. The reason is required:
# a suppression nobody justified is the silent skip this whole instrument exists to name,
# and it has to cost the author a sentence.
_ALLOW = re.compile(r"honest-code-allow:\s*(L1\.21\.\d+)\s*[-\u2014:]+\s*(\S.*?)\s*$")

# How far below the comment the site it covers may sit.
#
# Three lines, not one. A decorator sits between the comment and the def it annotates, and
# every cache clause 9 fires on is decorated by definition, so a shorter reach put the
# declaration out of range of exactly the findings that need one. It still stops well short
# of the next function, or one comment would excuse everything beneath it.
_ALLOW_REACH = 4


def _findings_in(block: Block, text: str) -> list[Finding]:
    """What every clause that reads the shared vocabulary says about one embedded block.

    Only those clauses: the ones written against Python's own parser would be handed a tree
    the runner did not build for this text. A clause that raises on the block is skipped
    rather than reported, because a reader cannot act on this reader's own failure to parse
    something it already said it could parse."""
    # An unnamed block has no clauses to run: nobody knows which language's vocabulary to
    # read it through, which is exactly what the empty name records.
    if block["language"] not in _VOCABULARY:
        return []
    # No extension: a fenced block in a document came from no file.
    source = read_tree(text, block["language"], "")
    source.update({"path": "", "language": block["language"], "text": text,
                   "readable": True, "unreadable_reason": ""})
    found: list[Finding] = []
    for clause in CLAUSES:
        if clause["reads"] != _TREE_READER:
            continue
        found += clause["check"](source) or []
    return [{**f, "line": f["line"] + block["line"] - 1} for f in found]


def read_source_text(text: str, path: str) -> Source:
    """One file's text, parsed into what every clause needs.

    A file that does not parse comes back unreadable rather than empty. A file nobody could
    read is not a file with no violations, and reporting it clean is the exact failure this
    instrument exists to name."""
    # An unknown suffix is its own case, returned here, rather than a default folded into
    # the lookup. Clause 18 flags a `.get(suffix, "")` here and is right to: a default
    # files an input nobody wrote a rule for under an answer written for a different one. Ruff's SIM401 asks for the `.get` back, and the two rules genuinely
    # disagree; this shape satisfies both by naming the unknown case instead of collapsing
    # it.
    suffix = Path(path).suffix
    if suffix not in _SUFFIXES:
        return {"path": str(path), "text": text, "tree": ast.parse(""), "readable": False,
                "language": "",
                "unreadable_reason": f"no reader here parses a {suffix} file"}

    # Named field by field rather than spread from a shared blank. The blank was declared as
    # nothing in particular, so every field of the two sources built out of it was too, and
    # this function's own return type checked neither of them.
    language = _SUFFIXES[suffix]
    source: Source = {"path": str(path), "text": text, "tree": ast.parse(""),
                      "readable": False, "language": language, "unreadable_reason": ""}
    # The shared tree, for every clause already reading the per-language vocabulary. It is
    # built for any language the vocabulary covers, which is what lets a ported clause see
    # a JavaScript file that Python's own parser cannot.
    if language in _VOCABULARY:
        source.update(read_tree(text, language, suffix))
        source["unreadable_reason"] = ""
    if language not in _PARSED:
        # No Python tree, and that is not a failure to read: the clauses that apply here
        # read either the shared tree or the text.
        source["readable"] = True
        return source
    try:
        source["tree"] = ast.parse(text)
        source["readable"] = True
    except SyntaxError as error:
        source["unreadable_reason"] = f"the file does not parse: {error.msg} at line {error.lineno}"
    return source


# honest-code-allow: L1.21.1 - read_source and assess_file are two edges of this module, one obtaining text and one obtaining a file, and each is a name a caller reaches for. Collapsing them puts a mode argument in front of two things nobody calls together
def read_source(path: Path) -> Source:
    """The one function here that touches the filesystem, so every clause below it stays a
    pure function of a tree."""
    path = Path(path)
    return read_source_text(path.read_text(errors="replace"), str(path))


def allowances(text: str) -> dict[int, dict[str, str]]:
    """The exceptions a file declares, keyed by the line the comment sits on.

    Each names one clause and carries the reason it does not apply there. A declaration
    with no reason is not returned at all: a suppression nobody justified is the silent
    skip this instrument exists to name."""
    declared: dict[int, dict[str, str]] = {}
    for number, line in enumerate(text.split("\n"), start=1):
        found = _ALLOW.search(line)
        if found:
            declared.setdefault(number, {})[found.group(1)] = found.group(2)
    return declared


def allowed_reason(finding: Finding, declared: dict[int, dict[str, str]]) -> str:
    """Why this finding was declared an exception, or the empty string.

    The comment may sit on the site's own line or just above it, and no further: a comment
    cannot reach past the thing it was written about."""
    for offset in range(_ALLOW_REACH):
        reasons = declared.get(finding["line"] - offset, {})
        if finding["clause"] in reasons:
            return reasons[finding["clause"]]
    return ""


def applies_to(clause: Clause, source: Source) -> bool:
    """Whether this clause can be decided for this file at all.

    Not applicable is a third answer beside pass and fail. A clause nobody ran is not a
    clause that passed."""
    return source["readable"] and source["language"] in clause["languages"]


def clause_named(code: str) -> Clause:
    """One row of the table, by its code. KeyError rather than a default, so a caller asking
    about a clause nobody wrote down is refused instead of handed a blank row."""
    return next(c for c in CLAUSES if c["code"] == code)


def assess(source: Source) -> list[Assessed]:
    """Every clause, run over one parsed source.

    A clause that could not be decided never carries findings: not applicable and not
    decidable are both silence, and a finding under either would be a claim about something
    nobody read."""
    declared = allowances(source["text"])
    assessed: list[Assessed] = []
    for clause in CLAUSES:
        kind, reason = _skip_reason(clause, source)
        findings = None if reason else clause["check"](source)
        for finding in findings or ():
            # Filled in here, where the path is known. A checker reads a tree and the tree
            # does not know which file it came from.
            finding["file"] = source["path"]
        if findings is None and not reason:
            # A clause that names what it could not read says so, and it is UNREADABLE
            # rather than NOT APPLICABLE: the rule applies and this reader could not see
            # it, which is a gap in the instrument rather than a question that did not
            # arise. Only one of those two is a failure.
            kind = NOTHING_TO_READ if clause["nothing_to_read"] else NOT_APPLICABLE
            reason = clause["nothing_to_read"] or (
                f"not applicable to a {source['language']} file, so nothing here was "
                "checked")
        kept, allowed, by_declaration = _split_withheld(findings or [], declared)
        assessed.append({
            "code": clause["code"], "principle": clause["principle"],
            "name": clause["name"],
            "decided": reason == "", "undecided": "" if reason == "" else kind,
            "reason": reason, "findings": kept, "allowed": allowed,
            "declared": by_declaration,
        })
    return assessed


_DECLARED_REASON = ("a boundary declaration on the function withheld this; the call graph "
                    "inference would otherwise have reported it")


def _split_withheld(findings: list[Finding], declared: dict[int, dict[str, str]]
                    ) -> tuple[list[Finding], list[Allowed], list[Allowed]]:
    """The violations, the sites an allow comment excused, and the sites a boundary
    declaration excused.

    Three lists, because the two suppressions are different acts and a reader has to be
    able to tell them apart: a comment carries a written reason, a declaration carries an
    architectural claim.

    Set apart rather than dropped, and the declaration half was dropped until now. A
    consumer counting suppressions had to infer them from the presence of a decorator, and
    on one real package that inference was wrong three times in four: 62 of 82 markers sat
    on functions this clause would never have spoken about. Only a withheld finding is
    recorded here, so a marker that suppressed nothing costs its package nothing."""
    kept: list[Finding] = []
    allowed: list[Allowed] = []
    by_declaration: list[Allowed] = []
    for finding in findings:
        reason = allowed_reason(finding, declared)
        if reason:
            allowed.append(_withheld(finding, reason))
        elif finding["withheld_by"] == "declaration":
            by_declaration.append(_withheld(finding, _DECLARED_REASON))
        else:
            kept.append(finding)
    return kept, allowed, by_declaration


def _withheld(finding: Finding, reason: str) -> Allowed:
    """One finding that was withheld, and what withheld it."""
    return {"file": finding["file"], "clause": finding["clause"], "symbol": finding["symbol"],
            "line": finding["line"], "detail": finding["detail"], "reason": reason}


def _skip_reason(clause: Clause, source: Source) -> tuple[str, str]:
    """Which KIND of undecided this clause is, and the sentence for a reader.

    The kind is what a consumer buckets on. The sentence is what a person reads, and the
    sentence alone cannot separate three facts that mean different things."""
    if clause["decides"] == _NOTHING:
        return NEVER, _WHY_NOT[_NOTHING]
    if not source["readable"]:
        return UNREADABLE, source["unreadable_reason"] or "the file could not be read"
    # A clause that reads a TREE needs one. Only Python is parsed here, so every tree clause
    # on any other language was running against an empty tree, finding nothing, and counting
    # as holding: a clean bill of health on a file nobody parsed.
    #
    # UNREADABLE rather than NOT APPLICABLE, and the distinction is the point. These clauses
    # DO apply to JavaScript. This reader cannot read it, which is a gap in the instrument
    # rather than a question that did not arise, and only one of those two is a failure.
    if clause["reads"] == _PYTHON_AST and source["language"] not in _PARSED:
        return UNREADABLE, (
            f"this clause is still written against Python's own parser, so it has no way "
            f"to read {source['language']} yet")
    if clause["reads"] == _REPOSITORY:
        return NOT_HERE, (
            "this clause is decided once over the whole repository rather than file by "
            "file, because a reference and the thing it names are in different files, so "
            "one file on its own cannot resolve it")
    if clause["reads"] == _TREE_READER and source["language"] not in _VOCABULARY:
        return UNREADABLE, (
            f"the shared node vocabulary does not cover {source['language']}, so this "
            "clause had no tree to decide it from")
    if source["language"] not in clause["languages"]:
        return NOT_APPLICABLE, (
            f"asks about a browser, and this is a {source['language']} file with no DOM "
            "to keep a second copy of state in")
    return "", ""


def conformity(assessed: list[Assessed]) -> float | None:
    """The share of DECIDED clauses that hold.

    One clause with nine findings is one clause: counting findings would let a single noisy
    rule swamp the other eighteen. A file where nothing could be decided has no conformity
    rather than a perfect one, because a share of nothing is not a hundred percent."""
    decided = [c for c in assessed if c["decided"]]
    if not decided:
        return None
    holding = len([c for c in decided if not c["findings"]])
    return round(holding / len(decided) * 100, 1)


def band_of(share: float | None) -> str:
    """The panel's own bands. An absent share is n/a rather than the worst band, because
    unmeasured is not the same as bad."""
    if share is None:
        return "n/a"
    for floor, name in _BANDS:
        if share >= floor:
            return name
    return "Slop"


def repository_shapes(files: list[tuple[Path, str]]) -> frozenset[str]:
    """Every name this repository declares as a record, a protocol or an exception root.

    A base written in the next file along is the same declaration as one written here, and
    the clause that reads bases could follow the second and not the first: a rule about
    which file a name happens to sit in rather than about inheritance. Two record shapes in
    this package hit it in one afternoon, each needing the same written excuse, which is the
    sign that the shape permits it rather than that two authors were unlucky.

    Repeated until nothing new is admitted, so a chain split across three files is followed
    the same as a chain inside one. Only the whole-repository run can call this; the per-file
    run behind a write hook has no tree to search and reports what it cannot follow."""
    from l1_analyzer.honest_code_read import base_names, first_name, node_text, walk
    from l1_analyzer.honest_code_rules import DECLARED_SHAPES

    bases: dict[str, list[str]] = {}
    for path, text in files:
        # The real path, because the language comes from the suffix. An empty one made every
        # file unreadable and this gathered nothing at all, silently.
        source = read_source_text(text, str(path))
        # Guarded on the fields this reads, not on `readable`. A file whose suffix names no
        # grammar comes back readable and carries no vocabulary, so the flag was true and
        # the next line raised.
        if "spec" not in source or "root" not in source:
            continue
        spec, raw = source["spec"], source["raw"]
        for node in walk(source["root"]):
            if node.type not in spec["class_types"]:
                continue
            name = node_text(node.child_by_field_name("name"), raw) or first_name(node, raw)
            if name:
                bases[name] = base_names(node, spec, raw)
    known = {name for name, parents in bases.items() if set(parents) & DECLARED_SHAPES}
    while True:
        grew = {name for name, parents in bases.items() if set(parents) & known} - known
        if not grew:
            return frozenset(known)
        known |= grew


def assess_file_text(text: str, path: str,
                     shapes: frozenset[str] = frozenset()) -> Assessment:
    """One file's text, measured. This is the pure entry point the hook path uses.

    `shapes` is what the WHOLE repository declares as a record, a protocol or an exception
    root, and only the repository-wide run has it. Empty here rather than absent, because
    the hook path has genuinely searched no tree and its emptiness is the true answer."""
    source = read_source_text(text, path)
    source["repository_shapes"] = shapes
    assessed = assess(source)
    share = conformity(assessed)
    return {
        "path": str(path), "language": source["language"], "clauses": assessed,
        "conformity": share, "band": band_of(share),
        "decided_clauses": len([c for c in assessed if c["decided"]]),
        "unexamined": unexamined_blocks(source, _findings_in),
        "unreadable_reason": source["unreadable_reason"],
    }


def assess_file(path: Path) -> Assessment:
    """One file on disk, measured, with the shapes its own tree declares.

    A path is a tree, which is the difference between this and `assess_file_text` above.
    The clause that reads inheritance excuses a base that is itself a declared record, and
    a base written in the next file along is the same declaration as one written here, so a
    caller that cannot see the sibling reports a record extending a record as sharing an
    implementation.

    This is what the write hook uses, and it must agree with the commit gate about the
    same file. A hook that flags what the gate then clears gives an agent a finding on
    every write that the commit withdraws, which teaches the agent that the hook is
    noise and costs more than the clause is worth.

    The tree is searched from the nearest package or repository root, so the walk is bounded
    by what the file is part of rather than by whatever directory the caller stood in, and
    it is not searched at all for a file that inherits nothing. That is most files, and it
    is what keeps a hook that fires on every write from costing a tree walk every time."""
    path = Path(path)
    text = path.read_text(errors="replace")
    return assess_file_text(text, str(path), shapes_around(path, text))


def shapes_around(path: Path, text: str) -> frozenset[str]:
    """Every record, protocol and exception root declared in the tree this file belongs to,
    or nothing when this file has no base to resolve.

    The early answer is the whole reason this is affordable. Only a base this file cannot
    already account for sends the reader looking outside it, and a tree search settles
    nothing for a file that has none. Two of this package's seventy-six modules have one.

    "Declares a class with a base" was the first version of that test and it was useless:
    every TypedDict is written `class Row(TypedDict)`, so it matched forty-three of the
    seventy-six and paid the walk for most of the package. The bases that matter are the
    ones the clause will still be holding after it has excused the declared shapes and
    followed this file's own hierarchy, which is a question this module already answers.

    Measured on 2026-08-31: the walk costs about a second on this repository, and paying it
    on every write to every file was worse than the finding it prevents.

    The root is the outermost directory above the file that still holds a package marker, or
    the file's own directory when there is none. A repository marker wins over a package
    one, since a base can be declared in a sibling package."""
    if not _bases_from_elsewhere(text, str(path)):
        return frozenset()
    root = _tree_root(path.resolve())
    from l1_analyzer import scope

    read, _skipped = scope._read_text_files(root, frozenset(_SUFFIXES), scope.WHOLE_REPO)
    return repository_shapes(read)


def _bases_from_elsewhere(text: str, path: str) -> bool:
    """Whether any base in this file is one the file cannot account for on its own.

    A base is accounted for when it names a declared shape, when it names a class in this
    file that reaches one, or when it names the class itself. What is left is a name written
    somewhere else, and only that sends the reader out to the tree.

    Read with the same parser and the same two tables the clause uses, so the walk is paid
    exactly when the clause would otherwise have something to say. A file this cannot parse
    pays for the walk, which reaches the clause with the shapes it needs rather than saving
    a second by guessing."""
    from l1_analyzer.honest_code_read import base_names, first_name, node_text, walk
    from l1_analyzer.honest_code_rules import DECLARED_SHAPES, local_declared_shapes

    source = read_source_text(text, path)
    if source["unreadable_reason"]:
        return True
    spec, raw = source["spec"], source["raw"]
    known = DECLARED_SHAPES | local_declared_shapes(source)
    for node in walk(source["root"]):
        if node.type not in spec["class_types"]:
            continue
        name = node_text(node.child_by_field_name("name"), raw) or first_name(node, raw)
        if any(b not in known and b != name for b in base_names(node, spec, raw)):
            return True
    return False


@boundary
def _tree_root(path: Path) -> Path:
    """The directory this file's tree starts at.

    A repository marker first, because a base can be declared in a sibling package and
    stopping at the package would miss it. Failing that, the outermost directory that is
    still part of the same import package, which is what `__init__.py` marks. Failing that,
    the file's own directory: one file with no tree around it is one file."""
    for parent in path.parents:
        if (parent / ".git").exists() or (parent / "pyproject.toml").is_file():
            return parent
    root = path.parent
    while (root / "__init__.py").is_file() and root.parent != root:
        root = root.parent
    return root




def _named_under(repo: Path, path: Path) -> str:
    """One file's name, relative to the repository being audited.

    The same string however the caller spelled the repository. `analyze` reported
    `tools/x/y.py` when handed `.` and `/Users/.../tools/x/y.py` when handed the same
    directory absolutely, and every consumer keys findings on that string, so one file read
    as two and a rule tracked across runs looked like it had moved rather than persisted.

    Relative rather than resolved, because that is the only spelling stable across machines
    as well as across callers. An absolute path also names one file, and names a different
    one on the next machine.

    A path outside the repository keeps the spelling it arrived with. Nothing here produces
    one, and inventing a name for it would be worse than saying what was read."""
    try:
        return path.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError:
        return str(path)


class ConformityRow(Reading):
    """L1.21's row on the panel: an indicator result, and the six readings that say what the
    share left out.

    It is not declared `L1Result`, which is a value, a band and a sentence, while nine
    fields go out on every run. It is built on `Reading`, which is those three, and not on
    `L1Result`, which is `Reading` plus the decision-point count only the coverage
    indicator's static fallback produces. Inheriting from `L1Result` put that count in this
    row's declared fields on 2026-11-12, where nothing writes it, and the test that holds the
    written set against the declared set failed for exactly that reason. A row inheriting a
    field it never writes is a row whose declaration overstates it. The card reads `findings` off it, so under that declaration
    it would be reading a field the row says it does not have.

    Each of the six answers a question the number cannot. `undecided` is the clauses nobody
    could check, which are outside the share in both directions. `allowed` and `declared`
    are the findings a declaration withheld and why. `unreadable_files` and `unexamined` are
    what the reader could not open and what it could not name. Publishing the share without
    them is publishing a percentage of an unstated denominator."""

    findings: list[Finding]
    undecided: list[str]
    allowed: list[Allowed]
    declared: list[Allowed]
    unreadable_files: int
    unexamined: int


def analyze(repo: Path, lang: str) -> ConformityRow:
    """L1.21 over a whole repository.

    A clause is broken for the repository if ANY file breaks it, because one dishonest site
    is what a reader needs to find. Optional in the full audit: every clause over a large
    tree is a cost a caller chooses rather than one imposed on every run."""
    from l1_analyzer import scope

    repo = Path(repo)
    extensions = frozenset(_SUFFIXES)
    # The scope the table gives this indicator, not one named here. A conformance
    # directory holds test doubles, and the table already says those are not
    # production; reaching past it made this the second owner of that fact.
    production, _skipped = scope._read_text_files(
        repo, extensions, scope.PRODUCTION_WITHOUT_CONFORMANCE)
    everything, _also = scope._read_text_files(repo, extensions, scope.WHOLE_REPO)
    produced = {str(path) for path, _text in production}
    tests = [(path, text) for path, text in everything if str(path) not in produced]

    broken: dict[str, list[Finding]] = {}
    decided: set[str] = set()
    # A production clause over a test file would make the score about the suite rather than
    # about the code, and a test clause over a production file has no tests to read.
    declared_exceptions: list[Allowed] = []
    boundary_declarations: list[Allowed] = []
    unreadable = 0
    unexamined_blocks_seen = 0
    # Gathered once, over every file, before any clause runs. A base in another file is the
    # same declaration as a base in this one.
    shapes = repository_shapes(production + tests)
    for read, wanted in ((production, False), (tests, True)):
        for path, text in read:
            assessed = assess_file_text(text, _named_under(repo, path), shapes)
            if wanted is False and assessed["unreadable_reason"]:
                unreadable += 1
            if wanted is False:
                unexamined_blocks_seen += len(assessed["unexamined"])
            for clause in assessed["clauses"]:
                if (clause["code"] in TEST_SCOPED) != wanted or not clause["decided"]:
                    continue
                decided.add(clause["code"])
                declared_exceptions += clause["allowed"]
                boundary_declarations += clause["declared"]
                if clause["findings"]:
                    broken.setdefault(clause["code"], []).extend(clause["findings"])

    # The clauses that read the whole tree, answered once. A reference and the thing it
    # names are in different files, so this is the only place they can be decided at all,
    # and registering one without running it here would leave it deciding nothing anywhere.
    # `over_the_repository`, not `clause`: the loop above binds that name to a clause AFTER
    # it ran, and this one to a clause before it runs. Two shapes under one name in one
    # function, and the second silently shadowed the first.
    for over_the_repository in CLAUSES:
        if over_the_repository["reads"] != _REPOSITORY:
            continue
        over_the_tree = over_the_repository["check"](repo)
        if over_the_tree is None:
            continue
        decided.add(over_the_repository["code"])
        for finding in over_the_tree:
            finding.setdefault("file", "")
        if over_the_tree:
            broken.setdefault(over_the_repository["code"], []).extend(over_the_tree)

    files = production + tests
    never_decided = sorted({c["code"] for c in CLAUSES} - decided)
    # Named, not numbered, and with the reason where there is one to give. A reader shown
    # "Not decided (7): L1.21.9, L1.21.10, ..." cannot tell a clause that found nothing from
    # one that could not be applied to their language at all, and seven of them cannot: they
    # read Python's own parser, so on any other language they never reach the code.
    by_code = {c["code"]: c for c in CLAUSES}
    # Both, because they answer different questions. The name says what was not checked,
    # which a bare number cannot, and the code is what a reader greps for afterwards.
    named_undecided = ", ".join(f"{by_code[code]['name']} ({code})" for code in never_decided)
    # Two reasons, kept apart because they send a reader to different places. An unported
    # clause is work for us. A ported clause whose question the language cannot raise is
    # nothing to do at all, and running the two together would make our backlog look like
    # the reader's problem.
    unported = [code for code in never_decided
                if by_code[code]["reads"] == _PYTHON_AST and lang != "python"]
    undecidable = [code for code in never_decided if by_code[code]["decides"] == _NOTHING]
    cannot_arise = [code for code in never_decided
                    if code not in unported and code not in undecidable]
    if not decided:
        nothing = ("no file here could be measured against any clause, so there is no "
                   "conformity to report. Not decided: " + named_undecided)
        return {"value": "n/a", "band": "n/a", "details": nothing,
                "findings": [], "undecided": never_decided,
                "allowed": declared_exceptions, "declared": boundary_declarations,
                "unreadable_files": unreadable, "unexamined": unexamined_blocks_seen}

    share = round((len(decided) - len(broken)) / len(decided) * 100, 1)
    # The count is stated even when it is zero, and with no conditional anywhere in the
    # sentence. Writing the clause only when there were some published an empty string into
    # `details`, so a reader saw nothing where a reading belongs; spelling the plural with
    # a conditional then published a bare "s" the same way. Both were convictions the
    # vacuity check was right to make, and the repair for each is to stop branching.
    detail = (f"{len(decided) - len(broken)} of {len(decided)} decided clauses hold across "
              f"{len(files)} files. Declared exceptions: {len(declared_exceptions)}. "
              f"{unreadable} file(s) could not be read. "
              f"{len(boundary_declarations)} boundary declaration"
              f"{'' if len(boundary_declarations) == 1 else 's'} withheld a finding. "
              f"{unexamined_blocks_seen} block"
              f"{'' if unexamined_blocks_seen == 1 else 's'} of another language were not "
              "examined. "
              f"Not decided ({len(never_decided)}): " + named_undecided)
    if unported:
        detail += (f". {len(unported)} of those read Python's own parser rather than the "
                   f"shared node vocabulary, so on {lang} they could not reach the code at "
                   "all. They are unported, not silent")
    if undecidable:
        named = ", ".join(by_code[code]["name"] for code in undecidable)
        detail += (f". {named} decides nothing in any language and never will: it is a "
                   "property of how a migration is sequenced over weeks, and no file "
                   "carries the sequence of the work that produced it")
    if cannot_arise:
        detail += (f". The remaining {len(cannot_arise)} read this language and found no "
                   f"question to answer: what each asks about cannot arise in {lang}, which "
                   "is a fact about the language rather than a gap in the reader")
    return {"value": share, "band": band_of(share), "details": detail,
            "findings": [f for group in broken.values() for f in group],
            "undecided": never_decided, "allowed": declared_exceptions,
            "declared": boundary_declarations, "unreadable_files": unreadable,
            "unexamined": unexamined_blocks_seen}
