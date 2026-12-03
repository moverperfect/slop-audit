"""L1.19 counts a function's paths and says how many of them a unit test of it can steer.

Every expected number below was counted by hand from the source beside it, and the
comment on each case says how it was reached. A fixture whose expectations come from
running the code proves the code is consistent with itself and nothing else.

Four shapes stop a test steering a decision, and each one has a case here: a field another
method writes, a name the function never received, a value built up over a loop whose run
length no argument fixes, and a value taken from input. Two cases exist to prove the
counter does NOT fire: a loop over a parameter keeps its paths, and a function that
recurses without limit still has three of them.
"""

import pytest
import tree_sitter_python
from l1_analyzer import paths
from tree_sitter import Language, Parser

VOCAB = paths.PATH_VOCAB["python"]
PARSER = Parser(Language(tree_sitter_python.language()))

# The one module-level name these snippets read. A module constant is not state another
# writer can change, so only a name L1.18 found mutable counts against a decision.
MUTABLE_GLOBALS = frozenset({"THRESHOLD"})


def read_one_function(source: str):
    """The first function definition in a snippet, with its body."""
    root = PARSER.parse(source.encode()).root_node
    for node in root.named_children:
        if node.type == "function_definition":
            return node, node.child_by_field_name("body")
    raise AssertionError("the snippet holds no function definition")


STRAIGHT = """
def straight(a):
    b = a + 1
    return b
"""

ONE_BRANCH = """
def one_branch(a):
    if a > 3:
        return "big"
    return "small"
"""

TWO_BRANCHES = """
def two_branches(a, b):
    if a > 3:
        x = 1
    else:
        x = 2
    if b:
        x = x + 1
    return x
"""

RECURSES_WITHOUT_LIMIT = """
def walk(node, depth):
    if depth > 10:
        return 0
    total = 1
    for child in node.children:
        total = total + walk(child, depth + 1)
    return total
"""

LOOP_OVER_A_PARAMETER = """
def counts_items(items, floor):
    total = 0
    for item in items:
        total = total + item
    if total > floor:
        return 1
    return 2
"""

READS_A_FIELD = """
def reads_a_field(self, a):
    if self.count > 3:
        return 1
    if a > 3:
        return 2
    return 3
"""

READS_A_GLOBAL = """
def reads_a_global(a):
    if THRESHOLD > 3:
        return 1
    return 2
"""

READS_INPUT = """
def reads_input(path):
    handle = open(path)
    line = handle.readline()
    if line == "stop":
        return 1
    return 2
"""

ACCUMULATES_FROM_A_READ = """
def accumulates(handle, limit):
    seen = 0
    while handle.readline():
        seen = seen + 1
    if seen > limit:
        return 1
    return 2
"""

# source, written fields, total paths, steerable paths, the shapes reported in line order
CASES = [
    # One way in and one way out, so one path, and no decision to fail.
    (STRAIGHT, frozenset(), 1, 1, []),
    # Taken and not taken. Both sides are decided by the argument `a`.
    (ONE_BRANCH, frozenset(), 2, 2, []),
    # Two independent decisions, two ways each, so two times two.
    (TWO_BRANCHES, frozenset(), 4, 4, []),
    # Return early, or fall through and either enter the loop once or skip it: three.
    # The call to itself is one statement, so the recursion adds no path and no cycle.
    (RECURSES_WITHOUT_LIMIT, frozenset(), 3, 3, []),
    # Loop entered or skipped, then the branch taken or not: two times two. The argument
    # `items` fixes how many times the loop runs, so the total it builds stays steerable.
    (LOOP_OVER_A_PARAMETER, frozenset(), 4, 4, []),
    # Three paths: return 1, return 2, return 3. The first decision reads a field another
    # method writes, and every path runs through it, so none of the three is steerable.
    (READS_A_FIELD, frozenset({"count"}), 3, 0, ["field"]),
    # The function never received THRESHOLD and never derived it.
    (READS_A_GLOBAL, frozenset(), 2, 0, ["global"]),
    # `open` and `readline` both read the world, so `line` does too.
    (READS_INPUT, frozenset(), 2, 0, ["input"]),
    # The loop runs until a read says stop, so `seen` depends on a count no argument
    # fixes. Both the loop's own decision and the branch that reads `seen` fail.
    (ACCUMULATES_FROM_A_READ, frozenset(), 4, 0, ["input", "accumulated"]),
]


@pytest.mark.parametrize("source,fields,total,steerable,shapes", CASES)
def test_a_hand_counted_function_reads_the_numbers_counted_by_hand(source, fields, total, steerable, shapes):
    function_node, body = read_one_function(source)
    reading = paths.function_paths(function_node, body, fields, MUTABLE_GLOBALS, VOCAB)
    assert reading["total"] == total
    assert reading["exercisable"] == steerable
    assert [row["shape"] for row in reading["unsettled"]] == shapes


def test_every_unsteerable_decision_carries_its_line_and_its_source():
    function_node, body = read_one_function(READS_A_FIELD)
    reading = paths.function_paths(function_node, body, frozenset({"count"}), MUTABLE_GLOBALS, VOCAB)
    assert len(reading["unsettled"]) == 1
    only = reading["unsettled"][0]
    assert only["line"] == 3
    assert only["source"] == "self.count > 3"


def test_a_share_is_the_steerable_count_over_the_total():
    function_node, body = read_one_function(TWO_BRANCHES)
    assert paths.function_paths(function_node, body, frozenset(), MUTABLE_GLOBALS, VOCAB)["share"] == 1.0
    function_node, body = read_one_function(READS_A_FIELD)
    assert paths.function_paths(function_node, body, frozenset({"count"}), MUTABLE_GLOBALS, VOCAB)["share"] == 0.0


def test_a_field_no_method_writes_is_settled_by_the_object_the_caller_passed():
    """`self` is an argument. A field nothing writes after construction is decided by it,
    so the same source reads differently once the written set is empty."""
    function_node, body = read_one_function(READS_A_FIELD)
    reading = paths.function_paths(function_node, body, frozenset(), MUTABLE_GLOBALS, VOCAB)
    assert reading["exercisable"] == 3
    assert reading["unsettled"] == []


A_DICT_LOOKUP = """
def a_dict_lookup(options, key):
    mode = options.get(key)
    if mode == "fast":
        return 1
    return 2
"""

AN_ENVIRONMENT_LOOKUP = """
def an_environment_lookup(key):
    mode = os.environ.get(key)
    if mode == "fast":
        return 1
    return 2
"""


def test_the_same_method_name_reads_the_world_only_when_its_receiver_says_so():
    """`.get` is a dict lookup far more often than it is an environment read. Counting the
    bare name as input fired 2,058 times on this package alone, and almost all of them
    were dictionaries, so the receiver decides and the bare name does not."""
    function_node, body = read_one_function(A_DICT_LOOKUP)
    settled = paths.function_paths(function_node, body, frozenset(), MUTABLE_GLOBALS, VOCAB)
    assert settled["exercisable"] == 2
    assert settled["unsettled"] == []

    function_node, body = read_one_function(AN_ENVIRONMENT_LOOKUP)
    world = paths.function_paths(function_node, body, frozenset(), MUTABLE_GLOBALS, VOCAB)
    assert world["exercisable"] == 0
    assert [row["shape"] for row in world["unsettled"]] == ["input"]


def test_a_raise_leaves_the_function_rather_than_falling_through():
    """The builder path_cover.py used to hold treated `raise` as a straight-line statement,
    so control carried on to whatever followed the branch and the graph held an edge no
    execution can take. Eleven functions in this package are shaped that way. The edge
    cover read them with that edge in it, which is why this module's numbers moved when
    the two builders became one.
    """
    source = (
        "def refuses(ok):\n"
        "    if not ok:\n"
        "        raise ValueError('no')\n"
        "    return 1\n"
    )
    _function_node, body = read_one_function(source)
    cfg = paths.control_flow(body, VOCAB)
    merge, raising = 1, 2
    assert set(cfg["edges"]) == {("entry", raising), (raising, "exit"),
                                 ("entry", merge), (merge, "exit")}
    assert (raising, merge) not in cfg["edges"]
