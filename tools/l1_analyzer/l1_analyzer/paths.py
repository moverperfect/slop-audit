"""L1.19: how many paths a function has, and how many of them a unit test can steer.

Adam ruled on 2026-11-27 that the denominator is the paths through a function's
abstract syntax tree, and not a count of its if statements. He ruled on the same day
that recursion and iteration do not by themselves make the count unlimited, because a
function that recurses without limit still has a finite set of paths through its own
body. So every function here carries a count, and nothing is uncountable.

A loop contributes two ways through itself, round once or not at all, which is what
replacing its back edge with an edge to the statement after it does to the graph. The
graph is then acyclic and one pass in topological order counts its paths, each node
taking the sum of its predecessors. Nothing is enumerated, so a function with sixty
sequential branches costs sixty additions rather than 2**60 walks.

A path is independently exercisable when every decision along it is settled by the
function's own arguments. The default is that a decision is not settled: the walk has to
show that every value the condition reads comes from a parameter, from a local derived
from parameters and literals, or from a constant. Code earns the credit rather than
receiving it, so the measure errs towards saying a function cannot be exhaustively
tested, which is the direction that does not flatter the code.

Three shapes stop a decision being settled, and each unexercisable decision is reported
by its shape, its line and its source text.

    field       the condition reads a field another method of the class can write
    accumulated the condition reads a value built up across a loop whose run length no
                argument fixes
    input       the condition reads a value the function took from input

THE TOTAL IS A FLOOR, NOT THE WHOLE COUNT. Only a branching statement makes a decision
here. A ternary, and the short circuit in `a and b`, each decide something and neither is
counted, because counting them needs a control flow graph over expressions rather than
over statements. So a function's real path count is at least the number reported.

ONE LIMIT, AND IT IS THE PAPER'S TO STATE. A call whose receiver and arguments are all
settled is read here as settled, so `if (items.size() > 3)` on a parameter keeps its two
paths. A callee that reads global state is therefore counted as settled by this module,
and L1.18 is the indicator that catches it. Reading it the other way would mark almost
every method call unexercisable and overstate the finding.
"""

from __future__ import annotations

import collections
import itertools
import statistics
from collections.abc import Iterator
from pathlib import Path
from typing import TypedDict

from tree_sitter import Node

from l1_analyzer import promiscuous
from l1_analyzer.indicators import (
    _BODY_NODE_TYPES,
    LANG_CFG,
    LangCfg,
    _get_parser,
    _read_source_bytes,
)
from l1_analyzer.mutable_state import (
    _deep_nodes,
    _find_module_mutable_names,
    repo_classes,
)
from l1_analyzer.promiscuous import _node_types
from l1_analyzer.scope import PRODUCTION
from l1_analyzer.ts_nodes import descendants, text

CfgNode = int | str

_ENTRY, _EXIT = "entry", "exit"


class Branch(TypedDict):
    """One decision in a function: the control point it branches from, and the condition
    that decides which way it goes. `condition` is None where the language gives the
    branch no readable condition node, which is what an `else` arm or a bare `try` has."""
    at: CfgNode
    condition: Node | None
    line: int


class Cfg(TypedDict):
    """A function's control flow, as data. `back` holds the edges that close a loop, each
    paired with the control point just after that loop, because the acyclic reading sends
    them there instead. `branches` is keyed by the control point they leave from."""
    edges: list[tuple[CfgNode, CfgNode]]
    back: list[tuple[tuple[CfgNode, CfgNode], CfgNode]]
    branches: dict[CfgNode, Branch]


class Unsettled(TypedDict):
    """One decision the walk would not credit, and why. `shape` is one of field,
    accumulated, input or unreadable; the first three are findings and the fourth is an
    escalation, because the walk could not read the condition's syntax at all."""
    shape: str
    line: int
    source: str


class FunctionPaths(TypedDict, total=False):
    """One function's reading. `share` is None where the function has no path at all,
    which a body of nothing but a raise produces, and where the function was not read.
    `unread` carries the reason a function was not read, and such a function contributes
    nothing to a repository's totals rather than contributing a zero."""
    total: int
    exercisable: int
    share: float | None
    unsettled: list[Unsettled]
    unread: str


# ---------------------------------------------------------------------------
# Per-language control-flow and expression vocabulary.
# ---------------------------------------------------------------------------
# The node type names tree-sitter gives each construct. This sits here rather than in
# lang_cfg.py because one module reads it, and a table every indicator imports is where
# a key nobody uses goes to hide.

class PathVocab(TypedDict):
    # The grammars disagree on field names as well as node names: Java reaches a call's
    # name through `name` where Python reaches it through `function`, and a Java local is
    # declared with `name` and `value` where a Python one is assigned `left` and `right`.
    # Every such disagreement is a tuple of the names to try, in order.
    conditional: tuple[str, ...]
    block: tuple[str, ...]
    callee_field: tuple[str, ...]
    receiver_field: tuple[str, ...]
    member_name_field: tuple[str, ...]
    assign_left: tuple[str, ...]
    assign_right: tuple[str, ...]
    parameter_field: tuple[str, ...]
    loop: tuple[str, ...]
    switch: tuple[str, ...]
    case: tuple[str, ...]
    returns: tuple[str, ...]
    breaks: tuple[str, ...]
    continues: tuple[str, ...]
    passthrough: tuple[str, ...]
    skip: tuple[str, ...]
    else_clause: tuple[str, ...]
    elif_clause: tuple[str, ...]
    body_field: tuple[str, ...]
    literal: tuple[str, ...]
    identifier: tuple[str, ...]
    composite: tuple[str, ...]
    ignore: tuple[str, ...]
    call: tuple[str, ...]
    member: tuple[str, ...]
    this: tuple[str, ...]
    assignment: tuple[str, ...]
    # Whether a `break` inside a case leaves the switch. Java, C# and TypeScript say yes,
    # and a case arm without one falls into the next. Python's `match` has no break at
    # all, so a `break` written inside a match arm is breaking the enclosing loop, and
    # sending it to the match's own merge would draw an edge no execution takes.
    switch_catches_break: bool
    # Node types that read outside the function with no call to name them. TypeScript's
    # `import.meta` is one: it is the module's own environment, and no argument a test
    # supplies decides what it holds.
    world: tuple[str, ...]
    input_calls: frozenset[str]
    input_dotted: frozenset[str]


PATH_VOCAB: dict[str, PathVocab] = {
    "python": {
        "conditional": ("if_statement",),
        "switch_catches_break": False,
        "block": ("block", "case_clause"),
        "callee_field": ("function",),
        "receiver_field": ("object",),
        "member_name_field": ("attribute",),
        "assign_left": ("left",),
        "assign_right": ("right",),
        "parameter_field": ("parameters",),
        "loop": ("while_statement", "for_statement"),
        "switch": ("match_statement",),
        "case": ("case_clause",),
        "returns": ("return_statement", "raise_statement"),
        "breaks": ("break_statement",),
        "continues": ("continue_statement",),
        "passthrough": ("try_statement", "with_statement"),
        "skip": ("comment", "pass_statement"),
        "else_clause": ("else_clause",),
        "elif_clause": ("elif_clause",),
        "body_field": ("body", "consequence"),
        "literal": ("integer", "float", "string", "true", "false", "none",
                    "concatenated_string", "list", "tuple", "set", "dictionary"),
        "identifier": ("identifier",),
        "composite": ("binary_operator", "unary_operator", "comparison_operator",
                      "boolean_operator", "not_operator", "parenthesized_expression",
                      "subscript", "slice", "conditional_expression", "tuple",
                      "list", "set", "expression_list", "argument_list", "pattern_list",
                      "generator_expression", "list_comprehension", "set_comprehension",
                      "dictionary_comprehension", "for_in_clause", "if_clause",
                      "lambda", "lambda_parameters", "keyword_argument", "pair",
                      "list_splat", "dictionary_splat", "await", "named_expression",
                      "case_pattern", "as_pattern", "dotted_name", "splat_pattern",
                      "union_pattern", "class_pattern", "keyword_pattern",
                      "tuple_pattern", "list_pattern", "dict_pattern"),
        # Carries no value of its own: punctuation the grammar names, and a comment.
        "ignore": ("comment", "line_continuation", "string_start", "string_end",
                   "string_content", "escape_sequence", "format_specifier",
                   "type_conversion", "ellipsis"),
        "world": (),
        "call": ("call",),
        "member": ("attribute",),
        "this": ("self", "cls"),
        "assignment": ("assignment", "augmented_assignment"),
        # Names that read the world rather than the arguments. A condition that reads one
        # of these is not settled by any argument a test supplies.
        # A bare method name, where the name alone says the call reads the world. A name
        # that is ambiguous on its own is NOT here: `.get` is a dict lookup far more often
        # than it is `os.environ.get`, and `.loads` is pure given the string it parses.
        # An ambiguous name over-fires towards saying the code cannot be tested, which is
        # the direction that flatters the finding, so it is left out.
        "input_calls": frozenset({
            "input", "open", "read", "readline", "readlines", "readlink", "recv", "recvfrom",
            "accept", "connect", "post", "request", "urlopen", "getenv", "popen",
            "communicate", "check_output", "check_call", "listdir", "scandir", "iterdir",
            "glob", "rglob", "stat", "lstat", "exists", "is_file", "is_dir", "getsize",
            "getmtime", "read_text", "read_bytes", "now", "today", "monotonic",
            "perf_counter", "randint", "randrange", "shuffle", "uuid4", "uuid1",
            "gethostname", "getcwd",
        }),
        # The whole dotted name, or its tail. These are the ambiguous bare names that do
        # read the world once the receiver is known.
        "input_dotted": frozenset({
            "os.environ.get", "os.environ", "environ.get", "subprocess.run",
            "subprocess.Popen", "time.time", "random.random", "random.choice",
            "requests.get", "session.get", "httpx.get", "urllib.request.urlopen",
            "socket.socket", "sys.stdin.read", "pathlib.Path.cwd", "datetime.now",
        }),
    },
    "java": {
        "conditional": ("if_statement",),
        "switch_catches_break": True,
        "block": ("block", "constructor_body", "switch_block",
                  "switch_block_statement_group", "switch_rule"),
        "callee_field": ("name",),
        "receiver_field": ("object",),
        "member_name_field": ("field", "name"),
        "assign_left": ("left", "name"),
        "assign_right": ("right", "value"),
        "parameter_field": ("parameters",),
        "loop": ("while_statement", "for_statement", "enhanced_for_statement",
                 "do_statement"),
        "switch": ("switch_expression", "switch_statement"),
        "case": ("switch_block_statement_group", "switch_rule"),
        "returns": ("return_statement", "throw_statement", "yield_statement"),
        "breaks": ("break_statement",),
        "continues": ("continue_statement",),
        "passthrough": ("try_statement", "try_with_resources_statement",
                        "synchronized_statement", "labeled_statement"),
        "skip": ("comment", "line_comment", "block_comment"),
        "else_clause": (),
        "elif_clause": (),
        "body_field": ("body", "consequence"),
        "literal": ("decimal_integer_literal", "hex_integer_literal", "octal_integer_literal",
                    "binary_integer_literal", "decimal_floating_point_literal",
                    "hex_floating_point_literal", "string_literal", "character_literal",
                    "true", "false", "null_literal", "class_literal", "text_block"),
        "identifier": ("identifier",),
        "composite": ("binary_expression", "unary_expression", "parenthesized_expression",
                      "ternary_expression", "array_access", "cast_expression",
                      "instanceof_expression", "assignment_expression", "update_expression",
                      "lambda_expression", "argument_list", "array_initializer",
                      "object_creation_expression", "array_creation_expression",
                      "dimensions_expr", "switch_label", "element_value_pair",
                      "method_reference", "template_expression", "inferred_parameters"),
        "ignore": ("comment", "line_comment", "block_comment", "type_identifier",
                   "modifiers", "dimensions", "generic_type", "type_arguments",
                   "scoped_type_identifier", "integral_type", "floating_point_type",
                   "boolean_type", "void_type", "array_type", "asterisk",
                   # `this` and `super` name the object a unit test already constructs, and
                   # a lambda's parameter list declares names rather than reading any.
                   "this", "super", "formal_parameters", "annotation", "marker_annotation",
                   "wildcard", "type_parameters"),
        "world": (),
        "call": ("method_invocation",),
        "member": ("field_access",),
        "this": ("this",),
        "assignment": ("assignment_expression", "variable_declarator"),
        "input_calls": frozenset({
            "read", "readLine", "readAllLines", "readAllBytes", "readString", "nextLine",
            "nextInt", "next", "accept", "connect", "receive", "getInputStream",
            "getenv", "getProperty", "currentTimeMillis", "nanoTime", "now",
            "exists", "listFiles", "list", "lastModified", "length", "canRead",
            "newInputStream", "newBufferedReader", "openConnection", "openStream",
            "randomUUID", "nextDouble", "nextBoolean",
        }),
        "input_dotted": frozenset({
            "System.getenv", "System.getProperty", "System.currentTimeMillis",
            "System.nanoTime", "Instant.now", "LocalDate.now", "LocalDateTime.now",
            "Math.random", "Files.exists", "Files.readString", "Files.readAllLines",
        }),
    },
    "csharp": {
        "conditional": ("if_statement",),
        "switch_catches_break": True,
        "block": ("block", "switch_body", "switch_section"),
        "callee_field": ("function",),
        "receiver_field": ("expression",),
        "member_name_field": ("name",),
        "assign_left": ("left", "name"),
        "assign_right": ("right", "value"),
        "parameter_field": ("parameters",),
        "loop": ("while_statement", "for_statement", "for_each_statement",
                 "foreach_statement", "do_statement"),
        "switch": ("switch_statement", "switch_expression"),
        "case": ("switch_section", "switch_expression_arm"),
        "returns": ("return_statement", "throw_statement", "yield_statement"),
        "breaks": ("break_statement",),
        "continues": ("continue_statement",),
        "passthrough": ("try_statement", "using_statement", "lock_statement",
                        "checked_statement", "unsafe_statement", "labeled_statement"),
        "skip": ("comment",),
        "else_clause": ("else_clause",),
        "elif_clause": (),
        "body_field": ("body", "consequence"),
        "literal": ("integer_literal", "real_literal", "string_literal", "character_literal",
                    "boolean_literal", "null_literal", "verbatim_string_literal",
                    "raw_string_literal", "interpolated_string_expression"),
        "identifier": ("identifier",),
        "composite": ("binary_expression", "prefix_unary_expression", "postfix_unary_expression",
                      "parenthesized_expression", "conditional_expression", "element_access_expression",
                      "cast_expression", "is_expression", "as_expression", "assignment_expression",
                      "lambda_expression", "argument_list", "argument", "bracketed_argument_list",
                      "object_creation_expression", "implicit_object_creation_expression",
                      "array_creation_expression", "initializer_expression", "tuple_expression",
                      "conditional_access_expression", "member_binding_expression",
                      "query_expression", "switch_expression_arm", "when_clause",
                      "declaration_pattern", "constant_pattern", "recursive_pattern",
                      "is_pattern_expression", "range_expression",
                      # Pattern syntax. C# writes a decision's shape as a pattern, and every
                      # one of these reads the same subject the `is` or the `switch` names.
                      "negated_pattern", "or_pattern", "and_pattern", "relational_pattern",
                      "list_pattern", "slice_pattern", "var_pattern", "type_pattern",
                      "property_pattern_clause", "positional_pattern_clause", "subpattern",
                      # A value this expression produces rather than reads from elsewhere.
                      "await_expression", "declaration_expression", "implicit_parameter",
                      "parameter_list", "parameter", "anonymous_object_creation_expression",
                      "collection_expression", "implicit_array_creation_expression",
                      "element_binding_expression", "checked_expression", "throw_expression",
                      "with_expression", "switch_expression", "tuple_pattern",
                      "expression_element", "parenthesized_pattern"),
        # A type names no value, so reading one settles nothing against the code. `base`,
        # `this` and `default` name the object a test already supplies or a constant.
        "ignore": ("comment", "predefined_type", "type_argument_list", "modifier",
                   "attribute_list", "nullable_type", "array_type", "generic_name",
                   "qualified_name", "implicit_type", "typeof_expression", "sizeof_expression",
                   "default_expression", "pointer_type", "base", "this", "block",
                   "function_pointer_type", "tuple_type", "ref_type", "scoped_type"),
        "world": (),
        "call": ("invocation_expression",),
        "member": ("member_access_expression",),
        "this": ("this",),
        "assignment": ("assignment_expression", "variable_declarator"),
        "input_calls": frozenset({
            "ReadLine", "ReadAllText", "ReadAllLines", "ReadAllBytes", "Read", "ReadAsync",
            "Open", "OpenRead", "OpenText", "Exists", "GetFiles", "GetDirectories",
            "EnumerateFiles", "GetEnvironmentVariable", "GetAsync", "PostAsync", "SendAsync",
            "Accept", "Connect", "Receive", "NewGuid", "NextDouble", "Next",
        }),
        "input_dotted": frozenset({
            "File.Exists", "File.ReadAllText", "File.ReadAllLines", "Directory.Exists",
            "Environment.GetEnvironmentVariable", "DateTime.Now", "DateTime.UtcNow",
            "DateTimeOffset.Now", "Guid.NewGuid", "Console.ReadLine", "Stopwatch.GetTimestamp",
        }),
    },
    "typescript": {
        "conditional": ("if_statement",),
        "switch_catches_break": True,
        "block": ("statement_block", "switch_body", "switch_case", "switch_default"),
        "callee_field": ("function",),
        "receiver_field": ("object",),
        "member_name_field": ("property",),
        "assign_left": ("left", "name"),
        "assign_right": ("right", "value"),
        "parameter_field": ("parameters",),
        "loop": ("while_statement", "for_statement", "for_in_statement", "do_statement"),
        "switch": ("switch_statement",),
        "case": ("switch_case", "switch_default"),
        "returns": ("return_statement", "throw_statement"),
        "breaks": ("break_statement",),
        "continues": ("continue_statement",),
        "passthrough": ("try_statement", "with_statement", "labeled_statement"),
        "skip": ("comment",),
        "else_clause": ("else_clause",),
        "elif_clause": (),
        "body_field": ("body", "consequence"),
        "literal": ("number", "string", "template_string", "true", "false", "null",
                    "undefined", "regex", "object", "array"),
        "identifier": ("identifier", "shorthand_property_identifier", "property_identifier"),
        "composite": ("binary_expression", "unary_expression", "parenthesized_expression",
                      "ternary_expression", "subscript_expression", "as_expression",
                      "satisfies_expression", "non_null_expression", "assignment_expression",
                      "augmented_assignment_expression", "update_expression", "await_expression",
                      "arrow_function", "function_expression", "arguments", "spread_element",
                      "sequence_expression", "new_expression", "pair", "object_pattern",
                      "array_pattern", "optional_chain", "type_assertion"),
        # A type names no value. `this` names the object a unit test already constructs,
        # and a parameter list declares names rather than reading any.
        "ignore": ("comment", "type_annotation", "type_identifier", "type_arguments",
                   "accessibility_modifier", "predefined_type", "this", "array_type",
                   "generic_type", "readonly_type", "union_type", "intersection_type",
                   "literal_type", "lookup_type", "object_type", "tuple_type",
                   "conditional_type", "type_query", "parenthesized_type", "index_signature",
                   "type_predicate_annotation", "empty_statement", "statement_block",
                   "formal_parameters", "required_parameter", "optional_parameter"),
        "world": ("meta_property",),
        "call": ("call_expression",),
        "member": ("member_expression",),
        "this": ("this", "self"),
        "assignment": ("assignment_expression", "augmented_assignment_expression",
                       "variable_declarator"),
        "input_calls": frozenset({
            "readFile", "readFileSync", "readdir", "readdirSync", "existsSync", "statSync",
            "createReadStream", "fetch", "request", "get", "query", "exec", "execSync",
            "prompt", "random", "now", "uuid", "randomUUID", "getTime",
        }),
        "input_dotted": frozenset({
            "fs.readFileSync", "fs.existsSync", "fs.promises.readFile", "process.env",
            "Date.now", "Math.random", "window.fetch", "document.querySelector",
            "localStorage.getItem", "crypto.randomUUID",
        }),
    },
}


# ---------------------------------------------------------------------------
# Building the control flow graph.
# ---------------------------------------------------------------------------
# Two accumulators are threaded explicitly, the edge list and a fresh-id source, so the
# builder binds no instance or module state and stays clean under this project's own
# L1.18. `cur` is the current control point, and None means control does not fall
# through, which is what a return or a break leaves behind.
#
# The four languages spell an else two ways. Python hangs an `else_clause` node off the
# if, and Java, C# and TypeScript put the alternative in a field, where it is a block for
# an `else` and another if for an `else if`. Both spellings are read here, and the second
# one gets a control point of its own so a chained else-if records its own decision
# instead of overwriting the decision above it.

def _field(node: Node | None, names: tuple[str, ...]) -> Node | None:
    """The first of these fields the node actually has. One grammar's `right` is another's
    `value`, and asking for both in order costs less than a table of per-language readers."""
    if node is None:
        return None
    for name in names:
        found = node.child_by_field_name(name)
        if found is not None:
            return found
    return None


def _edge(cfg: Cfg, u: CfgNode | None, v: CfgNode | None) -> None:
    if u is not None and v is not None:
        cfg["edges"].append((u, v))


def _body_of(stmt: Node, vocab: PathVocab) -> Node | None:
    for field in vocab["body_field"]:
        found = stmt.child_by_field_name(field)
        if found is not None:
            return found
    return None


def _decides(stmt: Node, vocab: PathVocab) -> Node | None:
    """The expression a branch or a loop reads to choose its way. A while and an if hold
    it in `condition`; a for-each holds the collection in `right` or in `value`, and how
    many times the loop runs is what that collection decides."""
    for field in ("condition", "right", "value"):
        found = stmt.child_by_field_name(field)
        if found is not None:
            return found
    return None


def _block(cfg: Cfg, counter: Iterator[int], block: Node | None, cur: CfgNode | None,
           brk: CfgNode | None, cont: CfgNode | None, after: CfgNode | None,
           vocab: PathVocab) -> CfgNode | None:
    """Every statement in a block, in order."""
    for stmt in block.named_children if block is not None else []:
        if stmt.type in vocab["skip"]:
            continue
        cur = _statement(cfg, counter, stmt, cur, brk, cont, after, vocab)
    return cur


def _arm(cfg: Cfg, counter: Iterator[int], node: Node | None, cur: CfgNode | None,
         brk: CfgNode | None, cont: CfgNode | None, after: CfgNode | None,
         vocab: PathVocab) -> CfgNode | None:
    """One arm of a branch, which the language writes as a block or as a lone statement.
    `if (ready) send();` has no block in it, and reading its children as statements would
    walk into the call's arguments."""
    if node is None:
        return cur
    if node.type in vocab["block"]:
        return _block(cfg, counter, node, cur, brk, cont, after, vocab)
    return _statement(cfg, counter, node, cur, brk, cont, after, vocab)


def _statement(cfg: Cfg, counter: Iterator[int], stmt: Node, cur: CfgNode | None,
               brk: CfgNode | None, cont: CfgNode | None, after: CfgNode | None,
               vocab: PathVocab) -> CfgNode | None:
    kind = stmt.type
    if kind in vocab["skip"]:
        return cur
    if kind in vocab["returns"]:
        _edge(cfg, cur, _EXIT)
        return None
    if kind in vocab["breaks"]:
        _edge(cfg, cur, brk)
        return None
    if kind in vocab["continues"]:
        if cur is not None and cont is not None and after is not None:
            cfg["back"].append(((cur, cont), after))
        _edge(cfg, cur, cont)
        return None
    if kind in vocab["conditional"]:
        return _conditional(cfg, counter, stmt, cur, brk, cont, after, vocab)
    if kind in vocab["loop"]:
        return _loop(cfg, counter, stmt, cur, brk, cont, vocab)
    if kind in vocab["switch"]:
        return _switch(cfg, counter, stmt, cur, brk, cont, after, vocab)
    if kind in vocab["block"]:
        return _block(cfg, counter, stmt, cur, brk, cont, after, vocab)
    if kind in vocab["passthrough"]:
        return _arm(cfg, counter, _body_of(stmt, vocab), cur, brk, cont, after, vocab)
    return cur  # straight-line statement, including a call to this function itself


def _conditional(cfg: Cfg, counter: Iterator[int], stmt: Node, cur: CfgNode | None,
                 brk: CfgNode | None, cont: CfgNode | None, after: CfgNode | None,
                 vocab: PathVocab) -> CfgNode | None:
    merge = next(counter)
    if cur is not None:
        cfg["branches"][cur] = {"at": cur, "condition": stmt.child_by_field_name("condition"),
                                "line": stmt.start_point[0] + 1}

    def arm_from(node: Node | None, start: CfgNode) -> bool:
        _edge(cfg, cur, start)
        end = _arm(cfg, counter, node, start, brk, cont, after, vocab)
        if end is None:
            return False
        _edge(cfg, end, merge)
        return True

    reached = arm_from(stmt.child_by_field_name("consequence"), next(counter))
    hung = [child for child in stmt.children
            if child.type in vocab["elif_clause"] or child.type in vocab["else_clause"]]
    if hung:
        for child in hung:
            body = child.child_by_field_name("consequence") or _body_of(child, vocab)
            reached = arm_from(body, next(counter)) or reached
        return merge if reached else None
    alternative = stmt.child_by_field_name("alternative")
    if alternative is not None:
        reached = arm_from(alternative, next(counter)) or reached
        return merge if reached else None
    _edge(cfg, cur, merge)  # the arm nobody wrote: the condition was false
    return merge


def _loop(cfg: Cfg, counter: Iterator[int], stmt: Node, cur: CfgNode | None,
          brk: CfgNode | None, cont: CfgNode | None, vocab: PathVocab) -> CfgNode | None:
    header = next(counter)
    _edge(cfg, cur, header)
    done = next(counter)
    cfg["branches"][header] = {"at": header, "condition": _decides(stmt, vocab),
                               "line": stmt.start_point[0] + 1}
    body_start = next(counter)
    _edge(cfg, header, body_start)   # round once
    _edge(cfg, header, done)         # not at all
    body_end = _arm(cfg, counter, _body_of(stmt, vocab), body_start,
                    brk=done, cont=header, after=done, vocab=vocab)
    if body_end is not None:
        cfg["back"].append(((body_end, header), done))
        _edge(cfg, body_end, header)
    return done


def _switch(cfg: Cfg, counter: Iterator[int], stmt: Node, cur: CfgNode | None,
            brk: CfgNode | None, cont: CfgNode | None, after: CfgNode | None,
            vocab: PathVocab) -> CfgNode | None:
    merge = next(counter)
    if cur is not None:
        subject = stmt.child_by_field_name("subject") or stmt.child_by_field_name("value")
        cfg["branches"][cur] = {"at": cur, "condition": subject,
                                "line": stmt.start_point[0] + 1}
    arms = 0
    body = _body_of(stmt, vocab) or stmt
    for case in body.named_children:
        if case.type not in vocab["case"]:
            continue
        arms += 1
        start = next(counter)
        _edge(cfg, cur, start)
        leaves = merge if vocab["switch_catches_break"] else brk
        end = _arm(cfg, counter, case, start, brk=leaves, cont=cont, after=after, vocab=vocab)
        _edge(cfg, end, merge)
    if arms == 0:
        return cur
    _edge(cfg, cur, merge)  # no case matched
    return merge


def control_flow(body: Node, vocab: PathVocab) -> Cfg:
    """One function body's control flow, with its decisions recorded beside its edges."""
    cfg: Cfg = {"edges": [], "back": [], "branches": {}}
    counter = itertools.count(1)
    end = _block(cfg, counter, body, _ENTRY, brk=_EXIT, cont=_ENTRY, after=_EXIT, vocab=vocab)
    _edge(cfg, end, _EXIT)
    return cfg




# ---------------------------------------------------------------------------
# Counting the paths.
# ---------------------------------------------------------------------------

def acyclic_edges(cfg: Cfg) -> list[tuple[CfgNode, CfgNode]]:
    """The same graph with every loop closed rather than cycled: a back edge to a header
    becomes an edge to the control point after that loop. A loop then offers two ways
    through it, round once or not at all, and the graph has no cycle left to count."""
    redirect = {edge: past for edge, past in cfg["back"]}
    return [(u, redirect[(u, v)]) if (u, v) in redirect else (u, v) for u, v in cfg["edges"]]


def _count_to_exit(edges: list[tuple[CfgNode, CfgNode]], blocked: frozenset[CfgNode]) -> int | None:
    """Paths from entry to exit, in one pass over the graph in topological order. A node
    in `blocked` keeps its incoming edges and loses its outgoing ones, so no path through
    it reaches the exit and none of them counts."""
    out: dict[CfgNode, list[CfgNode]] = collections.defaultdict(list)
    indegree: dict[CfgNode, int] = collections.defaultdict(int)
    nodes: set[CfgNode] = {_ENTRY, _EXIT}
    for u, v in edges:
        nodes.add(u)
        nodes.add(v)
        if u in blocked:
            continue
        out[u].append(v)
        indegree[v] += 1
    counts: dict[CfgNode, int] = collections.defaultdict(int)
    counts[_ENTRY] = 1
    queue = collections.deque(n for n in nodes if indegree[n] == 0)
    seen = 0
    while queue:
        u = queue.popleft()
        seen += 1
        for v in out[u]:
            counts[v] += counts[u]
            indegree[v] -= 1
            if indegree[v] == 0:
                queue.append(v)
    if seen != len(nodes):
        # A cycle survived the rewrite, which means a back edge was not recorded as one.
        # Returning zero here would read as "no path a test can steer", which is a finding,
        # and it would be a finding made by a bug. The function is reported as unread.
        return None
    return counts[_EXIT]


def count_paths(cfg: Cfg, blocked: frozenset[CfgNode]) -> int | None:
    """The ways from entry to exit, or None where a cycle survived the rewrite."""
    edges = acyclic_edges(cfg)
    if not edges:
        return 1  # a body with no branch and no statement still has the one way through
    return _count_to_exit(edges, blocked)



# ---------------------------------------------------------------------------
# Deciding which decisions a test can steer.
# ---------------------------------------------------------------------------
# `names` maps every name the function has bound to the reason it is not settled, or to
# None where it is. A parameter starts at None. An assignment carries its right side's
# reason to its left side, so one unsettled read spoils everything derived from it.
#
# Four shapes are reported. Three are the ones Adam named on 2026-11-27, and `global` is
# the fourth: a name the function neither received nor derived, which is module state
# any other code can write. It is the same defect as `field` with a wider set of writers,
# and labelling it `field` would put a class in the report that is not in the source.
#
# A module-level name is only `global` where L1.18 already found it MUTABLE. A frozen
# constant, an imported module, a class and a function name are all module-level and none
# of them is state a writer can change, so reading one settles nothing against the code.
# Counting them cost this module 1,524 findings of 2,074 on its own package before the
# distinction went in, and every one of those would have overstated the paper.


class Frame(TypedDict):
    """What the walk needs to read one function: the bindings it has made so far, the
    fields the enclosing class writes, the module-level names L1.18 found mutable, and
    the language's node vocabulary."""
    names: dict[str, str | None]
    written_fields: frozenset[str]
    module_mutables: frozenset[str]
    vocab: PathVocab


# No walk here calls itself. A reader that recurses on children takes its depth ceiling
# from the file being audited, and generated C# reaches 987 levels in dotnet/roslyn, which
# ran Python out of stack and lost that repository's whole row. The three walks below keep
# an explicit stack, so the tree's depth costs memory and not frames, and the rule this
# package already enforces on every other reader holds here too.


def _called_name(call: Node, vocab: PathVocab) -> str:
    """The bare name of the function being called, however the grammar reaches it."""
    callee = _field(call, vocab["callee_field"])
    if callee is None:
        return ""
    if callee.type in vocab["member"]:
        return text(_field(callee, vocab["member_name_field"]))
    return text(callee)


def _reads_the_world(call: Node, vocab: PathVocab) -> bool:
    """Whether this call takes its value from outside the function rather than from the
    arguments. The dotted name is tried first, because `os.environ.get` reads the world
    and the `.get` of a dict beside it does not."""
    dotted = text(_field(call, vocab["callee_field"]))
    if any(dotted == whole or dotted.endswith("." + whole) for whole in vocab["input_dotted"]):
        return True
    return _called_name(call, vocab) in vocab["input_calls"]


def _call_reads(call: Node, vocab: PathVocab) -> Iterator[Node]:
    """The parts of a call whose values decide its result: the arguments always, and the
    receiver where there is one. The callee's own name is not one of them. `len(items)`
    reads `items`, and reading `len` as a value would make every call in the corpus
    unsettled on the name of the function being called."""
    callee = _field(call, vocab["callee_field"])
    if callee is not None and callee.type in vocab["member"]:
        receiver = _field(callee, vocab["receiver_field"])
        if receiver is not None:
            yield receiver
    elif callee is None:
        receiver = _field(call, vocab["receiver_field"])
        if receiver is not None:
            yield receiver
    for child in call.named_children:
        if child is not callee:
            yield child


def _reason_here(node: Node, frame: Frame) -> tuple[str | None, list[Node]]:
    """What this one node settles, and which of its parts still have to be read.

    A reason ends the reading. No reason and no parts means this node settles nothing
    against the code, which is what a literal and a parameter do."""
    vocab = frame["vocab"]
    kind = node.type
    if kind in vocab["literal"] or kind in vocab["ignore"]:
        return None, []
    if kind in vocab["world"]:
        return "input", []
    if kind in vocab["identifier"]:
        name = text(node)
        if name in frame["names"]:
            return frame["names"][name], []
        return ("global" if name in frame["module_mutables"] else None), []
    if kind in vocab["member"]:
        base = _field(node, vocab["receiver_field"])
        field = text(_field(node, vocab["member_name_field"]))
        if base is not None and text(base) in vocab["this"]:
            return ("field" if field in frame["written_fields"] else None), []
        return None, [base] if base is not None else []
    if kind in vocab["call"]:
        if _reads_the_world(node, vocab):
            return "input", []
        return None, list(_call_reads(node, vocab))
    if kind in vocab["composite"]:
        return None, list(node.named_children)
    return "unreadable", []


def reason_unsettled(node: Node | None, frame: Frame) -> str | None:
    """Why an expression is not settled by the function's arguments, or None if it is.

    Depth-first over an explicit stack, returning the first reason found. Children are
    pushed in reverse so they are read left to right, which makes the reason reported for
    an expression with several of them the leftmost one every time."""
    if node is None:
        return None  # a branch with no condition node, such as an else arm
    stack = [node]
    while stack:
        reason, parts = _reason_here(stack.pop(), frame)
        if reason is not None:
            return reason
        stack.extend(reversed(parts))
    return None


def _bind(frame: Frame, target: Node | None, reason: str | None) -> None:
    """Record that reason against every name in an assignment target, over a stack."""
    stack = [target] if target is not None else []
    while stack:
        here = stack.pop()
        if here.type in frame["vocab"]["identifier"]:
            frame["names"][text(here)] = reason
            continue
        stack.extend(here.named_children)


def track_names(block: Node | None, frame: Frame, forced: str | None) -> None:
    """Carry each binding's reason forward through a block, in source order, over a stack.

    `forced` is the reason a loop imposes on everything assigned inside it. A loop whose
    run length no argument fixes makes every value built up inside it depend on how many
    times the loop ran, which no argument decides, so those bindings read `accumulated`
    however settled their own right sides are. The stack holds each pending statement
    beside the reason in force where it sits, because that reason differs by depth.

    Source order rather than control-flow order. A name rebound on one arm of a branch
    and read after the merge takes the last binding the source shows, which is the
    reading a person gets from the page.
    """
    vocab = frame["vocab"]
    pending: list[tuple[Node, str | None]] = []
    _push_statements(pending, block, forced)
    while pending:
        stmt, in_force = pending.pop()
        kind = stmt.type
        if kind in vocab["assignment"]:
            reason = in_force or reason_unsettled(_field(stmt, vocab["assign_right"]), frame)
            _bind(frame, _field(stmt, vocab["assign_left"]), reason)
            continue
        if kind in vocab["loop"]:
            run_length = reason_unsettled(_decides(stmt, vocab), frame)
            _bind(frame, _field(stmt, vocab["assign_left"]), run_length)
            inside = in_force or (None if run_length is None else "accumulated")
            _push_statements(pending, _body_of(stmt, vocab), inside)
            continue
        # Anything else is read for what it contains, because a language wraps an
        # assignment in a statement node of its own: `x = f()` in Python is an assignment
        # inside an expression_statement, and stepping past the wrapper binds nothing.
        _push_statements(pending, stmt, in_force)


def _push_statements(pending: list[tuple[Node, str | None]], parent: Node | None,
                     forced: str | None) -> None:
    """Queue a node's children for reading, last first, so they come off in source order."""
    for child in reversed(parent.named_children) if parent is not None else []:
        pending.append((child, forced))


def _parameter_names(function_node: Node, vocab: PathVocab) -> dict[str, str | None]:
    parameters = _field(function_node, vocab["parameter_field"])
    names: dict[str, str | None] = {}
    for parameter in (parameters.named_children if parameters is not None else []):
        if parameter.type in vocab["identifier"]:
            names[text(parameter)] = None
            continue
        named = parameter.child_by_field_name("name") or next(
            (c for c in parameter.named_children if c.type in vocab["identifier"]), None)
        if named is not None:
            names[text(named)] = None
    return names


def function_paths(function_node: Node, body: Node, written_fields: frozenset[str],
                   module_mutables: frozenset[str], vocab: PathVocab) -> FunctionPaths:
    """One function's total paths, the ones a unit test of it can steer, and the share.

    A decision the test cannot steer keeps its incoming edges and loses its outgoing
    ones, so no path through it reaches the exit and none of them counts. A function
    whose first decision is unsteerable therefore reads zero, which is the finding and
    not a failure of the walk.
    """
    frame: Frame = {"names": _parameter_names(function_node, vocab),
                    "written_fields": written_fields,
                    "module_mutables": module_mutables,
                    "vocab": vocab}
    blocked: set[CfgNode] = set()
    unsettled: list[Unsettled] = []
    try:
        cfg = control_flow(body, vocab)
        track_names(body, frame, forced=None)
        for at, branch in cfg["branches"].items():
            reason = reason_unsettled(branch["condition"], frame)
            if reason is None:
                continue
            blocked.add(at)
            unsettled.append({"shape": reason, "line": branch["line"],
                              "source": text(branch["condition"])[:200]})
    except RecursionError as why:
        return {"total": 0, "exercisable": 0, "share": None, "unsettled": [],
                "unread": f"the control flow builder ran out of stack: {why}"}

    total = count_paths(cfg, blocked=frozenset())
    exercisable = count_paths(cfg, blocked=frozenset(blocked))
    if total is None or exercisable is None:
        return {"total": 0, "exercisable": 0, "share": None, "unsettled": [],
                "unread": "a cycle survived the rewrite, so no path count was taken"}
    return {"total": total, "exercisable": exercisable,
            "share": None if total == 0 else exercisable / total,
            "unsettled": sorted(unsettled, key=lambda row: row["line"])}



# ---------------------------------------------------------------------------
# One repository's reading.
# ---------------------------------------------------------------------------

class PathShare(TypedDict, total=False):
    """A repository's L1.19 row. The headline is `share`, the repository's own exercisable
    paths over its own total paths, summed across every function read. Averaging the
    functions instead would let a repository of mostly tiny settled functions outvote the
    large ones nobody can steer, so the sum is the headline and the function counts sit
    beside it. `refused` carries the reason where no reading was taken at all."""
    total: int
    exercisable: int
    share: float | None
    functions: int
    fully_steerable: int
    not_steerable_at_all: int
    unread_functions: int
    # What share of the repository's paths its single largest function holds. Path counts
    # multiply inside a function and add across functions, so the largest function can hold
    # almost all of them, and the headline is then a reading of that one function. This is
    # the number that tells a reader when that has happened.
    largest_function_share: float | None
    median_function_share: float | None
    shapes: dict[str, int]
    details: str
    refused: str


def _written_by_class(root: Node, lang: str, cfg: LangCfg) -> dict[int, frozenset[str]]:
    """Each function node's id mapped to the fields its own class writes anywhere."""
    out: dict[int, frozenset[str]] = {}
    for class_node in _deep_nodes(root, _node_types(lang, "class_types")):
        written = promiscuous.fields_written_in(class_node, lang, cfg)
        for function in _deep_nodes(class_node, _node_types(lang, "func_types")):
            out[function.id] = written
    return out


def path_shares(repo: Path, lang: str) -> PathShare:
    """L1.19 over one checkout: the share of this repository's paths a unit test can steer.

    Static. It reads source files and runs nothing, so it needs no install, no toolchain
    and no suite, and it gives the same answer on any machine. The verdict on exhaustive
    testability needs L1.18 and L1.20 beside it, and neither is static.
    """
    if lang not in PATH_VOCAB:
        return {"refused": f"no control-flow vocabulary for {lang}",
                "details": f"L1.19 path share not taken: no control-flow vocabulary for {lang}"}
    vocab = PATH_VOCAB[lang]
    cfg = LANG_CFG[lang]
    parser = _get_parser(lang)
    files, _skipped, _test_lines = _read_source_bytes(repo, cfg["extensions"], scope=PRODUCTION)
    parsed = [(parser.parse(source).root_node, str(path)) for path, source in files]
    # WHAT THE WHOLE CHECKOUT DECLARES, read before any one file is walked. Whether a Java
    # or C# field marked final can still change is decided against the other classes in the
    # repository, so the answer is not in the file that declares the field.
    classes = repo_classes(parsed, cfg)

    total = exercisable = functions = fully = barren = unread = 0
    biggest = 0
    function_shares: list[float] = []
    shapes: dict[str, int] = collections.defaultdict(int)
    for root, _rel in parsed:
        written_by = _written_by_class(root, lang, cfg)
        # L1.18's own reader, so "which module-level names can another writer change"
        # has one answer in this package rather than two that drift apart.
        module_mutables = frozenset(_find_module_mutable_names(root, cfg, classes))
        for node in descendants(root, "all"):
            if node.type not in cfg["function_types"]:
                continue
            body = next((c for c in node.children if c.type in _BODY_NODE_TYPES), None)
            if body is None:
                continue
            reading = function_paths(node, body, written_by.get(node.id, frozenset()),
                                     module_mutables, vocab)
            if reading.get("unread"):
                unread += 1
                continue
            functions += 1
            total += reading["total"]
            exercisable += reading["exercisable"]
            biggest = max(biggest, reading["total"])
            if reading["share"] is not None:
                function_shares.append(reading["share"])
            if reading["share"] == 1.0:
                fully += 1
            if reading["exercisable"] == 0:
                barren += 1
            for row in reading["unsettled"]:
                shapes[row["shape"]] += 1

    share = None if total == 0 else exercisable / total
    return {
        "largest_function_share": None if total == 0 else biggest / total,
        "median_function_share": (statistics.median(function_shares)
                                  if function_shares else None),
        "total": total, "exercisable": exercisable, "share": share, "functions": functions,
        "fully_steerable": fully, "not_steerable_at_all": barren,
        "unread_functions": unread, "shapes": dict(shapes),
        "details": (
            f"{exercisable:,} of {total:,} paths can be steered by a unit test of their own "
            f"function, across {functions:,} functions, of which {fully:,} are fully "
            f"steerable and {barren:,} have no steerable path at all, with {unread:,} "
            f"functions the walk could not read ({lang})"
        ),
    }
