"""
L1.18 - mutable-state ratio (the "any language" indicator) and the module-mutable /
instance-field enumeration the finite-testability meter reuses.

Split out of indicators.py to keep that module under the god-file line the meter
enforces on itself. Depends only on the shared primitives in indicators (LANG_CFG,
the parser, the boundary readers, band); it never imports back the indicator
computations, so the two modules do not form a cycle.

Corrected in place on 2026-08-15, four defects at once. See
../../../research/amendments/amendment-2026-08-15-l1-18-corrected-ratio.md for the evidence, the rules and
the measured movement. In brief, and each is commented at its site below:

1. The I/O boundary exclusion is GONE. It only ever fired on a literal
   `honest: boundary` comment, so it excluded nothing anywhere; recognising a route
   handler, a database adapter or a CLI entry point by analysis was investigated and
   cannot be done without a per-framework enumeration. The claim is dropped rather
   than faked, and the canon row says so.
2. Every language names its own immutability keywords. The shared default carried
   `let `, which only javascript and go overrode, so a TypeScript module-level
   `let counter = 0` read as immutable while the same line in a .js file read as
   mutable state.
3. Java and C# fields are reached structurally and by bare name. The old scan looked
   at root children and one level below, while a field sits three levels down, and
   the reference walk only counted receiver-prefixed access. Between them, L1.18
   measured how often those authors wrote `this.`, which is a style preference.
4. The ratio is bound-aware. State whose reaching-set the finite-testability
   classifier could bound no longer counts, because a literal-keyed read against a
   closed set is exhaustively testable and an unbounded accumulator is not.

Corrected again on 2026-08-16, one defect, and it is the same shape as the third above.
C reached the member-access arm through two assumptions nobody made for it: the arm
hard-coded `.` as the operator, and `_receiver_names` fell through to an empty set for a
language with no `this` keyword and no Go method receiver. C spells the reach `s->cache`
and has neither, so the arm was dead code and a struct field mutated through a pointer
read as no external state at all. Both are now declared per language, `member_op` and
`receiver_scan`, and a language that names no receiver scan raises. json-c moves from 1.7
Healthy to 34.9 Not Healthy and libuv from 6.1 Healthy to 50.7 Slop, which is the size of
what the arm was not seeing.

STILL WRONG, and stated here rather than left for a reader to find: C's module scan is the
text heuristic, which needs an `=` on the line, so `static int cache[256];` at file scope -
the ordinary C global cache - never enters `module_mutables` and L1.18 reads 0.0 Healthy
over a file whose only state is one. It is the same architectural cause as the receiver gap:
C reached the text scan by omission rather than by decision. Filed as slop-audit-3ti.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TypedDict

from tree_sitter import Node

from l1_analyzer import incomplete
from l1_analyzer.indicators import (
    _BODY_NODE_TYPES,
    LANG_CFG,
    L1Result,
    LangCfg,
    _get_parser,
    _read_source_bytes,
    _with_skipped,
    band,
    parser_for,
)
from l1_analyzer.lang_spec import LANG_SPEC
from l1_analyzer.scope import PRODUCTION
from l1_analyzer.ts_nodes import descendants, refs
from l1_analyzer.ts_nodes import text as _text

# ---------------------------------------------------------------------------
# L1.18 Mutable state ratio (the key "any language" indicator, using tree-sitter)
# Simplified reference implementation. Full production version lives in the
# Paper A replication package with all the bound-literal logic etc.
# ---------------------------------------------------------------------------

# Container literals/constructors whose empty form seeds an accumulator.
# Constructors of MUTABLE containers whose empty form is an accumulator seed.
# frozenset/tuple/bytes are immutable and cannot accumulate, so they are excluded:
# `X = frozenset()` is a constant, not mutable state.
_PY_CONTAINER_CTORS = frozenset({
    "dict", "list", "set", "defaultdict", "OrderedDict", "deque", "Counter", "bytearray",
})


def _py_is_type_expression(n: Node) -> bool:
    """A pure type expression: a bare name, a dotted name, a subscript
    (Iterable[X]), or a `|` union of those. No call, no container literal."""
    if n.type in ("identifier", "attribute", "subscript"):
        return True
    if n.type == "binary_operator":
        op = n.child_by_field_name("operator")
        left, right = n.child_by_field_name("left"), n.child_by_field_name("right")
        return (op is not None and op.text == b"|" and left is not None and right is not None
                and _py_is_type_expression(left) and _py_is_type_expression(right))
    return False


def text_of(node: Node | None) -> str:
    """The source a node covers, and the empty string when there is none.

    Four sites read `node.text.decode(...)` directly. A tree-sitter node's text is optional,
    so each of those four raises on a node the parser produced without one, and none of them
    could have been told apart from a node holding an empty string anyway. This answers the
    same for both, which is what every caller already assumed."""
    if node is None or node.text is None:
        return ""
    return node.text.decode("utf8", errors="ignore")


def _py_is_type_alias(node: Node, rhs: Node | None, type_ctors: frozenset[str]) -> bool:
    """Whether this binding declares a type rather than holding a value.

    The call form is here because `_py_is_type_expression` declines anything with a call in
    it, and `TypedDict("Panel", {...})` is a call that returns a type. The class form of the
    same declaration was never counted, so one declaration read two ways depending on which
    syntax spelled it, and only one of the two can spell a key with a dot in it."""
    annot = node.child_by_field_name("type")
    if annot is not None and text_of(annot).split("[", 1)[0].strip() == "TypeAlias":
        return True
    if rhs is not None and rhs.type == "call":
        fn = rhs.child_by_field_name("function")
        if fn is not None and text_of(fn) in type_ctors:
            return True
    return rhs is not None and _py_is_type_expression(rhs)


def _py_is_empty_container(rhs: Node | None) -> bool:
    """An accumulator seed: {}, [], or set()/dict()/list()/... with no elements."""
    if rhs is None:
        return False
    if rhs.type in ("dictionary", "list"):
        return not rhs.named_children
    if rhs.type == "call":
        fn = rhs.child_by_field_name("function")
        args = rhs.child_by_field_name("arguments")
        if fn is not None and fn.type == "identifier" and text_of(fn) in _PY_CONTAINER_CTORS:
            return args is None or not args.named_children
    return False


def _module_mutables_python(candidates: list[Node], this_idents: frozenset[str] | set[str],
                            type_ctors: frozenset[str]) -> set[str]:
    """Field-based module-global detection for Python. The binding name is read
    from the assignment's `left` field, so string literals and annotation tails
    are never scanned as source. Type aliases are skipped. An uppercase name is a
    constant by convention, unless it is seeded with an empty container, which is
    an accumulator (e.g. `CACHE = {}`), the pattern the indicator exists to catch."""
    mutables: set[str] = set()
    for node in candidates:
        left = node.child_by_field_name("left")
        if left is None or left.type != "identifier":  # skip subscripts, tuples, attributes
            continue
        name = text_of(left)
        # Dunders (__all__, __version__, ...) are module metadata, not state.
        if name in this_idents or (name.startswith("__") and name.endswith("__")):
            continue
        rhs = node.child_by_field_name("right")
        if _py_is_type_alias(node, rhs, type_ctors):
            continue
        if name.isupper():
            if _py_is_empty_container(rhs):
                mutables.add(name)
        else:
            mutables.add(name)
    return mutables


def _module_mutables_by_specifier(candidates: list[Node]) -> set[str]:
    """Rust-style: a top-level binding is mutable state iff its declaration carries
    a `mut` specifier (`static mut counter: i32 = 0`). The name is the declaration's
    `identifier` child, read structurally so the type token is never mistaken for
    the name. `const` and plain `static` are immutable and excluded."""
    mutables: set[str] = set()
    for node in candidates:
        if not any(c.type == "mutable_specifier" for c in node.children):
            continue
        name = next((text_of(c) for c in node.children if c.type == "identifier"), None)
        if name:
            mutables.add(name)
    return mutables




def _deep_nodes(root: Node, node_types: tuple[str, ...]) -> list[Node]:
    """Every node of these types at any depth. Used only for class fields, which is
    why it is not the general candidate collector: a deep walk over a language's whole
    assignment vocabulary would harvest function locals as module state.

    The walk is `ts_nodes.refs`, which is iterative. This held its own recursive copy until
    2026-09-05, and parse-tree depth is set by the file being audited rather than by anyone
    who chose it: the JDK, GraalVM, Seata, the dotnet runtime and Remotion all crashed the
    audit here, which is five of the two hundred largest repositories in the corpus."""
    return refs(root, lambda n: n.type in node_types)


_MODIFIER_TYPES = ("modifiers", "modifier")


def _declared_modifiers(field: Node) -> set[str]:
    """The modifier words on a field declaration. Java wraps them in one `modifiers`
    node and C# repeats a `modifier` node per word; splitting the text of either on
    whitespace reads both without a per-grammar branch."""
    words: set[str] = set()
    for child in field.children:
        if child.type in _MODIFIER_TYPES:
            words |= set(_text(child).split())
    return words


# The class declarations a bare name a field's type mentions could mean. Several, because a
# repository may declare one name twice and a bare name cannot say which was meant.
RepoTypes = dict[str, tuple[Node, ...]]


class FieldFact(TypedDict):
    """What one field declaration says, with the parse tree left behind.

    Three facts decide whether a field is state, and none of them needs a node: whether the
    source fixes the reference, what type the reference names, and whether that type is an
    array. Reading them out once is what lets the closure below run over plain data.

    `names` is empty where the grammar recorded no type at all. That is not "no type", it is
    "a type nobody read", and the rule treats it as able to change for exactly that reason."""
    fixed: bool
    names: str
    array: bool


class RepoClasses(TypedDict):
    """What one repository's own class declarations say, as two sets of names.

    `declared` is every class the tree declares. `changing` is those holding something able
    to change after a constructor has run. Both are facts about the repository, so both are
    settled once, before any file is scored."""
    declared: frozenset[str]
    changing: frozenset[str]


def repo_class_types(roots: list[tuple[Node, str]], cfg: LangCfg) -> RepoTypes:
    """The classes one repository declares, by name, ALL of them under each name.

    Keeping one declaration per name was the first draft, and it decided which one by
    whichever file the walk reached first. junit4 declares `TestClass` twice and
    `ComparisonCompactor` twice, one of each holding a field anybody can write, so the
    answer for a field of that type depended on the order a directory listing came back
    in: the Python and Rust readers walked the 219 files differently and disagreed about
    20 of junit4's 1542 functions.

    So both are kept, and `_fact_can_change` is asked about every field of every one.
    L1.18 matches a field reference by bare name and cannot tell which class was meant,
    and when it cannot tell, it counts. That is the same answer this reader gives a type
    it cannot open at all, and it does not depend on the order anybody read the files."""
    found: dict[str, list[Node]] = {}
    for root, _rel in roots:
        for node in _deep_nodes(root, cfg["class_decl_types"]):
            named = node.child_by_field_name("name")
            if named is not None:
                found.setdefault(_text(named), []).append(node)
    return {name: tuple(nodes) for name, nodes in found.items()}


def class_fields(roots: list[tuple[Node, str]], cfg: LangCfg) -> dict[str, tuple[FieldFact, ...]]:
    """What each declared name holds, read off the tree once.

    Every declaration under one name contributes its fields, so a name two files declare
    carries both lists and changes if either of them does.

    The parse tree is walked here and nowhere after. An earlier draft walked it inside the
    closure instead, once per class per pass, which cost 21.8 seconds on prestodb/presto
    and recomputed the same field list every time the set grew. Separating the reading from
    the deciding is what removes that, and it leaves the decision a function of plain data
    that a test can state without a parser."""
    return {name: tuple(_field_fact(field, cfg)
                        for node in nodes
                        for field in _deep_nodes(node, cfg["field_decl_types"]))
            for name, nodes in repo_class_types(roots, cfg).items()}


def _field_fact(field: Node, cfg: LangCfg) -> FieldFact:
    """One field declaration, reduced to the three facts that decide it."""
    type_node = _declared_type_node(field)
    return {
        "fixed": _reference_is_fixed(field, cfg),
        "names": "" if type_node is None else _bare_type_name(type_node),
        "array": type_node is not None and type_node.type in _ARRAY_TYPES,
    }


def changing_names(fields: dict[str, tuple[FieldFact, ...]],
                   immutable: frozenset[str]) -> frozenset[str]:
    """Which declared classes hold something able to change, closed over the holders.

    A class holding a field the source leaves mutable goes in on the first pass. A class all
    of whose fields are fixed goes in when one of them names something able to change: an
    array, a class already in, or a type the tree does not declare and the language does not
    settle. Each pass can only add names, so the passes repeat until one adds nothing, and
    at that point every holder above a mutable field is in and nothing else is.

    Pure, and it takes no parse tree: the facts arrive as data and the answer is a set of
    names. The set only grows and the names are finite, so it ends without a depth limit.
    Two classes holding each other end outside it, which is right, because neither holds
    anything that changes."""
    declared = frozenset(fields)
    changing: set[str] = set()
    while True:
        found = {name for name, facts in fields.items()
                 if name not in changing
                 and any(_fact_can_change(fact, declared, changing, immutable)
                         for fact in facts)}
        if not found:
            return frozenset(changing)
        changing |= found


def _fact_can_change(fact: FieldFact, declared: frozenset[str],
                     changing: frozenset[str] | set[str],
                     immutable: frozenset[str]) -> bool:
    """Whether the thing one field reaches can change after a constructor has run.

    This is the question `final` does not answer. The keyword fixes the reference; this
    reads what the reference reaches. A field the source leaves mutable can change on its
    own account. So can an array, whatever it holds, since its elements are writable however
    fixed the name is. So can a type the grammar never recorded, because a type nobody read
    is not a type anybody settled, and so can a class already known to change.

    A type on the language's immutable list cannot, and neither can a class the tree declares
    that nothing has put in the changing set. Those two are how a chain of immutable holders
    stays immutable and how two classes holding each other settle.

    Everything else can. That default carries most of the effect on real code: the analyzer
    cannot open `java.sql.Connection`, so it cannot show the reference reaches something
    fixed, and counting the field is the answer that does not claim what it has not read."""
    if not fact["fixed"] or fact["array"] or not fact["names"]:
        return True
    if fact["names"] in changing:
        return True
    if fact["names"] in immutable:
        return False
    return fact["names"] not in declared


def repo_classes(roots: list[tuple[Node, str]], cfg: LangCfg) -> RepoClasses:
    """The two name sets a Java or C# field marked final is decided against."""
    fields = class_fields(roots, cfg)
    return {"declared": frozenset(fields),
            "changing": changing_names(fields, cfg["immutable_types"])}


def _reference_is_fixed(field: Node, cfg: LangCfg) -> bool:
    """Whether the source says this field names the same thing for the object's whole life.

    True for a field carrying final, readonly or const, and true for a C# property with no
    setter, which says the same thing in the other spelling the language offers. This settles
    the REFERENCE and says nothing about what the reference reaches, which is why every
    caller asks about the declared type next."""
    if _declared_modifiers(field) & cfg["immutable_modifiers"]:
        return True
    return not _is_settable(field)


def _declared_type_node(field: Node) -> Node | None:
    """The node carrying a declaration's type, in both grammars.

    Java hangs the type on the field declaration. C# hangs it one level down, on the
    `variable_declaration` inside the field, and hangs it on the declaration itself for a
    property. Asking the node and then asking its children reads all three without a
    per-grammar branch.

    None where the grammar recorded no type."""
    own = field.child_by_field_name("type")
    if own is not None:
        return own
    for child in field.children:
        nested = child.child_by_field_name("type")
        if nested is not None:
            return nested
    return None


# A type whose elements are writable however fixed the reference is.
_ARRAY_TYPES = ("array_type",)


def _bare_type_name(type_node: Node) -> str:
    """A declared type's own name, without its type arguments, its package or its question mark.

    `java.util.List<Order>` reads as `List`, because a list of immutable orders is still a
    list that accepts `add` and `clear`. Dropping the package is what matches a fully
    qualified name against a class the repository declares under its short name. Dropping the
    trailing `?` is what stops C#'s `readonly string? name` reading as state: the grammar
    wraps a nullable in its own node, so the text arrives as `string?` and misses the
    immutable list by one character."""
    first = type_node.child_by_field_name("name")
    text = _text(first) if first is not None else _text(type_node)
    bare = text.split("<")[0].strip().rstrip("?")
    return bare.rsplit(".", 1)[-1]


def _module_mutables_class_fields(root: Node, cfg: LangCfg, classes: RepoClasses) -> set[str]:
    """Java/C#: mutable state is every field not declared final, readonly or const.

    Two things the old scan could not do. It reached only root children and one level
    below, and a field sits at root, class declaration, class body, field declaration,
    so no field ever entered the candidate set; and it required an `=` on the line, so
    `private int total;` was invisible even at the right depth. This walks to any depth
    for field-declaration nodes ONLY, which is what keeps method locals out: both
    languages list a local declaration type in `module_level_assign`, and a deep walk
    over that vocabulary would count every local as external state, an error worse than
    the one being fixed.

    Mutability is read from the declared modifiers rather than guessed from the name's
    casing, because both languages have a keyword for the property and it is already in
    the source. Bare field access is then counted by the identifier arm of
    _count_mutable_refs, which is the other half of this correction: the member-access
    arm sees only `this.x`, and `this.` is optional in both languages."""
    mutables: set[str] = set()
    for field in _deep_nodes(root, cfg["field_decl_types"]):
        fact = _field_fact(field, cfg)
        # A FIXED REFERENCE IS NOT FIXED STATE. `final` settles which object the field
        # names and settles nothing about that object, so the declared type is read before
        # the field is cleared. Measured on 2026-11-08 across 253 repositories, clearing on
        # the keyword alone cost Java 20 median points and C# 11, because the objects a
        # class depends on live in final fields in both languages. See
        # tests/test_final_fields_that_change.py for the jedis case this corrects.
        if not _fact_can_change(fact, classes["declared"], classes["changing"],
                                cfg["immutable_types"]):
            continue
        for name in _declared_names(field):
            if name not in cfg["this_ident"]:
                mutables.add(name)
    return mutables


# The accessor that makes a C# property assignable after construction. `init` is absent on
# purpose: an init-only property can be set while the object is being built and never again,
# which is what `readonly` means for a field.
_SETTER = "set"


def _is_settable(field: Node) -> bool:
    """Whether this declaration can be assigned after the object exists.

    True for anything with no accessor list, which is every field in both languages and
    every construct in every other language that reaches here. A C# property declares its
    accessors, so it is the one shape that can answer no."""
    accessors = [n for n in field.children if n.type == "accessor_list"]
    if not accessors:
        return True
    return any(child.type == _SETTER
               for accessor in accessors
               for declaration in accessor.children
               for child in declaration.children)


def _declared_names(field: Node) -> list[str]:
    """Every name one field or property declaration binds.

    A field carries its names in `variable_declarator` children, one per name, because a
    single declaration may bind several. A C# property has no declarator at all and carries
    its one name in its own `name` field, which is why reading only declarators counted no
    auto-property at all: `public int Count { get; set; }` is state by any definition and was
    state nobody counted."""
    declared = []
    for vd in _deep_nodes(field, ("variable_declarator",)):
        named = vd.child_by_field_name("name") or next(
            (c for c in vd.children if c.type == "identifier"), None)
        if named is not None:
            declared.append(_text(named))
    if declared:
        return declared
    named = field.child_by_field_name("name")
    return [_text(named)] if named is not None else []


def _module_mutables_text(root: Node, cfg: LangCfg, _classes: RepoClasses) -> set[str]:
    """The text heuristic, for the languages with no structural scan yet.

    `const_keywords` is read by direct subscript, with no default. The default it used
    to have was `("const ", "final ", "readonly ", "let ", "val ")`, a union of five
    languages' keywords that no single language uses, and only javascript and go
    overrode it. TypeScript therefore inherited `let ` and classified every
    module-level `let` as immutable. A shared default across languages is the shape
    that permits this: it is silent, it looks like a sensible fallback, and it is
    wrong in a way that only shows up one language at a time."""
    const_keywords = cfg["const_keywords"]
    this_idents = cfg["this_ident"]
    mutables: set[str] = set()
    for node in shallow_candidates(root, cfg["module_level_assign"]):
        for line in _text(node).splitlines():
            if "=" in line and not any(kw in line.lower() for kw in const_keywords):
                parts = line.split("=")[0].strip().split()
                if parts:
                    name = parts[-1].strip("()[]:,")
                    if name and name not in this_idents and not name.isupper():
                        mutables.add(name)
    return mutables


def _module_mutables_python_scan(root: Node, cfg: LangCfg, _classes: RepoClasses) -> set[str]:
    return _module_mutables_python(shallow_candidates(root, cfg["module_level_assign"]),
                                  cfg["this_ident"], cfg["type_constructors"])


def _module_mutables_specifier_scan(root: Node, cfg: LangCfg, _classes: RepoClasses) -> set[str]:
    return _module_mutables_by_specifier(shallow_candidates(root, cfg["module_level_assign"]))


def _module_mutables_c_scan(root: Node, cfg: LangCfg, _classes: RepoClasses) -> set[str]:
    """File-scope declarations in C, read from the parse tree rather than from line text.

    C used the text heuristic, which needs an `=` on the line, so `static int cache[256];`
    declared no state as far as L1.18 was concerned. On the fixture in
    tests/test_module_globals.py the text scan found `counter` and missed `cache`, `buf`,
    `NAME` and `MAX`, while the classifier enumerated all five. Two measures of one file
    disagreeing about what is even a candidate is the defect; the array was the instance.

    A prototype is not state and a function pointer is; `_c_declared_name` tells them apart,
    because the grammar puts `function_declarator` on top of both.

    Known limit, kept deliberately: a declaration carrying a `const` qualifier is excluded
    whole, which is right for `const int MAX = 10` and wrong for `const char *NAME`, where
    const qualifies the pointee and the pointer is still rebindable. That is the same call the
    text heuristic made when it screened the line for `const `, so this change fixes the
    missing-declaration bug without moving the const boundary at the same time.
    """
    const_keywords = tuple(kw.strip() for kw in cfg["const_keywords"])
    names: set[str] = set()
    for node in root.children:
        if node.type != "declaration":
            continue
        if any(c.type == "type_qualifier" and _text(c) in const_keywords for c in node.children):
            continue
        for child in node.children:
            if child.type in _C_DECLARATORS:
                name = _c_declared_name(child)
                if name is not None:
                    names.add(name)
                break
    return names


# The declarator forms a C file-scope declaration can carry. Written out rather than probed
# at runtime, so a form nobody listed is a missing row here and not a silent omission.
_C_DECLARATORS = ("identifier", "init_declarator", "array_declarator", "pointer_declarator",
                  "function_declarator")


def _c_declared_name(declarator: Node) -> str | None:
    """The identifier a C declarator binds, or None when it binds no state.

    A prototype binds none: `void proto(int)` is a `function_declarator` whose own declarator
    is a bare identifier. A function POINTER does bind state, and the grammar makes the two
    easy to confuse, because it puts `function_declarator` on top of both. `void
    (*handler)(int)` reaches its name through a `parenthesized_declarator` holding a
    `pointer_declarator`, and a rebindable pointer is state whatever it points at. I asserted
    the opposite when writing this, that a pointer sat on top, and the grammar said otherwise.

    Returns None rather than raising when no identifier is reachable, because a declaration
    the grammar could not resolve is a fact about the source and not about this table.
    """
    node: Node | None = declarator
    while node is not None and node.type != "identifier":
        if node.type == "function_declarator":
            inner = node.child_by_field_name("declarator")
            if inner is None or inner.type != "parenthesized_declarator":
                return None                      # a prototype, not a variable
            node = next((c for c in inner.children if c.type == "pointer_declarator"), None)
            continue
        nxt = node.child_by_field_name("declarator")
        node = nxt if nxt is not None else next(
            (c for c in node.children if c.type in _C_DECLARATORS), None)
    return _text(node) if node is not None else None


def shallow_candidates(root: Node, assign_types: tuple[str, ...]) -> list[Node]:
    """Top-level assignments, allowing one wrapper: Python nests `x = 0` inside an
    `expression_statement`, so the `assignment` node is a child of a root child.

    Public, and imported by `state_enum`, because it defines WHICH declarations the module
    scan considers. The scan reports only the names it judges mutable, and the coverage
    number needs the ones it judged and declined as well: a binding the reader walked and
    ruled out is read, not missed, and the two are separable only at the candidate list.
    A second walk written to guess the same candidates would drift from this one silently,
    which is the class of defect the coverage number exists to expose."""
    candidates: list[Node] = []
    for node in root.children:
        if node.type in assign_types:
            candidates.append(node)
        else:
            candidates.extend(c for c in node.children if c.type in assign_types)
    return candidates


# Dispatch on the language's declared scan strategy. This replaced a chain of
# `if cfg.get(flag)` tests whose fall-through was the text heuristic, which is how a
# language ended up on a scan nobody chose for it: TypeScript and C reached the text
# path by omission, not by decision, and inherited its shared keyword default with it.
# Every LANG_CFG entry now names its scan, and a missing name is a KeyError here
# rather than a silent default.
# One signature, because one table dispatches them. Four of the five ignore the third
# parameter: only Java and C# decide a field by its declared type, and the alternative to
# an ignored parameter is binding the map into the table behind the caller's back.
_MODULE_SCANS: dict[str, Callable[[Node, LangCfg, RepoClasses], set[str]]] = {
    "python_fields": _module_mutables_python_scan,
    "mutable_specifier": _module_mutables_specifier_scan,
    "class_fields": _module_mutables_class_fields,
    "c_declarations": _module_mutables_c_scan,
    "text": _module_mutables_text,
}


# honest-code-allow: L1.21.1 - _find_module_mutable_names and _receiver_names each dispatch into a different table, and the second reads a per-language key the first does not. What they have in common is being one line long
def _find_module_mutable_names(root: Node, cfg: LangCfg, classes: RepoClasses) -> set[str]:
    """The names in one file that L1.18 treats as external mutable state.

    For Java and C# these are class fields rather than module-level bindings, because
    those two languages have no module scope worth measuring and their state is fields.
    The name is kept for the finite-testability classifier, which reads this function
    for Python only.

    `classes` carries what the repository's own class declarations say, which is what a
    Java or C# field marked final is decided against. Callers in the other seven languages
    pass two empty sets, and they pass them rather than letting them default: a default here
    would let a caller that forgot them get a quietly lower number instead of a type
    error."""
    return _MODULE_SCANS[cfg["module_scan"]](root, cfg, classes)

def _count_mutable_refs(
    body: Node, cfg: LangCfg, module_mutables: set[str], receiver_names: set[str], bounded: set[str]
) -> int:
    """Count references inside a function body to UNBOUNDED external mutable state.

    Handles, per-language via cfg: receiver/member access (self./this./<go
    receiver>.field), Ruby @instance / $global variables, module-level mutable
    globals and Java/C# fields referenced by bare identifier, and Rust/C raw patterns.

    `bounded` is the set of state keys the finite-testability classifier could bound in
    this file, and a reference to one of them does not count. That is the fourth
    correction: counting a reference to outside state whether or not the state can take
    unboundedly many values scores a read keyed by a literal against a closed set
    identically to an unbounded accumulator. The two are not the same
    fact about testability, and the classifier printed on the same panel already told
    them apart while the ratio did not.

    The operator joining receiver to member is read from the language's own config rather
    than assumed. A hard-coded `.` is right in eight of the nine languages and wrong in C,
    where a caller's record is reached as `s->cache`. Together with the receiver gap
    recorded on `_RECEIVER_SCANS`, that makes this arm dead code for C.

    The classifier keys instance state by the same text this walk sees - `self.x`,
    `this.x`, `@ivar`, and the bare field name in Java and C# - so the two vocabularies
    line up without translation. Go and C are the exceptions: Go keys by `<Type>.<field>`
    and C by `<struct tag>.<field>`, while this walk sees `<receiver>.<field>` and
    `<pointer>-><field>`, so no Go or C reference is ever matched as bounded and both keep
    their uncorrected reading on this axis. A key the classifier never enumerated is absent
    from `bounded` and therefore counts, so every gap reads high, never falsely clean.
    """
    count = 0
    member_type = cfg["member_access"]
    member_op = cfg["member_op"]
    instance_field_types = cfg["instance_field_types"]
    raw_mut_patterns = cfg["raw_mut_patterns"]

    for n in descendants(body, "all"):
        text = _text(n)
        if (n.type == member_type and receiver_names
                and any(text.startswith(r + member_op) for r in receiver_names) and text not in bounded):
            count += 1
        if n.type in instance_field_types and text not in bounded:
            count += 1
        if n.type == "identifier" and text in module_mutables and text not in bounded:
            count += 1
        # Raw-text mutable patterns are language-scoped (Rust only). Running them
        # for every language flagged any source that merely contained the strings.
        if raw_mut_patterns and any(p in text for p in raw_mut_patterns):
            count += 1
    return count


def _bounded_state_keys(root: Node, rel: str, lang: str, cfg: LangCfg, immutable_ctors: set[str]) -> set[str]:
    """State keys in one file whose reaching-set the L1.18b classifier could bound.

    Three conditions, all read from the classifier's own finding, and all three needed.
    NEUTRAL is its verdict for state whose partition it bounded; PROMISCUOUS and
    UNRESOLVED both leave the partition unknown, so both keep counting.

    `drives_decision` and a counted partition are the other two, and dropping them is a
    trap this walked into once during implementation. NEUTRAL is also what the
    classifier returns for state that reaches no decision at all - an accumulator that
    is written and returned but never branched on - and its partition is then EMPTY,
    meaning "nothing to cover", not "finitely many classes". Excluding that state
    cancelled the Java and C# field correction exactly where it was needed, because a
    plain field accumulator is precisely that shape. Bounded here means the classifier
    looked at the state, found a decision depending on it, and could count the classes.

    Reusing the classifier rather than writing a second boundedness rule is deliberate:
    two rules for one concept drift, and the ratio would then contradict the classifier
    printed beside it on the same panel. Imported inside the function because
    state_bounds imports from indicators, which imports this module at its foot.
    """
    from l1_analyzer import state_bounds
    read = state_bounds._analyze_file(root, rel, LANG_SPEC[lang], cfg, immutable_ctors)
    return {
        f["state"] for f in read["findings"]
        if f["verdict"] == state_bounds.NEUTRAL and f["drives_decision"] and f["partition"]["counted"]
    }

def _c_function_declarator(func_node: Node) -> Node | None:
    """The `function_declarator` of a C function definition.

    C hangs the name and the parameter list off a declarator chain rather than off the
    definition, and a function returning a pointer wraps that chain in one or more
    `pointer_declarator`s (`struct Store *get(struct Store *s)`). Walking the chain is what
    lets the two readers below agree on which parameters and which name belong to one
    function."""
    declarator = func_node.child_by_field_name("declarator")
    while declarator is not None and declarator.type != "function_declarator":
        declarator = declarator.child_by_field_name("declarator")
    return declarator


def _function_name(node: Node) -> str:
    """The declared name of a function node, in any of the nine languages.

    Eight of them put it on a `name` field. C does not, and reading `name` alone returned
    nothing for every C function - harmless while no C function was ever counted, and a
    silent contract break the moment one was. `mutable_function_names` promises a name for
    every function `analyze_mutable_state` counts, and a C repository would have reported
    two counted functions and zero culprits."""
    named = node.child_by_field_name("name")
    if named is not None:
        return _text(named)
    declarator = _c_function_declarator(node)
    inner = declarator.child_by_field_name("declarator") if declarator is not None else None
    while inner is not None and inner.type != "identifier":
        inner = inner.child_by_field_name("declarator")
    return _text(inner) if inner is not None else ""


def _fixed_receivers(func_node: Node, cfg: LangCfg) -> set[str]:
    """The receiver keyword the language fixes for every function: `self` or `this`."""
    return set(cfg["this_ident"])


def _go_method_receivers(func_node: Node, cfg: LangCfg) -> set[str]:
    """Go names its receiver per method: `func (r *Foo) Bar(...)`. The first parameter_list
    is the receiver list, and a plain function has none, so nothing inside one is read as
    instance access."""
    names: set[str] = set()
    if func_node.type != "method_declaration":
        return names
    for child in func_node.children:
        if child.type == "parameter_list":
            for decl in child.children:
                if decl.type == "parameter_declaration":
                    names.update(_text(part) for part in decl.children if part.type == "identifier")
            break  # first parameter_list is the receiver
    return names


def _c_pointer_receivers(func_node: Node, cfg: LangCfg) -> set[str]:
    """C's receivers: the pointer parameters of this function.

    C has no receiver keyword and no receiver declaration, and that absence is why this
    arm was dead. A C function reaches state it does not own by being handed a pointer to
    the record that holds it, so the pointer parameters are the names through which a
    caller's state is read and written, and `s->cache` inside `void put(struct Store *s,
    ...)` is the same fact about testability as `self.cache` inside a Python method.

    Parameters only, never a local pointer. A pointer a function mallocs and fills is state
    that function owns for its own lifetime, and counting it would read local work as
    external state. A `const` pointer parameter is counted with the rest, because every
    other language counts a READ of outside state as a reference too.

    The limit worth naming: this counts the reach, not what is on the other end of it. A
    pointer to a caller's stack struct and a pointer to a process-wide singleton are one
    node type here, and separating them needs the points-to analysis this reader does not
    do. So C reads high on this axis rather than clean, which is the direction a measure
    that cannot see is allowed to be wrong in."""
    declarator = _c_function_declarator(func_node)
    if declarator is None:
        return set()
    params = next((c for c in declarator.children if c.type == "parameter_list"), None)
    if params is None:
        return set()
    names: set[str] = set()
    for decl in params.children:
        if decl.type != "parameter_declaration":
            continue
        inner = decl.child_by_field_name("declarator")
        if inner is None or inner.type != "pointer_declarator":
            continue
        while inner is not None and inner.type == "pointer_declarator":
            inner = inner.child_by_field_name("declarator")
        if inner is not None and inner.type == "identifier":
            names.add(_text(inner))
    return names


# Dispatch on the receiver scan the language DECLARES, for the same reason _MODULE_SCANS
# dispatches on the module scan it declares. What stood here was `if this_ident: return it`
# followed by a Go-shaped `if`, whose fall-through was the empty set. C took that
# fall-through: it has no `this` keyword and no `method_declaration`, so it reached "this
# function has no receiver" by omission rather than by anyone deciding it, and with no
# receiver the member-access arm of _count_mutable_refs cannot fire at all. A C struct field
# mutated through a pointer therefore counted as no external state on any repository ever
# audited, and L1.18 reported 0.0 Healthy over it. A language that names no scan is now a
# KeyError here rather than a silent nothing.
_RECEIVER_SCANS: dict[str, Callable[[Node, LangCfg], set[str]]] = {
    "fixed": _fixed_receivers,
    "go_method_receiver": _go_method_receivers,
    "c_pointer_params": _c_pointer_receivers,
}


def _receiver_names(func_node: Node, cfg: LangCfg) -> set[str]:
    """Names that denote the state-holding record this function reaches into."""
    return _RECEIVER_SCANS[cfg["receiver_scan"]](func_node, cfg)

# There is no I/O boundary exclusion, and its absence is the point.
#
# The canon promised to exclude route handlers, database adapters and CLI entry
# points. What was implemented was a comment marker, `honest: boundary`, that a
# function had to carry. It fired on no repository that had not adopted this
# project's private marker, which is every audited repository, so the exclusion was
# documented, implemented and inert.
#
# Doing it by analysis was investigated on 2026-08-15 across seven local trees
# (5,210 files, 77,576 functions) and the six pinned corpus repositories, and it
# cannot be done. A route-handler decorator list reaches 7.2% of production functions
# locally and 0% of the corpus, and its match keys are variable names the developer
# invents (`router.get`, `app.get`, `test_app.get` all appear, and `.patch` cannot
# separate `@router.patch` from `@mock.patch`). "Database adapter" has no syntactic
# signature at all: one measured module holds 53 adapters and 6 pure functions with
# nothing distinguishing them. "CLI entry point" had no marker whatsoever; every one
# was an undecorated `main()`. The framework-agnostic alternative, "the function calls
# an I/O primitive", measured 45% false positives at usable recall and 0% recall on
# that adapter module at usable precision, and it reads dict-lookup dispatch as I/O.
#
# So the claim is dropped rather than faked. The marker went with it, because an
# exclusion the subject opts into is an exclusion the subject controls, and this
# indicator's primary consumer is an AI that optimises what it is told to optimise.
# The consequence is disclosed rather than hidden: L1.18 is inflated by the whole I/O
# layer of every codebase it measures, and always was. The canon row now says so.


def _count_file_functions(
    root: Node, cfg: LangCfg, module_mutables: set[str], bounded: set[str]
) -> tuple[int, int]:
    """Pure per-file walk: return (total functions, functions touching unbounded
    external mutable state). Module-level (not a loop closure) so it binds no caller
    state. No function is excluded from the denominator; see the boundary note above."""
    total = 0
    touching = 0
    for n in descendants(root, "all"):
        if n.type not in cfg["function_types"]:
            continue
        total += 1
        body = next((c for c in n.children if c.type in _BODY_NODE_TYPES), None)
        if body is None:
            continue
        receivers = _receiver_names(n, cfg)
        if _count_mutable_refs(body, cfg, module_mutables, receivers, bounded) > 0:
            touching += 1
    return total, touching


def _parsed_roots(repo: Path, lang: str, cfg: LangCfg) -> tuple[list[tuple[Node, str]], int]:
    """Every production file of this language, parsed once, with its repo-relative
    path. One reader for the ratio and the two name-listing helpers, so the three
    cannot drift into scanning different file sets."""
    files, skipped, _test_lines = _read_source_bytes(repo, cfg["extensions"], scope=PRODUCTION)
    roots: list[tuple[Node, str]] = []
    for path, src in files:
        rel = str(path.relative_to(repo)) if (repo in path.parents or path == repo) else str(path)
        roots.append((parser_for(path.suffix, lang).parse(src).root_node, rel))
    return roots, skipped


def _immutable_ctors_for(lang: str, roots: list[tuple[Node, str]]) -> set[str]:
    """The repo's immutable constructors, which the classifier needs before it can
    resolve a Python constant built by one. Two passes, matching the classifier's own
    contract: a constant built by a function defined in another file cannot be resolved
    until every file has been seen. Empty for every other language, which is what the
    classifier itself does."""
    if lang != "python":
        return set()
    from l1_analyzer import state_bounds
    ctors: set[str] = set()
    for root, _rel in roots:
        ctors |= state_bounds._collect_immutable_ctors(root)
    return ctors


def analyze_mutable_state(repo: Path, lang: str) -> L1Result:
    """L1.18: percentage of functions that reference unbounded external mutable state."""
    if lang not in LANG_CFG:
        return {"value": "n/a", "band": "n/a", "details": f"no tree-sitter config for {lang}"}
    cfg = LANG_CFG[lang]
    roots, skipped = _parsed_roots(repo, lang, cfg)
    immutable_ctors = _immutable_ctors_for(lang, roots)
    # Settled across the whole tree before any file is scored, because a field marked final
    # is decided by reading the class its type names and that class is rarely in the same
    # file.
    classes = repo_classes(roots, cfg)

    total_funcs = 0
    mutable_funcs = 0
    for root, rel in roots:
        module_mutables = _find_module_mutable_names(root, cfg, classes)
        bounded = _bounded_state_keys(root, rel, lang, cfg, immutable_ctors)
        file_total, file_mutable = _count_file_functions(root, cfg, module_mutables, bounded)
        total_funcs += file_total
        mutable_funcs += file_mutable

    ratio = incomplete.ratio(mutable_funcs, total_funcs, "L1.18 unbounded mutable state",
                             f"no function was enumerated in {lang}, so the share of them touching "
                             "unbounded state is absent, not zero")
    return {
        "value": round(ratio, 1),
        "band": band(ratio, 15, 40, higher_is_better=False),
        "details": _with_skipped(
            f"{mutable_funcs}/{total_funcs} functions reference unbounded external mutable state ({lang})", skipped),
    }


def _file_mutable_names(
    root: Node, cfg: LangCfg, module_mutables: set[str], bounded: set[str]
) -> list[str]:
    """Names of the functions in one file that L1.18 counts as touching unbounded
    external mutable state. Same predicate as _count_file_functions (module-level so it
    binds no caller state), only it keeps the names instead of a tally."""
    names: list[str] = []
    for n in descendants(root, "all"):
        if n.type not in cfg["function_types"]:
            continue
        body = next((c for c in n.children if c.type in _BODY_NODE_TYPES), None)
        if body is None:
            continue
        receivers = _receiver_names(n, cfg)
        if _count_mutable_refs(body, cfg, module_mutables, receivers, bounded) > 0:
            nm = _function_name(n)
            if nm:
                names.append(nm)
    return names


def mutable_function_names(repo: Path, lang: str) -> list[str]:
    """L1.18's culprits by name: functions that reference external mutable state.

    Additive, read-only. A name appears here iff analyze_mutable_state counts that
    function (identical _count_mutable_refs predicate), so this never moves L1.18's
    value or band. Exists so the behavioural suite can assert *which* function is
    flagged instead of fabricating the answer."""
    if lang not in LANG_CFG:
        return []
    cfg = LANG_CFG[lang]
    roots, _skipped = _parsed_roots(repo, lang, cfg)
    immutable_ctors = _immutable_ctors_for(lang, roots)
    classes = repo_classes(roots, cfg)
    names: list[str] = []
    for root, rel in roots:
        module_mutables = _find_module_mutable_names(root, cfg, classes)
        bounded = _bounded_state_keys(root, rel, lang, cfg, immutable_ctors)
        names.extend(_file_mutable_names(root, cfg, module_mutables, bounded))
    return names


def module_mutable_names(repo: Path, lang: str) -> set[str]:
    """The module-level bindings L1.18 treats as mutable state. A binding is a
    *bound literal* (a constant, a frozen dispatch table) exactly when it is
    absent from this set. Additive, read-only; never affects L1.18's number."""
    if lang not in LANG_CFG:
        return set()
    cfg = LANG_CFG[lang]
    parser = _get_parser(lang)
    files, _skipped, _test_lines = _read_source_bytes(repo, cfg["extensions"], scope=PRODUCTION)
    parsed = [(parser.parse(src).root_node, str(path)) for path, src in files]
    classes = repo_classes(parsed, cfg)
    out: set[str] = set()
    for root, _rel in parsed:
        out |= _find_module_mutable_names(root, cfg, classes)
    return out
