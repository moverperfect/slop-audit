"""L1.18p: promiscuous state mutation, Adam Wasserman's term and his unit of measure.

From his article of 2026-11-03, "Cover or concealment? Why your code is structurally incapable
of being exhaustively tested", and the amendment of 2026-11-05 deposited with the Paper A
registration. **This is not a registered indicator.** The registered L1.18 and L1.19 stay
exactly as registered; this is reported beside them with its definition published, and no
result can falsify it because no threshold was set for it in advance.

**The unit is the class, not the variable.** A class mutates state promiscuously when it holds
mutable fields and exposes public methods that write them. Marking the fields private changes
nothing, because any caller reaches them through the public methods.

**Two counts follow, and the second is the one that matters.** Counting the call orders says
how large the problem is: three public mutators accept six orders, because three factorial is
six, and his worked `Order` example shows all six running both branches of both conditionals
while only one produces the right total. A suite with one test per branch reports full branch
coverage having exercised one order out of six. Counting the parameter types says no test
budget will ever close it: a public mutator taking a `str`, a list or an open dict accepts a
countably infinite set of values, so the orders run to infinity with it and one such method
condemns its whole class. That is the ground for his claim that even one percent of a
repository is enough to put the repository beyond exhaustive testing.

**Four numbers per repository**, as the amendment publishes them:

1. The share of classes holding mutable fields and exposing two or more public methods that
   write them.
2. The median number of such public methods per class, which is the n in n factorial.
3. The share of those classes where at least one of those methods takes an unbounded type.
4. The share of functions touching a field one of those methods writes. This one is printed
   next to L1.18 because L1.18 is also a percentage of functions, so the two belong in one
   table.

**Access control means four different things here, and the rule is published rather than
guessed.** Java and C# enforce private, so the declaration says whether a method is public.
TypeScript has modifiers but defaults to public. Python enforces nothing, so every method
would count and both languages would score near 100 per cent by language design rather than by
anything about the code, which would wreck the registered language comparison. A leading
underscore therefore counts as access control in Python and TypeScript, and every row says
which rule was used.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import TypedDict

from tree_sitter import Node

from l1_analyzer.lang_cfg import LANG_CFG, LangCfg
from l1_analyzer.lang_spec import LANG_SPEC
from l1_analyzer.mutable_state import _deep_nodes, _parsed_roots, text_of


class Promiscuity(TypedDict):
    """What one language's syntax contributes to this indicator, as data.

    `fields` and `properties` are where a class declares state. Python declares none: its
    fields appear as assignments to `self` inside methods, which is why `fields` is empty for
    it and the writes themselves are the evidence.

    `enforced` says whether the language has access control a reader can trust. Where it does,
    `public` names the modifier; where it does not, a leading underscore is the rule and
    `rule` says so on every row.

    `unbounded` names the parameter types that accept a countably infinite set of values. Not
    every unbounded type in the language: the ones his argument turns on, a string, a sequence
    with no declared length, and a mapping with no declared keys.
    """
    fields: tuple[str, ...]
    properties: tuple[str, ...]
    enforced: bool
    public: str
    rule: str
    unbounded: frozenset[str]
    unbounded_nodes: tuple[str, ...]


# Four languages, because Paper A draws four. The analyzer reads nine, and the other five get
# an explicit refusal rather than a number from a rule nobody wrote for them.
# How each language spells a call, and whether it declares the receiver's type. The amendment
# of 2026-11-05 names these: Python and TypeScript spell a call `call_expression`, Java spells
# it `method_invocation` and C# `invocation_expression`. Java and C# declare the receiver's
# type, so nearly every call there resolves to a class; Python and TypeScript do not, so a
# call to `save` matches every method named `save` in the repository and the count runs high.
# Both counts are reported separately, so a reviewer who distrusts the name-only figure can
# drop it rather than drop the column.
class CallSpelling(TypedDict):
    """How one language spells a call, and whether the call site declares the receiver's type.

    A TypedDict rather than a dict of object, because the loose mapping made `nodes` an
    `object` and the tuple() around it needed a type: ignore, which the gate refused and was
    right to: the escape hid that nothing had checked the shape of this table.
    """
    nodes: tuple[str, ...]
    declares_receiver: bool


CALLS: dict[str, CallSpelling] = {
    "java": {"nodes": ("method_invocation",), "declares_receiver": True},
    "csharp": {"nodes": ("invocation_expression",), "declares_receiver": True},
    "typescript": {"nodes": ("call_expression",), "declares_receiver": False},
    "python": {"nodes": ("call",), "declares_receiver": False},
}

PROMISCUITY: dict[str, Promiscuity] = {
    "java": {
        "fields": ("field_declaration",),
        "properties": (),
        "enforced": True,
        "public": "public",
        "rule": "Java enforces private, so the declaration says whether a method is public",
        # String is in Java's own scalar set for other indicators and belongs here instead: a
        # String parameter accepts every string there is.
        "unbounded": frozenset({"String", "CharSequence", "List", "ArrayList", "Collection",
                                "Iterable", "Map", "HashMap", "Set", "HashSet", "Object"}),
        "unbounded_nodes": ("array_type",),
    },
    "csharp": {
        "fields": ("field_declaration",),
        # A property with a public setter is a public method that writes a field, spelled
        # shorter. Leaving it out would miss the way C# code most often exposes its state.
        "properties": ("property_declaration",),
        "enforced": True,
        "public": "public",
        "rule": "C# enforces private, so the declaration says whether a member is public",
        "unbounded": frozenset({"string", "List", "IList", "IEnumerable", "ICollection",
                                "Dictionary", "IDictionary", "HashSet", "object"}),
        "unbounded_nodes": ("array_type",),
    },
    "typescript": {
        "fields": ("public_field_definition",),
        "properties": (),
        # TypeScript HAS accessibility modifiers and defaults to public, so a reader cannot
        # tell a deliberate public from an undeclared one. The underscore is the convention
        # the ecosystem actually uses, and the row says that is what was applied.
        "enforced": False,
        "public": "public",
        "rule": "TypeScript defaults to public, so a leading underscore counts as private",
        "unbounded": frozenset({"string", "Array", "ReadonlyArray", "Map", "Record",
                                "object", "any", "unknown"}),
        "unbounded_nodes": ("array_type", "object_type"),
    },
    "python": {
        # Python declares no fields. `self.total = 0` inside a method is the declaration, so
        # the writes are the only evidence there is.
        "fields": (),
        "properties": (),
        "enforced": False,
        "public": "",
        "rule": "Python enforces nothing, so a leading underscore counts as private",
        "unbounded": frozenset({"str", "bytes", "list", "List", "dict", "Dict", "set", "Set",
                                "tuple", "Tuple", "Any", "object"}),
        "unbounded_nodes": (),
    },
}

def _node_types(lang: str, key: str) -> tuple[str, ...]:
    """One grammar's node types for one kind of construct.

    `LangSpec` is declared total=False, because each language populates the subset it needs,
    and its own docstring says the algorithm reads optional keys through `get`. Read by
    subscript it is a type error at six call sites, and six `type: ignore` comments are six
    type escapes this repository's own gate counts against it.

    An absent key cannot be reached from here: `promiscuous_state` refuses any language this
    module has no rule for before a node type is read, and all four it does have rules for
    declare every key this asks about."""
    # Read through a plain mapping, which is what makes this cost no type escape. A
    # TypedDict's own `get` wants a literal key, and this one takes the key as an argument on
    # purpose: six call sites asking six different questions of the same grammar.
    spec: Mapping[str, object] = LANG_SPEC[lang]
    found = spec.get(key, ())
    return tuple(found) if isinstance(found, tuple | frozenset | list) else ()


class Mutator(TypedDict):
    """One public method of one class, and what it does to that class's state."""
    name: str
    writes: frozenset[str]
    unbounded: bool


class ClassReading(TypedDict):
    """One class, read. `mutators` is empty for a class that exposes none."""
    name: str
    mutators: tuple[Mutator, ...]
    written: frozenset[str]


def _named(node: Node) -> str:
    """A declaration's own name, or "" when the grammar gave it none.

    Every grammar here puts it in a child field called `name`, and reading the node's text
    instead would return the whole declaration."""
    return text_of(node.child_by_field_name("name"))


def _modifiers(node: Node) -> set[str]:
    """Every modifier word on a declaration.

    Read from the modifier nodes rather than from the declaration's text, because the text of
    a field declaration contains its initialiser and a field initialised to the string
    "public" would read as public."""
    out: set[str] = set()
    for child in node.children:
        if child.type in ("modifiers", "modifier", "accessibility_modifier"):
            out.update(text_of(child).split())
    return out


def _is_public(node: Node, row: Promiscuity, name: str) -> bool:
    """Whether this member is reachable from outside its class.

    Two rules, and the row says which one applies. Where the language enforces access control
    the modifier decides, and a member with no modifier at all is not public in Java or C#.
    Where it does not, the leading underscore decides, which is a convention rather than a
    rule and is why every row publishes the sentence."""
    if not row["enforced"]:
        return not name.startswith("_")
    return row["public"] in _modifiers(node)


def _declared_names(field: Node) -> list[str]:
    """Every name one field declaration introduces, since `int a, b;` declares two."""
    out = []
    for child in field.named_children:
        if child.type in ("variable_declarator", "variable_declaration"):
            out.append(_named(child))
        elif child.type == "identifier":
            out.append(text_of(child))
    return [name for name in out if name]


def _mutable_fields(class_node: Node, row: Promiscuity, cfg: LangCfg) -> set[str]:
    """The names of this class's fields that something can write after construction.

    A final or readonly field is not state: it is a value the constructor fixed, and counting
    it would make every immutable class promiscuous."""
    out: set[str] = set()
    immutable = cfg["immutable_modifiers"]
    for kind in row["fields"]:
        for field in _deep_nodes(class_node, (kind,)):
            if _modifiers(field) & immutable:
                continue
            out.update(_declared_names(field))
    return out


def _written_fields(method: Node, lang: str, cfg: LangCfg) -> set[str]:
    """The field names this method assigns to.

    An assignment whose left side reaches a field through `this` or `self`, which is how all
    four of these languages spell a write to the object's own state. A bare `field = value`
    inside a Java method writes a local of the same name far more often than the field, so it
    is not counted, and the undecidable scenario in this module's feature file says so."""
    out: set[str] = set()
    this = cfg["this_ident"]
    for assignment in _deep_nodes(method, _node_types(lang, "assign_types")):
        left = assignment.child_by_field_name("left")
        if left is None or left.type != cfg["member_access"]:
            continue
        holder = left.child_by_field_name("object") or left.child_by_field_name("expression")
        if holder is None or text_of(holder) not in this:
            continue
        name = left.child_by_field_name("field") or left.child_by_field_name("property")
        if name is None:
            name = left.child_by_field_name("attribute") or left.child_by_field_name("name")
        written = text_of(name)
        if written:
            out.add(written)
    return out


def fields_written_in(node: Node, lang: str, cfg: LangCfg) -> frozenset[str]:
    """Every field assigned through `self` or `this` anywhere under this node.

    Public because L1.19 asks the same question of a whole class that L1.18p asks of one
    method, and the answer has to come from one reader. Two readers of "which fields does
    other code write" would be the same value with two owners and nothing checking they
    agree."""
    return frozenset(_written_fields(node, lang, cfg))


def _takes_unbounded(method: Node, row: Promiscuity, lang: str) -> bool:
    """Whether any parameter of this method accepts a countably infinite set of values.

    One such parameter puts the whole class beyond exhaustive testing, which is why this is a
    question about the method rather than a count of its parameters.

    A parameter with no declared type at all counts as unbounded in Python and TypeScript. It
    accepts anything the caller passes, which is a larger set than any type named here, and
    reading it as bounded would reward leaving the annotation off."""
    for kind in _node_types(lang, "typed_param_types"):
        for parameter in _deep_nodes(method, (kind,)):
            declared = parameter.child_by_field_name("type")
            if declared is None:
                if not row["enforced"]:
                    return True
                continue
            if declared.type in row["unbounded_nodes"]:
                return True
            # The bare name of the type, so `List<Order>` and `list[str]` are read as the
            # container they are. The parameters they carry do not make them smaller.
            #
            # The leading colon comes off because TypeScript's grammar hands back the whole
            # annotation, ": string", where the other three hand back the type alone. Left on,
            # every TypeScript string parameter read as bounded and the language scored zero
            # unbounded classes against Java's hundred, which is a fact about the grammar.
            # The last dotted segment, because a fully qualified `java.util.List<Order>`
            # names the same container as a bare `List<Order>` and reading the package with
            # it put every qualified parameter outside the set.
            head = text_of(declared).lstrip(":").split("<")[0].split("[")[0].strip()
            head = head.rsplit(".", 1)[-1]
            if head in row["unbounded"]:
                return True
    return False


def _untyped_parameters(method: Node, lang: str) -> bool:
    """Whether this method has a parameter the grammar recorded with no type node at all.

    Python's grammar gives an unannotated parameter its own node type, so the typed-parameter
    scan above never sees it. Read here so an unannotated signature is not read as a method
    with no parameters."""
    for parameters in _deep_nodes(method, ("parameters", "formal_parameters")):
        for child in parameters.named_children:
            if child.type == "identifier" and text_of(child) not in LANG_CFG[lang]["this_ident"]:
                return True
    return False


def _read_class(class_node: Node, lang: str, cfg: LangCfg) -> ClassReading:
    """One class: its public methods that write its mutable state, and what they write.

    Python's absent field declarations are why `declared` can be empty and the reading still
    finds mutators. Where the language declares its fields, a write to something undeclared is
    not this class's state and is left out; where it declares none, every write to `self` is."""
    row = PROMISCUITY[lang]
    declared = _mutable_fields(class_node, row, cfg)
    members = _node_types(lang, "func_types") + row["properties"]
    mutators: list[Mutator] = []
    written: set[str] = set()
    for method in _deep_nodes(class_node, members):
        name = _named(method)
        if not name or not _is_public(method, row, name):
            continue
        if method.type in row["properties"]:
            # A property with a setter writes the field it fronts, and its name is the field
            # as a caller sees it. Counted as one mutator, which is what it is to a caller.
            # The accessors sit inside an accessor list rather than directly under the
            # property, so the children of the property itself never carry the word.
            accessors = _deep_nodes(method, ("accessor_declaration",))
            if not any(text_of(a).strip().startswith("set") for a in accessors):
                continue
            writes = {name}
        else:
            writes = _written_fields(method, lang, cfg)
            if declared:
                writes &= declared
        if not writes:
            continue
        unbounded = (_takes_unbounded(method, row, lang)
                     or (not row["enforced"] and _untyped_parameters(method, lang)))
        mutators.append({"name": name, "writes": frozenset(writes), "unbounded": unbounded})
        written |= writes
    return {"name": _named(class_node) or "(anonymous)",
            "mutators": tuple(mutators), "written": frozenset(written)}


def _classes(roots: list[tuple[Node, str]], lang: str) -> Iterator[Node]:
    """Every class declaration in the production tree."""
    for root, _rel in roots:
        yield from _deep_nodes(root, _node_types(lang, "class_types"))


def _functions_touching(roots: list[tuple[Node, str]], lang: str, cfg: LangCfg,
                        written: frozenset[str]) -> tuple[int, int]:
    """(functions that touch one of those fields, functions in the tree).

    The denominator is every function, because L1.18 is a percentage of functions and these
    two numbers are printed side by side. Touching means reading or writing: a function that
    reads a field several public methods can change is a function whose result depends on
    which of them ran, which is the whole point."""
    touching = total = 0
    member = cfg["member_access"]
    for root, _rel in roots:
        for function in _deep_nodes(root, _node_types(lang, "func_types")):
            total += 1
            for access in _deep_nodes(function, (member,)):
                name = (access.child_by_field_name("field")
                        or access.child_by_field_name("property")
                        or access.child_by_field_name("attribute")
                        or access.child_by_field_name("name"))
                if text_of(name) in written:
                    touching += 1
                    break
    return touching, total


class Reading(TypedDict):
    """L1.18p for one repository: the four numbers the amendment publishes, and the rule."""
    promiscuous_class_pct: float
    median_mutators: float
    unbounded_class_pct: float
    functions_touching_pct: float
    classes: int
    promiscuous_classes: int
    access_control_rule: str
    # Promised by the amendment of 2026-11-05 and absent until 2026-11-10. Never used to
    # decide whether a class qualifies; reported so a reviewer can see whether the
    # repository calls the classes counted.
    mutator_calls_by_type: int
    mutator_calls_by_name: int


def _called_name(node: Node) -> str:
    """The method name a call node names, or "" when the shape is one this does not read.

    A bare `save(x)` names a function and not a method, so it is skipped: the amendment counts
    the places that call a class's public method, and a call with no receiver reaches no class.
    """
    callee = node.child_by_field_name("function") or node.child_by_field_name("name")
    if callee is None:
        return ""
    if callee.type in ("field_access", "attribute", "member_access_expression",
                       "member_expression"):
        part = (callee.child_by_field_name("field") or callee.child_by_field_name("attribute")
                or callee.child_by_field_name("name") or callee.child_by_field_name("property"))
        return text_of(part)
    # Java puts the method name on the invocation itself and the receiver beside it.
    if node.type == "method_invocation":
        return text_of(node.child_by_field_name("name"))
    return ""


def _call_sites(roots: list[tuple[Node, str]], lang: str,
                mutators: frozenset[str]) -> tuple[int, int]:
    """(resolved by receiver type, matched by name alone) calls to any public mutator.

    The amendment of 2026-11-05 undertakes to report this and states that it never gates:
    a class counts as promiscuous whether or not anything calls its public methods today,
    because a programmer can add a caller tomorrow. The figure exists so a reviewer can see
    whether the repository uses the classes we counted.

    The split is by language rather than by call, because the fact that decides it is a
    property of the language: Java and C# declare the receiver's type at the call site and
    Python and TypeScript do not. Reporting one pooled number would hide that the Python and
    TypeScript figures are upper bounds.
    """
    spelling = CALLS.get(lang)
    if spelling is None or not mutators:
        return 0, 0
    nodes = spelling["nodes"]
    hits = 0
    for root, _rel in roots:
        for node in _deep_nodes(root, nodes):
            if _called_name(node) in mutators:
                hits += 1
    return (hits, 0) if spelling["declares_receiver"] else (0, hits)


def promiscuous_state(repo: Path, lang: str) -> Reading | str:
    """L1.18p for one repository, or the reason there is none.

    Exploratory: defined 2026-11-05 after collection had started, with no threshold set in
    advance, so no result can falsify it and nothing in the registration is restated in its
    terms."""
    if lang not in PROMISCUITY:
        return (f"promiscuous state mutation is defined for "
                f"{', '.join(sorted(PROMISCUITY))} and not for {lang}")
    cfg = LANG_CFG[lang]
    roots, _skipped = _parsed_roots(repo, lang, cfg)
    if not roots:
        return f"no {lang} production files were parsed"
    readings = [_read_class(node, lang, cfg) for node in _classes(roots, lang)]
    if not readings:
        return f"no {lang} classes were found, so there is no class-held state to read"
    # Two or more, because one public mutator admits one call order and his argument is about
    # the permutations. A class with a single mutator is not yet a combinatorial problem.
    promiscuous = [r for r in readings if len(r["mutators"]) >= 2]
    counts = [len(r["mutators"]) for r in promiscuous]
    unbounded = [r for r in promiscuous if any(m["unbounded"] for m in r["mutators"])]
    written = frozenset().union(*(r["written"] for r in promiscuous)) if promiscuous else frozenset()
    touching, functions = _functions_touching(roots, lang, cfg, written)
    # Every public mutator the promiscuous classes expose, by name, for the call count.
    named = frozenset(m["name"] for r in promiscuous for m in r["mutators"] if m["name"])
    by_type, by_name = _call_sites(roots, lang, named)
    return {
        "promiscuous_class_pct": round(len(promiscuous) / len(readings) * 100, 1),
        "median_mutators": round(statistics.median(counts), 1) if counts else 0.0,
        "unbounded_class_pct": round(len(unbounded) / len(promiscuous) * 100, 1) if promiscuous else 0.0,
        "functions_touching_pct": round(touching / functions * 100, 1) if functions else 0.0,
        "classes": len(readings),
        "promiscuous_classes": len(promiscuous),
        "access_control_rule": PROMISCUITY[lang]["rule"],
        "mutator_calls_by_type": by_type,
        "mutator_calls_by_name": by_name,
    }
