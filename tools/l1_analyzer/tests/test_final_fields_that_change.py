"""A final field fixes the reference and says nothing about the object the reference reaches.

L1.18 used to clear every field marked final, readonly or const. That is right for a final
int, which the constructor settles at one value, so a tester covers it by building the
object each way. It is wrong for a final reference to an object that changes, because the
method's answer then depends on state no enumeration of its parameters reaches.

Measured on 2026-11-08 over 253 repositories of Paper A's run: this repository's analyzer
read a median of 28.6 per cent against the paper's own reader at 43.8, and the whole gap
was this rule. Java lost 20 median points to it and C# 11, because programmers in both
languages put the objects a class depends on in final fields. Python has no final and
TypeScript rarely writes readonly, so those two languages agreed within three points.

redis/jedis is the worked case, 12.0 per cent here against 52.0 from the paper's reader.
Ten sampled disagreements were all methods reading `protected final Connection connection`.
`aclCat(byte[] category)` takes one parameter and calls `checkIsInMultiOrPipeline`, which
throws or returns depending on two other fields, so no run over every value of `category`
covers it.

Self-contained: every test writes its own source under tmp_path and reads it with the real
parser. Pure assertions, nothing inside the package is replaced (Honest Code Rule 10).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from l1_analyzer.indicators import LANG_CFG, _get_parser
from l1_analyzer.mutable_state import (
    _find_module_mutable_names,
    analyze_mutable_state,
    changing_names,
    mutable_function_names,
    repo_classes,
)


def _names(src: str, lang: str) -> set[str]:
    """The field names L1.18 treats as this file's mutable state."""
    root = _get_parser(lang).parse(src.encode()).root_node
    cfg = LANG_CFG[lang]
    return _find_module_mutable_names(root, cfg, repo_classes([(root, "one")], cfg))


def _written(tmp_path: Path, name: str, src: str) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / name).write_text(src)
    return tmp_path


# ---------------------------------------------------------------------------
# The rule itself, one word apart. These four are the proof that the old predicate
# read `final` and nothing about what the field held.
# ---------------------------------------------------------------------------

_HOLDER = {
    "java": '''
class Connection {
  private int depth;
  void call(String command) { this.depth += 1; }
}

class Holder {
  protected final Connection connection;
  Holder(Connection connection) { this.connection = connection; }
  public void send(String command) { connection.call(command); }
}
''',
    "csharp": '''
class Connection {
  private int depth;
  public void Call(string command) { this.depth += 1; }
}

class Holder {
  private readonly Connection connection;
  public Holder(Connection connection) { this.connection = connection; }
  public void Send(string command) { connection.Call(command); }
}
''',
}

_FIXED = {
    "java": '''
class Holder {
  private final int rate;
  Holder(int rate) { this.rate = rate; }
  public int apply(int amount) { return amount * rate; }
}
''',
    "csharp": '''
class Holder {
  private readonly int rate;
  public Holder(int rate) { this.rate = rate; }
  public int Apply(int amount) { return amount * rate; }
}
''',
}


@pytest.mark.parametrize("lang", sorted(_HOLDER))
def test_a_final_field_holding_a_changing_object_is_this_file_s_state(lang):
    """The jedis case, reduced. Connection writes its own field, so the reference being
    fixed settles nothing about what `send` will do."""
    assert "connection" in _names(_HOLDER[lang], lang)


@pytest.mark.parametrize("lang", sorted(_FIXED))
def test_a_final_field_holding_a_primitive_is_not(lang):
    """The constructor settles it at one value, and a tester covers it by building the
    object each way. Counting it would call every immutable class untestable."""
    assert "rate" not in _names(_FIXED[lang], lang)


_SOURCE_NAME = {"java": "Holder.java", "csharp": "Holder.cs"}


@pytest.mark.parametrize("lang", sorted(_HOLDER))
def test_the_method_reading_the_field_is_counted(tmp_path, lang):
    """The name set is the means; the published number is a share of functions. `send`
    reads a field whose object changes, so L1.18 counts the method."""
    repo = _written(tmp_path, _SOURCE_NAME[lang], _HOLDER[lang])
    assert "send" in {n.lower() for n in mutable_function_names(repo, lang)}


# ---------------------------------------------------------------------------
# What the type names, decided by reading the class rather than guessing
# ---------------------------------------------------------------------------


def test_a_chain_of_immutable_holders_stays_immutable():
    """Holder holds a final Inner, and Inner holds only a final int. Nothing in the chain
    can change, so neither field is state. Stopping at the first final would have cleared
    it too, which is why the next test exists."""
    src = '''
class Inner {
  private final int rate;
  Inner(int rate) { this.rate = rate; }
  int apply(int amount) { return amount * rate; }
}

class Holder {
  private final Inner inner;
  Holder(Inner inner) { this.inner = inner; }
  int apply(int amount) { return inner.apply(amount); }
}
'''
    assert _names(src, "java") == set()


def test_one_mutable_field_down_the_chain_makes_every_holder_above_it_count():
    """Inner gains a non-final field. Holder's final reference to it is now state, and so
    is Outer's final reference to Holder. The recursion is the point: a reader that looked
    one level down would clear Outer."""
    src = '''
class Inner {
  private int depth;
  void bump() { this.depth += 1; }
}

class Holder {
  private final Inner inner;
  Holder(Inner inner) { this.inner = inner; }
  void bump() { inner.bump(); }
}

class Outer {
  private final Holder holder;
  Outer(Holder holder) { this.holder = holder; }
  void bump() { holder.bump(); }
}
'''
    # `depth` is Inner's own field and the source leaves it mutable, so it was counted
    # before this correction and is counted now. The two the correction adds are the final
    # references above it.
    assert _names(src, "java") == {"depth", "inner", "holder"}


def test_two_classes_holding_each_other_do_not_recurse_forever():
    """Neither declares a field the source leaves mutable, so the cycle answers immutable
    and the walk ends. Without the guard this test does not finish."""
    src = '''
class Left {
  private final Right right;
  Left(Right right) { this.right = right; }
}

class Right {
  private final Left left;
  Right(Left left) { this.left = left; }
}
'''
    assert _names(src, "java") == set()


def test_an_array_counts_whatever_it_holds():
    """`final String[] names` fixes the reference to the array. Any caller can still write
    names[0], and String being immutable does not change that."""
    src = '''
class Holder {
  private final String[] names;
  Holder(String[] names) { this.names = names; }
  String first() { return names[0]; }
}
'''
    assert "names" in _names(src, "java")


def test_a_generic_container_counts():
    """A final List is a fixed reference to a list that accepts add and clear. Order being
    this repository's own immutable class would not make the list immutable."""
    src = '''
class Order {
  private final int id;
  Order(int id) { this.id = id; }
}

class Holder {
  private final java.util.List<Order> items;
  Holder(java.util.List<Order> items) { this.items = items; }
  int size() { return items.size(); }
}
'''
    assert "items" in _names(src, "java")


def test_a_type_this_repository_does_not_declare_counts():
    """The conservative half of the rule, and the one that carries most of the field
    effect. The analyzer cannot open java.sql.Connection, so it cannot claim the reference
    is fixed, and it says so by counting the field rather than clearing it."""
    src = '''
class Holder {
  private final java.sql.Connection connection;
  Holder(java.sql.Connection connection) { this.connection = connection; }
  void send(String command) { connection.nativeSQL(command); }
}
'''
    assert "connection" in _names(src, "java")


def test_a_published_immutable_library_type_does_not_count():
    """String and the boxed numbers are fixed by the language, and a reader that counted
    them would call `private final String name` untestable state."""
    src = '''
class Holder {
  private final String name;
  private final Integer count;
  Holder(String name, Integer count) { this.name = name; this.count = count; }
  String read() { return name + count; }
}
'''
    assert _names(src, "java") == set()


# ---------------------------------------------------------------------------
# The two numbers the change is for
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("lang", sorted(_HOLDER))
def test_the_published_ratio_moves_off_zero_for_the_holder(tmp_path, lang):
    """Before the correction this tree read 0.0 per cent, because every method in it
    reaches its state through a final field and through nothing else."""
    repo = _written(tmp_path, _SOURCE_NAME[lang], _HOLDER[lang])
    ratio = analyze_mutable_state(repo, lang)["value"]
    assert isinstance(ratio, float) and ratio > 0.0


# ---------------------------------------------------------------------------
# The closure, stated as data. Reading the tree and deciding the set are separate
# functions now, so these say what the rule is without a parser in the way.
# ---------------------------------------------------------------------------

_FIXED_INT = {"fixed": True, "names": "int", "array": False}
_LOOSE_INT = {"fixed": False, "names": "int", "array": False}
_IMMUTABLE = frozenset({"int", "String"})


def test_a_class_with_one_loose_field_is_in_the_set():
    assert changing_names({"Holder": (_LOOSE_INT,)}, _IMMUTABLE) == {"Holder"}


def test_a_class_whose_every_field_is_fixed_and_settled_is_not():
    assert changing_names({"Holder": (_FIXED_INT,)}, _IMMUTABLE) == frozenset()


def test_a_class_with_no_fields_is_not():
    """A class holding nothing has nothing that can change."""
    assert changing_names({"Holder": ()}, _IMMUTABLE) == frozenset()


def test_a_fixed_field_naming_a_type_the_tree_does_not_declare_is_in_the_set():
    """The conservative default, and the one that carries most of the field effect."""
    fact = {"fixed": True, "names": "Connection", "array": False}
    assert changing_names({"Holder": (fact,)}, _IMMUTABLE) == {"Holder"}


def test_a_fixed_field_naming_an_array_is_in_the_set():
    fact = {"fixed": True, "names": "String", "array": True}
    assert changing_names({"Holder": (fact,)}, _IMMUTABLE) == {"Holder"}


def test_a_fixed_field_whose_type_the_grammar_never_recorded_is_in_the_set():
    """A type nobody read is not a type anybody settled."""
    fact = {"fixed": True, "names": "", "array": False}
    assert changing_names({"Holder": (fact,)}, _IMMUTABLE) == {"Holder"}


def test_the_set_grows_up_a_chain_one_pass_at_a_time():
    """Three holders over one loose field. Every one of them is in, which is the whole
    reason the passes repeat rather than reading each class once."""
    fields = {
        "Top": ({"fixed": True, "names": "Middle", "array": False},),
        "Middle": ({"fixed": True, "names": "Bottom", "array": False},),
        "Bottom": (_LOOSE_INT,),
    }
    assert changing_names(fields, _IMMUTABLE) == {"Top", "Middle", "Bottom"}


def test_two_classes_holding_each_other_settle_outside_the_set():
    """No depth limit and no visited set: a name enters only when something puts it there,
    and nothing here does."""
    fields = {
        "Left": ({"fixed": True, "names": "Right", "array": False},),
        "Right": ({"fixed": True, "names": "Left", "array": False},),
    }
    assert changing_names(fields, _IMMUTABLE) == frozenset()


def test_a_cycle_with_one_loose_field_pulls_both_classes_in():
    """The other half of the cycle case. Left holds Right, Right holds Left and one loose
    field, so both are in and the passes still end."""
    fields = {
        "Left": ({"fixed": True, "names": "Right", "array": False},),
        "Right": ({"fixed": True, "names": "Left", "array": False}, _LOOSE_INT),
    }
    assert changing_names(fields, _IMMUTABLE) == {"Left", "Right"}


def test_a_nullable_primitive_is_still_settled_by_the_constructor():
    """C# wraps a nullable in its own grammar node, so the type arrives as `string?` and
    misses the immutable list by one character. An int that may be absent is still an int
    the constructor settles, and counting it would make every nullable field state."""
    src = '''
class Holder {
  private readonly string? name;
  private readonly int? count;
  public string Read() { return name + count; }
}
'''
    assert _names(src, "csharp") == set()


def test_a_chain_longer_than_any_depth_limit_still_settles():
    """Sixteen immutable holders in a line, which is longer than the depth limit the first
    draft of this rule carried. The limit failed toward counting, so this tree would have
    read every one of the sixteen as state. Closing the set once has no limit to hit."""
    links = "\n".join(
        f'''
class Link{n} {{
  private final Link{n + 1} next;
  Link{n}(Link{n + 1} next) {{ this.next = next; }}
}}''' for n in range(16))
    src = links + '''
class Link16 {
  private final int rate;
  Link16(int rate) { this.rate = rate; }
}
'''
    assert _names(src, "java") == set()


def test_one_mutable_field_at_the_bottom_of_a_long_chain_reaches_the_top():
    """The same sixteen links, with the last one holding a field the source leaves mutable.
    Every holder above it is now state, which is what the closure is for: no function here
    walks the chain, the set grows one level per pass until it stops growing."""
    links = "\n".join(
        f'''
class Link{n} {{
  private final Link{n + 1} next;
  Link{n}(Link{n + 1} next) {{ this.next = next; }}
}}''' for n in range(16))
    src = links + '''
class Link16 {
  private int depth;
  void bump() { this.depth += 1; }
}
'''
    found = _names(src, "java")
    assert "depth" in found
    assert {"next"} <= found
    assert len(found) == 2, found


def test_a_csharp_property_with_no_setter_holding_an_object_counts():
    """`readonly` and a getter-only property say the same thing about the reference, so
    the same question has to be asked of both. This is the shape C# uses most."""
    src = '''
class Connection {
  private int depth;
  public void Call() { this.depth += 1; }
}

class Holder {
  public Connection Link { get; }
  public void Send() { Link.Call(); }
}
'''
    assert "Link" in _names(src, "csharp")


# ---------------------------------------------------------------------------
# A name two files declare. Keeping one declaration made the answer depend on the
# order the files were walked in, which is how the Python and Rust readers came to
# disagree about 20 of junit4's 1542 functions on 2026-11-08.
# ---------------------------------------------------------------------------

_CALM_HOLDER = {
    "java": 'class Holder { private final String name = "x"; }\n',
    "csharp": 'class Holder { readonly string name = "x"; }\n',
}
_BUSY_HOLDER = {
    "java": "class Holder { private int n; }\n",
    "csharp": "class Holder { int n; }\n",
}
_HOLDER_USER = {
    "java": "class User { private final Holder held; }\n",
    "csharp": "class User { readonly Holder held; }\n",
}


@pytest.mark.parametrize("lang", ["java", "csharp"])
@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_a_name_two_files_declare_counts_if_either_declaration_changes(lang, order):
    """junit4 declares TestClass twice and ComparisonCompactor twice, one of each holding a
    field anybody can write. A bare type cannot say which was meant, so both are read and
    the field counts, whichever order the files arrive in."""
    cfg = LANG_CFG[lang]
    holders = [_CALM_HOLDER[lang], _BUSY_HOLDER[lang]]
    sources = [holders[order[0]], holders[order[1]], _HOLDER_USER[lang]]
    roots = [(_get_parser(lang).parse(src.encode()).root_node, f"f{i}")
             for i, src in enumerate(sources)]
    classes = repo_classes(roots, cfg)
    assert "Holder" in classes["changing"]
    found = set()
    for root, _rel in roots:
        found |= _find_module_mutable_names(root, cfg, classes)
    assert "held" in found, found


@pytest.mark.parametrize("lang", ["java", "csharp"])
def test_one_declaration_of_a_name_still_decides_on_its_own(lang):
    """The negative control: a name declared once and holding nothing that changes stays
    out, so the union above is not simply counting every repeated name."""
    cfg = LANG_CFG[lang]
    roots = [(_get_parser(lang).parse(src.encode()).root_node, f"f{i}")
             for i, src in enumerate([_CALM_HOLDER[lang], _HOLDER_USER[lang]])]
    classes = repo_classes(roots, cfg)
    assert "Holder" not in classes["changing"]
    found = set()
    for root, _rel in roots:
        found |= _find_module_mutable_names(root, cfg, classes)
    assert "held" not in found, found
