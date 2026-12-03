"""The same program, written four times, has to read the same number of paths.

Four grammars name their nodes and their fields differently, and one module reads all
four through a table of those names. A table is exactly the thing that goes wrong
quietly: a missing node type does not raise, it makes a branch disappear and the count
come out lower, and nothing in the output says a branch was missed.

So the proof is agreement. One program, six paths, hand counted once from the shape and
then required of every language. If Java reads five, Java's table is missing something.

THE HAND COUNT. The loop offers two ways through itself, round once or skip it. After it
the first test either returns or falls through, and the second does the same, which is
three ways from the end of the loop to the exit. Two times three is six.
"""

import itertools

import pytest
from l1_analyzer import paths
from l1_analyzer.indicators import _BODY_NODE_TYPES, LANG_CFG, _get_parser

PROGRAM = {
    "python": '''
def grade(score, bonus, items):
    total = score + bonus
    for item in items:
        total = total + item
    if total > 90:
        return "A"
    if total > 80:
        return "B"
    return "C"
''',
    "java": '''
class Grades {
    String grade(int score, int bonus, int[] items) {
        int total = score + bonus;
        for (int item : items) {
            total = total + item;
        }
        if (total > 90) {
            return "A";
        }
        if (total > 80) {
            return "B";
        }
        return "C";
    }
}
''',
    "csharp": '''
class Grades {
    string Grade(int score, int bonus, int[] items) {
        int total = score + bonus;
        foreach (int item in items) {
            total = total + item;
        }
        if (total > 90) {
            return "A";
        }
        if (total > 80) {
            return "B";
        }
        return "C";
    }
}
''',
    "typescript": '''
function grade(score: number, bonus: number, items: number[]): string {
    let total = score + bonus;
    for (const item of items) {
        total = total + item;
    }
    if (total > 90) {
        return "A";
    }
    if (total > 80) {
        return "B";
    }
    return "C";
}
''',
}

EXPECTED_PATHS = 6


def first_function(source: str, lang: str):
    """The first function or method declaration in a snippet, with its body."""
    root = _get_parser(lang).parse(source.encode()).root_node
    stack = [root]
    while stack:
        node = stack.pop(0)
        if node.type in LANG_CFG[lang]["function_types"]:
            body = next((c for c in node.children if c.type in _BODY_NODE_TYPES), None)
            if body is not None:
                return node, body
        stack.extend(node.named_children)
    raise AssertionError(f"no function found in the {lang} snippet")


@pytest.mark.parametrize("lang", sorted(PROGRAM))
def test_the_same_program_has_six_paths_in_every_language(lang):
    function_node, body = first_function(PROGRAM[lang], lang)
    reading = paths.function_paths(function_node, body, frozenset(), frozenset(),
                                   paths.PATH_VOCAB[lang])
    assert reading["total"] == EXPECTED_PATHS


@pytest.mark.parametrize("lang", sorted(PROGRAM))
def test_every_one_of_those_paths_is_steerable_in_every_language(lang):
    """Nothing in the program reads anything but its three arguments, so a unit test of
    it reaches all six paths and the walk has to say so in all four languages."""
    function_node, body = first_function(PROGRAM[lang], lang)
    reading = paths.function_paths(function_node, body, frozenset(), frozenset(),
                                   paths.PATH_VOCAB[lang])
    assert reading["exercisable"] == EXPECTED_PATHS
    assert reading["unsettled"] == []


READS_A_FIELD = {
    "python": '''
class Counter:
    def over(self, limit):
        if self.count > limit:
            return 1
        return 2
''',
    "java": '''
class Counter {
    int over(int limit) {
        if (this.count > limit) {
            return 1;
        }
        return 2;
    }
}
''',
    "csharp": '''
class Counter {
    int Over(int limit) {
        if (this.count > limit) {
            return 1;
        }
        return 2;
    }
}
''',
    "typescript": '''
class Counter {
    over(limit: number): number {
        if (this.count > limit) {
            return 1;
        }
        return 2;
    }
}
''',
}


@pytest.mark.parametrize("lang", sorted(READS_A_FIELD))
def test_a_field_another_method_writes_costs_every_path_in_every_language(lang):
    """Two paths, and the only decision reads a field some other method of the class
    assigns, so a unit test of this method cannot steer either of them."""
    function_node, body = first_function(READS_A_FIELD[lang], lang)
    reading = paths.function_paths(function_node, body, frozenset({"count"}), frozenset(),
                                   paths.PATH_VOCAB[lang])
    assert reading["total"] == 2
    assert reading["exercisable"] == 0
    assert [row["shape"] for row in reading["unsettled"]] == ["field"]


SWITCH_WITH_A_BREAK = {
    "java": '''
class Picker {
    int pick(int x) {
        while (x > 0) {
            switch (x) {
                case 1:
                    break;
                default:
                    return 2;
            }
        }
        return 3;
    }
}
''',
    "csharp": '''
class Picker {
    int Pick(int x) {
        while (x > 0) {
            switch (x) {
                case 1:
                    break;
                default:
                    return 2;
            }
        }
        return 3;
    }
}
''',
    "typescript": '''
function pick(x: number): number {
    while (x > 0) {
        switch (x) {
            case 1:
                break;
            default:
                return 2;
        }
    }
    return 3;
}
''',
}


@pytest.mark.parametrize("lang", sorted(SWITCH_WITH_A_BREAK))
def test_a_break_in_a_switch_leaves_the_switch_and_not_the_loop(lang):
    """Java, C# and TypeScript all end a case with `break`, and it leaves the switch.

    The switch is built on its own with a sentinel for the enclosing loop's exit, so the
    break's target is visible rather than inferred. A builder that sent the break to the
    loop would draw an edge no execution takes. Python's `match` has no break and the
    opposite rule, which test_path_cover.py holds.
    """
    vocab = paths.PATH_VOCAB[lang]
    _function_node, body = first_function(SWITCH_WITH_A_BREAK[lang], lang)
    switch = _find(body, vocab["switch"])
    assert switch is not None, f"no switch node found in the {lang} snippet"

    cfg = {"edges": [], "back": [], "branches": {}}
    paths._switch(cfg, itertools.count(1), switch, "entry", brk="the-loop-exit",
                  cont="the-loop-header", after=None, vocab=vocab)

    merge = 1  # the merge is numbered first, then the arms in source order
    assert ("entry", merge) in cfg["edges"]          # no case matched
    assert (2, merge) in cfg["edges"]                # the arm that breaks rejoins here
    assert not [edge for edge in cfg["edges"] if edge[1] == "the-loop-exit"]
    assert (3, "exit") in cfg["edges"]               # the arm that returns leaves


def _find(node, kinds):
    """The first node of one of these types, breadth first."""
    stack = [node]
    while stack:
        here = stack.pop(0)
        if here.type in kinds:
            return here
        stack.extend(here.named_children)
    return None
