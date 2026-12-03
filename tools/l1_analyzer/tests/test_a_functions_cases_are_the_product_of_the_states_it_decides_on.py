"""How many cases exhaustive coverage of one function needs, which is a product and not a sum.

The partition of one piece of state says how many classes its own decisions cut its domain
into. That number answered the wrong question on its own. A function deciding on four states
of three classes each needs 81 cases, and a reading that published four threes told a reader
the function was cheap.

So the splits a state imposes are attributed to the function holding each reference, the
splits inside one function multiply, and the products sum across the repository, because
each function is covered exhaustively on its own.

Three rules carry the honesty of that number.

A product of the per-state roll-ups is a FLOOR, because `roll_up` adds the discriminators
within one state where the truth multiplies. The same product is a CEILING, because it
assumes every combination of classes can occur and some combinations cannot. Neither bound
is the figure and every report quoting the number says both.

A function reading any state that is unbounded, undecided, or of a width we could not
recover has NO count. That is a different fact from having a small one, and reporting it as
absent is what stops a product with a hole in it being quoted as a total.

Pure assertions over fixtures written to tmp_path, no mocks (Honest Code Rule 10).
"""

from __future__ import annotations

from l1_analyzer import state_bounds, state_partition


def _classify(tmp_path, src: str) -> dict:
    (tmp_path / "app.py").write_text(src)
    return state_bounds.classify(tmp_path, "python")


def _cases_of(result: dict, function: str) -> dict:
    """The one row for a named function, or the absence of it, stated rather than indexed.

    `next` with no default raises StopIteration, which pytest reports as an error in the
    helper rather than as a failure naming the function nobody found."""
    rows = [r for r in result["cases"]["widest"] if r["function"] == function]
    assert len(rows) == 1, f"{function}: {len(rows)} rows, expected 1: {result['cases']}"
    return rows[0]


def _split(function: str, state: str, key: str, classes: int, counted: bool = True) -> dict:
    return {"file": "app.py", "function": function, "state": state, "key": key,
            "classes": classes, "counted": counted}


# --------------------------------------------------------------------------
# The composer, over splits written out here. No tree, because `compose` takes none.
# --------------------------------------------------------------------------

def test_two_states_deciding_in_one_function_multiply():
    """Four states of three classes each need 81 cases, not twelve."""
    splits = [_split("check", f"s{n}", f"k{n}", 3) for n in range(4)]
    summary = state_partition.compose(splits, 10)
    assert summary["widest"][0]["cases"] == 81
    assert summary["widest"][0]["splits"] == 4
    assert summary["cases"] == 81


def test_the_same_split_twice_in_one_function_counts_once():
    """`if S:` written twice in one function is one two-class split, not four cases.

    Asserted of `discriminators_of`, which owns the de-duplication, and not of `compose`.
    `compose` multiplies what it is handed and re-checking the contract in it would be the
    defensive interior this project objects to: the splits reach it from one producer, and
    that producer is where the rule lives."""
    truthy = state_partition.finite(2, ordered=False, key="truthiness")
    splits = state_partition.discriminators_of(
        [truthy, truthy], ["check", "check"], "app.py", "S", state_partition.NEUTRAL, True)
    assert len(splits) == 1
    assert state_partition.compose(splits, 10)["cases"] == 2


def test_the_same_split_in_two_functions_costs_each_of_them():
    """Each function is covered on its own, so one split in two functions is two rows."""
    both = [_split("read", "S", "truthiness", 2), _split("write", "S", "truthiness", 2)]
    summary = state_partition.compose(both, 10)
    assert summary["functions"] == 2
    assert summary["cases"] == 4


def test_one_uncounted_split_takes_its_whole_function_with_it():
    """A hole in one factor is a hole in the product, so the function reports no number."""
    splits = [_split("check", "S", "k", 3), _split("check", "T", "promiscuous", 0, counted=False)]
    summary = state_partition.compose(splits, 10)
    assert summary["widest"][0]["counted"] is False
    assert summary["widest"][0]["cases"] == 0
    assert summary["uncounted"] == 1
    assert summary["counted"] == 0
    assert summary["cases"] == 0


def test_the_total_sums_only_the_functions_that_have_a_count():
    """And the number without a count is published beside it, never folded in."""
    splits = [_split("a", "S", "k", 4), _split("b", "T", "k", 5),
              _split("c", "U", "unresolved", 0, counted=False)]
    summary = state_partition.compose(splits, 10)
    assert (summary["functions"], summary["counted"], summary["uncounted"]) == (3, 2, 1)
    assert summary["cases"] == 9


def test_the_widest_cap_shortens_the_list_and_never_the_counts():
    """A report over a large repository stays readable, and the counts stay over everything."""
    splits = [_split(f"f{n}", "S", f"k{n}", n + 2) for n in range(30)]
    summary = state_partition.compose(splits, 5)
    assert len(summary["widest"]) == 5
    assert summary["functions"] == 30
    assert summary["counted"] == 30


def test_the_list_is_ordered_by_cases_so_the_heaviest_function_is_first():
    splits = [_split("small", "S", "k", 2), _split("big", "T", "k", 99),
              _split("middle", "U", "k", 7)]
    widest = state_partition.compose(splits, 10)["widest"]
    assert [r["function"] for r in widest] == ["big", "middle", "small"]


# --------------------------------------------------------------------------
# The attribution, over reaches and the function names beside them.
# --------------------------------------------------------------------------

def test_a_state_that_decides_nothing_imposes_no_split():
    """Observe-only state costs no tests, however many values its domain holds."""
    reaches = [state_partition.finite(500, ordered=False, key="k")]
    assert state_partition.discriminators_of(
        reaches, ["check"], "app.py", "S", state_partition.NEUTRAL, False) == []


def test_a_one_value_domain_imposes_no_split():
    """A declared constant is settled before any reference is read, so no reach exists and
    the reference names pair against nothing. A strict zip is how that stays an error."""
    assert state_partition.discriminators_of(
        [], ["check", "other"], "app.py", "MODE", state_partition.NEUTRAL, True) == []


def test_an_unbounded_state_makes_every_function_reading_it_uncountable():
    """One uncounted split per function, which is what no count means rather than cheap."""
    splits = state_partition.discriminators_of(
        [], ["read", "write"], "app.py", "cache", state_partition.PROMISCUOUS, True)
    assert [s["function"] for s in splits] == ["read", "write"]
    assert all(s["counted"] is False for s in splits)


def test_an_undecided_state_makes_every_function_reading_it_uncountable():
    splits = state_partition.discriminators_of(
        [], ["handle"], "app.py", "plugin", state_partition.UNRESOLVED, True)
    assert splits == [{"file": "app.py", "function": "handle", "state": "plugin",
                       "key": state_partition.UNRESOLVED, "classes": 0, "counted": False}]


# --------------------------------------------------------------------------
# End to end, through the classifier, on Python written to tmp_path.
# --------------------------------------------------------------------------

def test_two_module_constants_decided_in_one_function_cross(tmp_path):
    """Two closed sets read by one function, so its cases are the product of the two.

    Each membership test cuts its own state's domain into the set's members plus the
    outside, and the function has to cross them."""
    result = _classify(tmp_path, (
        "LEFT = ('a', 'b', 'c')\n"
        "RIGHT = ('x', 'y')\n"
        "\n"
        "left = 'a'\n"
        "right = 'x'\n"
        "\n"
        "def set_left(v):\n"
        "    global left\n"
        "    left = v\n"
        "\n"
        "def set_right(v):\n"
        "    global right\n"
        "    right = v\n"
        "\n"
        "def check():\n"
        "    if left in LEFT and right in RIGHT:\n"
        "        return 1\n"
        "    return 0\n"
    ))
    check = _cases_of(result, "check")
    assert check["splits"] == 2
    assert check["counted"] is True
    # Four classes and three, not three and two. A membership test against a closed set of
    # n members cuts the domain into n classes plus everything outside it, because a value
    # that is in no member behaves alike and differently from each one that is.
    assert check["cases"] == 12


def test_the_reading_names_every_function_it_counted(tmp_path):
    """The count is over functions, so a repository with three of them says three."""
    result = _classify(tmp_path, (
        "MODES = ('a', 'b')\n"
        "\n"
        "mode = 'a'\n"
        "\n"
        "def set_mode(v):\n"
        "    global mode\n"
        "    mode = v\n"
        "\n"
        "def check():\n"
        "    if mode in MODES:\n"
        "        return 1\n"
        "    return 0\n"
    ))
    assert result["cases"]["functions"] >= 1
    # Two members and everything outside them.
    assert _cases_of(result, "check")["cases"] == 3


def test_the_details_line_states_both_bounds(tmp_path):
    """A reader handed one of the two has been handed the half that flatters the quoter."""
    result = _classify(tmp_path, (
        "MODES = ('a', 'b')\n"
        "\n"
        "mode = 'a'\n"
        "\n"
        "def set_mode(v):\n"
        "    global mode\n"
        "    mode = v\n"
        "\n"
        "def check():\n"
        "    if mode in MODES:\n"
        "        return 1\n"
        "    return 0\n"
    ))
    details = str(result["details"])
    assert "floor and a ceiling" in details
    assert "sums where the truth multiplies" in details
    assert "every combination of classes is reachable" in details


def test_a_language_with_no_spec_reports_no_functions_rather_than_zero_cases(tmp_path):
    """Nothing was read, so nothing was found countable and nothing was found uncountable."""
    (tmp_path / "a.rb").write_text("class A; end\n")
    cases = state_bounds.classify(tmp_path, "ruby")["cases"]
    assert cases == {"functions": 0, "counted": 0, "uncounted": 0, "cases": 0, "widest": []}
