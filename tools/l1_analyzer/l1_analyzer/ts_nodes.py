"""The tree-sitter node accessors every analysis module needs.

They lived inside state_bounds, which meant a second module that wanted `text` either
imported a private name across a module boundary or wrote its own copy. Both happened.
Two copies of a one-line accessor are harmless until one of them learns something the
other does not, and `same` is exactly that case: node identity has a rule (compare ids,
never `is`) that a re-implementation gets wrong on the first try.

Nothing here knows what a state is or what a partition is. These read a parse tree.
"""

from __future__ import annotations

from collections.abc import Callable
from operator import attrgetter

from tree_sitter import Node

from l1_analyzer.lang_spec import LangSpec

_CHILD_LISTS: dict[str, Callable[[Node], list[Node]]] = {
    "all": attrgetter("children"),
    "named": attrgetter("named_children"),
}


def descendants(scope: Node, children: str) -> list[Node]:
    """Every node under `scope`, `scope` included, in source order.

    The walk this package writes over and over. Twenty-two functions across fourteen modules
    each held their own copy on 2026-09-05, every one of them recursive, and every one of
    them therefore had a depth ceiling set by the file being audited rather than by anyone
    who chose it. Python's is a thousand frames, and five of the two hundred largest
    repositories in the corpus crashed on it. What reached the person running it was not a
    repository the tool could not read: it was a traceback, and the whole panel died with
    it.

    `children` says which child list to walk. "all" reaches punctuation and every other
    anonymous token; "named" reaches only the nodes the grammar gives a name, which is what
    a rule about syntax asks for and what a rule about text does not. Written as two
    functions for about ten minutes, until this repository's own clause 1 said they were one
    shape with one name erased, which they were.

    Subscripted rather than defaulted, twice over. A caller has to say which walk it wants,
    because the two answer differently and the quiet choice would be whichever the last
    author needed. And an unknown word raises here rather than falling back, so a typo is a
    stack trace at the call rather than a silently narrower reading.

    Children go on reversed so they come off in source order, because a stack pops last in
    first out and callers read the first match as the declaration."""
    take = _CHILD_LISTS[children]
    out: list[Node] = []
    stack = [scope]
    while stack:
        node = stack.pop()
        out.append(node)
        stack.extend(reversed(take(node)))
    return out


def refs(scope: Node, predicate: Callable[[Node], bool]) -> list[Node]:
    """Every node under `scope` matching `predicate`, in pre-order, which is source order.

    An explicit stack, not recursion. Parse-tree depth is set by the file being audited,
    which is unbounded input, so a walk that recurses once per level has a ceiling nobody
    chose. Python's is a thousand frames. On 2026-09-05 five of two hundred repositories
    crashed here, and they were the five largest: the JDK, the dotnet runtime, GraalVM,
    Seata and Remotion. The instrument could not read the codebases its claim is about.

    Children go on reversed so they come off in order. A stack pops last in first out, and
    the promise above is source order: a caller reading the first reference as the
    declaration would otherwise get the last one."""
    out: list[Node] = []
    stack = [scope]
    while stack:
        node = stack.pop()
        if predicate(node):
            out.append(node)
        stack.extend(reversed(node.children))
    return out


def local_refs(scope: Node, predicate: Callable[[Node], bool], stop: tuple[str, ...]) -> list[Node]:
    """Like `refs`, but never descends into a nested record. An inner class owns its own
    fields and is analysed as its own scope, so the enclosing class must not harvest the
    inner class's state, which would count it twice.

    An explicit stack, for the reason `refs` gives above: parse-tree depth is the audited
    file's business and a recursive walk has a ceiling nobody chose. Children go on reversed
    so they come off in source order.

    The root is exempt from `stop` because the scope handed in IS a record, and a walk that
    refused to enter it would return nothing."""
    out: list[Node] = []
    stack = [(scope, True)]
    while stack:
        node, is_root = stack.pop()
        if not is_root and node.type in stop:
            continue
        if predicate(node):
            out.append(node)
        stack.extend((child, False) for child in reversed(node.children))
    return out


def text(node: Node | None) -> str:
    return node.text.decode("utf8", errors="ignore") if node is not None and node.text else ""


def field(node: Node | None, name: str | None) -> Node | None:
    return node.child_by_field_name(name) if node is not None and name else None


def same(a: Node | None, b: Node | None) -> bool:
    """Node identity by id. child_by_field_name returns a fresh wrapper each call, so `is`
    is unreliable; compare the stable node id instead."""
    return a is not None and b is not None and a.id == b.id


def first_named(node: Node | None) -> Node | None:
    return next((c for c in node.children if c.is_named), None) if node is not None else None


def arg_value(node: Node | None) -> Node | None:
    """Unwrap a C# `argument` wrapper to the expression it carries."""
    if node is not None and node.type == "argument":
        return first_named(node)
    return node


# --- readers that need one grammar's vocabulary ---------------------------------
#
# These still know nothing about state or partitions: they read a parse tree through a
# LangSpec, which is a table of node types and field names. They live here because two
# modules need them and state_bounds_filters cannot import state_bounds without a cycle.
# One copy of `is_lvalue` is the point: a re-implementation gets Go's expression_list
# wrapper wrong on the first try, and a wrong answer there reads a write as a read.


def sub_named(subscript: Node) -> list[Node]:
    return [c for c in subscript.children if c.is_named]


def sub_collection(subscript: Node, sp: LangSpec) -> Node | None:
    """The collection being indexed. Rust's index_expression has no fields, so the
    collection is the first named child; other grammars name it."""
    if sp["sub_positional"]:
        named = sub_named(subscript)
        return named[0] if named else None
    return field(subscript, sp["sub_value"])


def sub_key(subscript: Node, sp: LangSpec) -> Node | None:
    """The key/index node of a subscript. Rust indexes positionally (second named
    child); C# wraps the key in a bracketed_argument_list; others name it."""
    if sp["sub_positional"]:
        named = sub_named(subscript)
        return named[1] if len(named) > 1 else None
    idx = field(subscript, sp["sub_index"])
    if idx is not None and idx.type == "bracketed_argument_list":
        return arg_value(first_named(idx))
    return idx


def written_in_place(node: Node | None, sp: LangSpec) -> Node | None:
    """The operand `node` writes where it stands, or None when `node` writes nothing.

    `n++`, `++n`, `c.n++` and `@xs << x` are one runtime step spelled four ways, and not one
    of them involves an assignment node, so `assign_types` cannot reach any of them. The
    reference is mutated in place and the node also PRODUCES a value, which is why this
    returns the operand rather than a verdict: the caller decides what the produced value
    then does.

    The operator is checked and not only the node type, because two grammars reuse the node
    for things that write nothing: C# spells the null-forgiving `x!` as a
    postfix_unary_expression and `!b` as a prefix one, and Ruby spells every binary operator
    it has as `binary`. A node type carrying an operator this language did not declare comes
    back None, so a shift into a variable is not read as an append.

    The operand is the declared assignment TARGET field where the node has one (Ruby's
    `binary` names `left`) and the first named child where it does not (nothing else in the
    table names a field). Both reach the same place; the field is preferred because a
    grammar that named it meant it."""
    if node is None or node.type not in sp["write_in_place_ops"]:
        return None
    ops = sp["write_in_place_ops"][node.type]
    if not any(not c.is_named and text(c) in ops for c in node.children):
        return None
    return field(node, sp["assign_left"]) or first_named(node)


def is_opaque_unary(node: Node | None, sp: LangSpec) -> bool:
    """`node` is a unary operator this language does NOT let a value pass through.

    Go's `<-ch` is a `unary_expression`, exactly as `-x` and `!b` are, and unary_expression
    is declared a transparent wrapper. So a channel receive walked through as if the channel
    itself flowed onward, when what actually happens is that an element is consumed. Only the
    operator separates the two, which is why the whole node type cannot simply be dropped
    from the wrapper list: that would take `-x` with it."""
    if node is None or node.type not in sp["unary_types"]:
        return False
    return text(field(node, "operator")) in sp["opaque_unary_ops"]


def bare_condition(node: Node | None, sp: LangSpec) -> Node | None:
    """The condition of a branch that holds it POSITIONALLY, or None.

    Two positional forms, because two grammars need different ones. An INDEX names which
    named child is the condition, which is what Python's ternary needs. The first-named-child
    rule with an exclusion list is what Go's `for` needs.

    Go's `for` is the only one in the table. It gives its condition no field at all -
    `for_statement` names only `body` - so reading `branch_cond` there returns nothing
    however the node type is declared, and `for p.running {}` was a loop on a bool field that
    no row could see. The condition is the first named child that is not one of the types the
    spec excludes, which is what tells the three real forms apart: `for {}` has only a body,
    `for k := range m {}` has a range clause, and `for i := 0; c; i++ {}` has a for_clause
    that names its own condition field."""
    if node is None:
        return None
    # An INDEX first, for a node that holds its condition positionally but not first.
    # Python's `X if C else Y` reads as [X, C, Y], so the first-named-child rule below
    # would take the consequence and test the value being returned.
    index = sp["cond_at_index"].get(node.type)
    if index is not None:
        kids = node.named_children
        return kids[index] if len(kids) > index else None
    if node.type not in sp["bare_cond_types"]:
        return None
    excluded = sp["bare_cond_types"][node.type]
    return next((c for c in node.named_children if c.type not in excluded), None)


def mutable_alias_value(node: Node | None, sp: LangSpec) -> Node | None:
    """The value `node` hands out as a MUTABLE alias, or None when it hands out none.

    `let r = &mut self.v; r.push(1);` writes the field through a local whose name has no
    relation to it. Every rule in this analyzer argues from where a piece of state's OWN
    references sit, and from that line on there is a write those references do not contain,
    so no such rule is sound about it any more.

    The marker is checked and not the node type, and that is the whole of the reading: Rust's
    `reference_expression` is on the transparent-wrapper list because `&self.v` genuinely is
    a wrapper - a shared borrow cannot be written through. Only the `mutable_specifier`
    separates the two, and it is a child rather than a field."""
    if node is None or node.type not in sp["alias_types"]:
        return None
    if not any(c.type == sp["alias_marker"] for c in node.children):
        return None
    return field(node, sp["alias_types"][node.type])


def hidden_names(scope: Node, sp: LangSpec) -> frozenset[str]:
    """Every name that appears inside a region this grammar leaves unparsed, under `scope`.

    Rust's `macro_invocation` swallows its arguments into a `token_tree`:
    `format!("{}", self.v.len())` holds no field_expression and no call_expression, and the
    flat token sequence does not even keep the field name attached to `self`. So a walk that
    looks for references finds none there, and a state used only inside macros reads as state
    nothing touches - an invisible reference reported as an absence, which is the failure
    this analyzer exists to name.

    Names, not references, because names are all that survive: the tokens carry `self`, `v`
    and `len` as three unrelated identifiers. Matching a state's bare name against them
    over-refuses - a local called `v` inside a macro refuses a field called `v` - and that is
    the direction to be wrong in, because the alternative is to clear a state on a reading
    that skipped part of it. A language whose grammar parses everything declares no region
    type and gets the empty set without a walk."""
    if not sp["opaque_region_types"]:
        return frozenset()
    names: set[str] = set()
    for region in refs(scope, lambda n: n.type in sp["opaque_region_types"]):
        if _only_reads(region, sp):
            continue
        names.update(text(n) for n in refs(region, lambda n: n.is_named and not n.children))
    return frozenset(names)


def _only_reads(region: Node, sp: LangSpec) -> bool:
    """Whether this opaque region is one whose contract says it only READS what it is given.

    The override above exists to catch an unseen WRITE. A region that cannot perform one
    hides nothing, so a name inside it is a name the reading reached, and forcing the state
    unresolved would report a complete reading as a partial one.

    Read from a NAMED list, never a general rule, because a macro expands to anything. The
    name is matched on its last segment, so `tracing::info` and a bare `info` are one entry,
    and a region whose name this reader does not know keeps the override."""
    if not sp["reading_macros"]:
        return False
    named = [c for c in region.children if c.is_named]
    if not named:
        return False
    return text(named[0]).rsplit("::", 1)[-1] in sp["reading_macros"]


def is_lvalue(node: Node | None, sp: LangSpec) -> bool:
    """True if `node` is the assigned lvalue of an assignment, unwrapping an optional
    lvalue wrapper (Go puts assignment targets inside an expression_list)."""
    if node is None:
        return False
    wrapper = sp["lvalue_wrapper"]
    p = node.parent
    if wrapper and p is not None and p.type == wrapper:
        node, p = p, p.parent
    return p is not None and p.type in sp["assign_types"] and same(field(p, sp["assign_left"]), node)


def is_binding_site(ref: Node, parent: Node, sp: LangSpec) -> bool:
    """The reference is the DECLARED NAME in a declaration: `String[] stack;`,
    `static int cache[4];`, `public int N { get; set; }`.

    A declaration binds the state, it does not consume it, which is what an assignment
    target does too - so this is the same row as `is_write_target`, spelled the way a
    grammar with declarations spells it. It is a separate predicate only because the node
    is not an assignment in any of the nine and would never match `assign_types`.

    Two facts make this a rule rather than a convenience. The enumerators ALREADY find state
    by these very nodes (`field_decl_types`, and the census's FIELD_DECLARATION and
    PROPERTY_DECLARATION site kinds), so the classifier reaching a declaration it cannot
    name is the reader failing to recognise the site it arrived through. And the field is
    checked, not just the node type: `int y = stack.length;` puts `stack` under a
    variable_declarator too, in the VALUE, where it is read and not bound."""
    # Named `binding_field` and not `field`: this module's own accessor is called `field`,
    # and the alias this body carried in from state_bounds was rewritten onto it, so the
    # local was shadowing the function it then tried to call.
    binding_field = sp["binding_sites"].get(parent.type)
    return binding_field is not None and same(field(parent, binding_field), ref)


def is_write_target(ref: Node, parent: Node | None, sp: LangSpec) -> bool:
    """Whether this reference is being written to rather than read.

    The parent is optional because a node at the root of a parse has none, and both callers
    pass `node.parent` straight in. A reference with nothing above it is not being written
    to by anything, which is the answer that was intended and the one nothing checked."""
    if parent is None:
        return False
    if is_lvalue(ref, sp) or is_binding_site(ref, parent, sp):
        return True
    # S[k] = v  -> ref (S) is the collection of a subscript that is the assign target
    return parent.type in sp["subscript_types"] and same(sub_collection(parent, sp), ref) and is_lvalue(parent, sp)


def unwrap_unary(node: Node | None, sp: LangSpec) -> Node | None:
    """Peel the wrappers that leave a value's identity alone, so none of them can hide a
    literal underneath.

    A unary operator over a literal is itself one compile-time value (`-1` is the last
    element, `+1` the second). So is a borrow, a parenthesis and a cast: `&1`, `(1)` and
    `(int)1` each name the same single constant that `1` names. Unwrapping rather than
    whitelisting the wrapper is what keeps `-x` and `&k` unbounded, because both peel to
    an identifier, which is no literal. The loop handles a stack of them.

    The vocabulary is `value_wrapper_types` and is deliberately NOT the flow walker's
    `passthrough_types`, though the two overlap. Passthrough answers "does the value flow
    onward through this node", which is true of `boolean_operator`, `not_operator`,
    `try_expression`, `await` and `expression_list`. None of those preserves a literal's
    identity: `s[1 or x]` is not a constant index, and folding it would be a false green
    rather than the false RED this function was fixing. Reusing passthrough wholesale was
    the tempting shortcut and it is the wrong set.

    The borrow is why this was worth a second pass. `reference_expression` was already in
    Rust's passthrough set, so the flow walker read the borrow as transparent while this
    predicate did not, and two walks disagreeing about one wrapper is what let the defect
    survive the unary fix. In Rust it is not an edge case: `map.contains_key(&1)` is what
    real code writes, and it graded F where the unidiomatic spelling graded neutral.

    The operator token is unnamed in every grammar in the table, so the first named child
    is the operand."""
    while node is not None and node.type in sp["value_wrapper_types"]:
        node = first_named(node)
    return node


def first_arg(call: Node | None, sp: LangSpec) -> Node | None:
    return arg_value(first_named(field(call, sp["call_args"])))


def c_declarator_name(node: Node | None) -> str:
    """The identifier a C declarator binds, unwrapping init / array / pointer declarators.
    The empty string for a function declarator (a function, not a variable) or for any
    other node.

    Three modules asked this and two spelled it themselves. The census's copy carried a
    note saying it was deliberately re-derived, "the census is the second reading, and a
    shared helper is a shared blind spot". The two bodies were byte-identical, so the
    second reading agreed with the first by being a copy of it. That is not independence;
    it is the cost of two copies with none of the benefit, and the note is what stopped
    anyone asking. Unwrapping `init_declarator` to its `declarator` field is a fact about
    the C grammar rather than a judgement, so two copies of it cannot disagree honestly,
    only drift."""
    if node is None:
        return ""
    if node.type == "identifier":
        return text(node)
    if node.type == "function_declarator":
        return ""
    if node.type in ("init_declarator", "array_declarator", "pointer_declarator"):
        return c_declarator_name(field(node, "declarator"))
    return ""


def c_function_declarator(node: Node) -> Node | None:
    """The `function_declarator` of a C function definition.

    C hangs the name and the parameter list off a declarator chain rather than off the
    definition, and a function returning a pointer wraps that chain in one or more
    `pointer_declarator`s (`struct Store *get(struct Store *s)`). Walking the chain is what
    lets every reader agree on which parameters and which name belong to one function."""
    declarator = node.child_by_field_name("declarator")
    while declarator is not None and declarator.type != "function_declarator":
        declarator = declarator.child_by_field_name("declarator")
    return declarator


def function_label(node: Node) -> str:
    """The declared name of a function node, in any of the nine languages.

    Eight of them put it on a `name` field. C does not, and reading `name` alone returns
    nothing for every C function, which is harmless while no C function is counted and a
    silent contract break the moment one is.

    It lives here rather than beside one caller because which child of a function node
    carries its name is a fact about each grammar, and two copies of a grammar fact cannot
    disagree honestly, only drift. That is `c_declarator_name`'s argument, applied again."""
    named = node.child_by_field_name("name")
    if named is not None:
        return text(named)
    declarator = c_function_declarator(node)
    inner = declarator.child_by_field_name("declarator") if declarator is not None else None
    while inner is not None and inner.type != "identifier":
        inner = inner.child_by_field_name("declarator")
    return text(inner) if inner is not None else ""


def enclosing_function(ref: Node, sp: LangSpec) -> Node | None:
    """The nearest function node above this reference, or None at module or class level.

    Walked over the parent chain rather than by searching down from the root, because a
    reference knows its own ancestors and a search would have to visit every function in
    the file to find the one that holds it."""
    cur: Node | None = ref.parent
    while cur is not None:
        if cur.type in sp["func_types"]:
            return cur
        cur = cur.parent
    return None


def slice_text(src: bytes, node: Node | None) -> str | None:
    """A node's source text sliced out of the buffer, or nothing for an absent node.

    The other reader. `text` decodes the node's own bytes and answers an absent node with
    the empty string; this one slices the source and answers with None, which is what its
    callers test for. Two questions, so two functions, rather than one function with a
    flag: the facet readers were each carrying an identical private copy of this, and the
    package carried three private copies of `text` besides."""
    return None if node is None else src[node.start_byte:node.end_byte].decode("utf8", errors="ignore")
