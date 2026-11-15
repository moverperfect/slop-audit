"""L1.18p, read against Adam Wasserman's own worked example in each of the four languages.

His `Order` class, from "Cover or concealment?" of 2026-11-03: three public mutators, so six
call orders, and one of them takes a string so the orders run to infinity. Every language here
has to find exactly those three, leave out the private reset and the getter, and say the
parameter is unbounded. A measure that found two or four would be measuring the grammar.

Nothing here replaces a name inside the package. The readings are taken from real source
written into a temporary directory, which is what the module's own caller does.
"""

import pathlib

import pytest
from l1_analyzer import promiscuous

# His example, one class per language. The private reset exists to be excluded, the getter to
# be excluded, and the `final`/`readonly` field to prove a fixed value is not state.
_ORDER = {
    "java": ("Order.java", '''
package shop;

public final class Order {
    private double subtotal;
    private double discount;
    private double total;
    private final String id = "x";

    public void addItem(String name, double price) { this.subtotal += price; }
    public void applyCoupon(double rate) { this.discount = this.subtotal * rate; }
    public void applyTax(double rate) { this.total = (this.subtotal - this.discount) * (1 + rate); }
    public double getTotal() { return this.total; }
    private void reset() { this.subtotal = 0; }
}
'''),
    "csharp": ("Order.cs", '''
namespace Shop;

public class Order
{
    private double subtotal;
    private double discount;
    private double total;

    public void AddItem(string name, double price) { this.subtotal += price; }
    public void ApplyCoupon(double rate) { this.discount = this.subtotal * rate; }
    public void ApplyTax(double rate) { this.total = (this.subtotal - this.discount) * (1 + rate); }
    public double Read() { return this.total; }
    private void Reset() { this.subtotal = 0; }
}
'''),
    "typescript": ("order.ts", '''
export class Order {
  private subtotal = 0;
  private discount = 0;
  private total = 0;

  addItem(name: string, price: number): void { this.subtotal += price; }
  applyCoupon(rate: number): void { this.discount = this.subtotal * rate; }
  applyTax(rate: number): void { this.total = (this.subtotal - this.discount) * (1 + rate); }
  read(): number { return this.total; }
  private _reset(): void { this.subtotal = 0; }
}
'''),
    "python": ("order.py", '''
class Order:
    def __init__(self):
        self.subtotal = 0.0
        self.discount = 0.0
        self.total = 0.0

    def add_item(self, name: str, price: float) -> None:
        self.subtotal += price

    def apply_coupon(self, rate: float) -> None:
        self.discount = self.subtotal * rate

    def apply_tax(self, rate: float) -> None:
        self.total = (self.subtotal - self.discount) * (1 + rate)

    def read(self) -> float:
        return self.total

    def _reset(self) -> None:
        self.subtotal = 0.0
'''),
}


def _written(tmp_path: pathlib.Path, lang: str) -> pathlib.Path:
    name, source = _ORDER[lang]
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / name).write_text(source)
    return tmp_path


@pytest.mark.parametrize("lang", sorted(_ORDER))
def test_his_order_example_reads_the_same_in_every_language(tmp_path, lang):
    """Three public mutators, so three factorial is six call orders, and one unbounded
    parameter. A language reading two or four would be measuring its own grammar."""
    got = promiscuous.promiscuous_state(_written(tmp_path, lang), lang)
    assert not isinstance(got, str), got
    assert got["classes"] == 1
    assert got["promiscuous_classes"] == 1
    assert got["promiscuous_class_pct"] == 100.0
    assert got["median_mutators"] == 3, "his worked example has three public mutators"
    assert got["unbounded_class_pct"] == 100.0, "addItem takes a string"


@pytest.mark.parametrize("lang", sorted(_ORDER))
def test_the_private_mutator_and_the_getter_are_left_out(tmp_path, lang):
    """Each fixture carries one private writer and one public reader beyond the three.

    Counting the private one would make access control mean nothing; counting the reader would
    make every class with a getter promiscuous."""
    cfg = promiscuous.LANG_CFG[lang]
    roots, _ = promiscuous._parsed_roots(_written(tmp_path, lang), lang, cfg)
    reading = next(promiscuous._read_class(node, lang, cfg)
                   for node in promiscuous._classes(roots, lang))
    names = {m["name"] for m in reading["mutators"]}
    assert len(names) == 3, names
    assert not any(n.lower().startswith(("reset", "_reset")) for n in names)
    assert not any(n.lower() in ("gettotal", "read") for n in names)


def test_a_class_whose_fields_are_all_fixed_is_not_promiscuous(tmp_path):
    """A final field is a value the constructor fixed, not state. Counting it would make
    every immutable class promiscuous, which would make the measure say nothing."""
    (tmp_path / "Fixed.java").write_text('''
package shop;

public final class Fixed {
    private final double rate;
    private final String name;
    public Fixed(double rate, String name) { this.rate = rate; this.name = name; }
    public double apply(double amount) { return amount * this.rate; }
}
''')
    got = promiscuous.promiscuous_state(tmp_path, "java")
    assert not isinstance(got, str), got
    assert got["classes"] == 1 and got["promiscuous_classes"] == 0
    assert got["promiscuous_class_pct"] == 0.0


def test_one_public_mutator_is_not_yet_a_combinatorial_problem(tmp_path):
    """Two or more, because one mutator admits one call order and the argument is about the
    permutations."""
    (tmp_path / "One.java").write_text('''
package shop;

public class One {
    private int count;
    public void bump() { this.count += 1; }
    public int read() { return this.count; }
}
''')
    got = promiscuous.promiscuous_state(tmp_path, "java")
    assert not isinstance(got, str), got
    assert got["promiscuous_classes"] == 0


def test_a_container_parameter_is_unbounded_whatever_it_holds(tmp_path):
    """A list of orders is a list. What it holds does not make the set of values smaller."""
    (tmp_path / "Bag.java").write_text('''
package shop;

public class Bag {
    private int size;
    private int weight;
    public void fill(java.util.List<Order> items) { this.size = items.size(); }
    public void weigh(double each) { this.weight = this.size; }
}
''')
    got = promiscuous.promiscuous_state(tmp_path, "java")
    assert not isinstance(got, str), got
    assert got["promiscuous_classes"] == 1
    assert got["unbounded_class_pct"] == 100.0


def test_a_class_with_only_scalar_parameters_is_counted_but_not_unbounded(tmp_path):
    """The two counts are separate. Such a class has a factorial problem and a finite one,
    which is exactly the distinction his argument turns on."""
    (tmp_path / "Scalar.java").write_text('''
package shop;

public class Scalar {
    private int a;
    private int b;
    public void setA(int v) { this.a = v; }
    public void setB(boolean flag) { this.b = flag ? 1 : 0; }
}
''')
    got = promiscuous.promiscuous_state(tmp_path, "java")
    assert not isinstance(got, str), got
    assert got["promiscuous_classes"] == 1
    assert got["unbounded_class_pct"] == 0.0


def test_an_unannotated_python_parameter_counts_as_unbounded(tmp_path):
    """It accepts anything the caller passes, which is a larger set than any named type.
    Reading it as bounded would reward leaving the annotation off."""
    (tmp_path / "loose.py").write_text('''
class Loose:
    def __init__(self):
        self.a = 0
        self.b = 0

    def set_a(self, value):
        self.a = value

    def set_b(self, value: int) -> None:
        self.b = value
''')
    got = promiscuous.promiscuous_state(tmp_path, "python")
    assert not isinstance(got, str), got
    assert got["promiscuous_classes"] == 1
    assert got["unbounded_class_pct"] == 100.0


def test_a_csharp_property_with_a_setter_counts_as_one_mutator(tmp_path):
    """To a caller a settable property is a public method that writes a field, spelled
    shorter. Leaving it out would miss the way C# code most often exposes its state."""
    (tmp_path / "Prop.cs").write_text('''
namespace Shop;

public class Prop
{
    public int Width { get; set; }
    public int Height { get; set; }
    public int Depth { get; }
}
''')
    got = promiscuous.promiscuous_state(tmp_path, "csharp")
    assert not isinstance(got, str), got
    assert got["promiscuous_classes"] == 1, "two settable properties are two mutators"
    assert got["median_mutators"] == 2


def test_a_language_nobody_wrote_the_rule_for_is_refused_by_name(tmp_path):
    """Five of the nine languages this analyzer parses have no rule here. A number from a
    rule nobody wrote would read as a measurement."""
    (tmp_path / "main.go").write_text("package main\n\nfunc main() {}\n")
    got = promiscuous.promiscuous_state(tmp_path, "go")
    assert isinstance(got, str)
    assert "go" in got and "not" in got


def test_a_repository_with_no_classes_is_told_so_rather_than_scored_zero(tmp_path):
    """Zero per cent reads as a repository whose classes are all clean. No classes at all is
    a different fact and sends a reader somewhere else."""
    (tmp_path / "plain.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n")
    got = promiscuous.promiscuous_state(tmp_path, "python")
    assert isinstance(got, str)
    assert "no python classes" in got


def test_every_reading_names_the_access_control_rule_it_used(tmp_path):
    """Two languages here are read on a convention rather than a rule, and a reader comparing
    them has to know which was applied to which."""
    for lang in sorted(_ORDER):
        got = promiscuous.promiscuous_state(_written(tmp_path / lang, lang), lang)
        assert not isinstance(got, str), got
        assert got["access_control_rule"] == promiscuous.PROMISCUITY[lang]["rule"]
        assert got["access_control_rule"].strip()


def test_the_two_languages_without_access_control_say_so(tmp_path):
    """The design risk this records: Python and TypeScript enforce nothing, so without the
    underscore convention every method would count and both would score near a hundred per
    cent by language design rather than by anything about the code."""
    assert promiscuous.PROMISCUITY["python"]["enforced"] is False
    assert promiscuous.PROMISCUITY["typescript"]["enforced"] is False
    assert promiscuous.PROMISCUITY["java"]["enforced"] is True
    assert promiscuous.PROMISCUITY["csharp"]["enforced"] is True
    for lang in ("python", "typescript"):
        assert "underscore" in promiscuous.PROMISCUITY[lang]["rule"]


# --------------------------------------------------------------------------------------
# The call-site count the amendment of 2026-11-05 undertakes to report. Absent from the
# module until 2026-11-10, so the panel would have run 300 repositories again without it.
# --------------------------------------------------------------------------------------

_CALLERS = {
    "java": ("Checkout.java", '''
package shop;

public class Checkout {
    public void run(Order order) {
        order.addItem("pen", 2.0);
        order.applyCoupon(0.1);
        order.applyTax(0.2);
        order.getTotal();
    }
}
'''),
    "csharp": ("Checkout.cs", '''
namespace Shop;

public class Checkout
{
    public void Run(Order order)
    {
        order.AddItem("pen", 2.0);
        order.ApplyCoupon(0.1);
        order.ApplyTax(0.2);
    }
}
'''),
    "python": ("checkout.py", '''
def run(order):
    order.add_item("pen", 2.0)
    order.apply_coupon(0.1)
    order.apply_tax(0.2)
    order.get_total()
'''),
    "typescript": ("checkout.ts", '''
export function run(order: Order): void {
  order.addItem("pen", 2.0);
  order.applyCoupon(0.1);
  order.applyTax(0.2);
}
'''),
}


@pytest.mark.parametrize("lang", sorted(_CALLERS))
def test_calls_to_a_public_mutator_are_counted(tmp_path, lang):
    """Three calls to his three mutators, from a second file. The getter is not a mutator,
    so a call to it is not counted."""
    where = _written(tmp_path, lang)
    name, source = _CALLERS[lang]
    (where / name).write_text(source)
    got = promiscuous.promiscuous_state(where, lang)
    assert isinstance(got, dict), got
    total = got["mutator_calls_by_type"] + got["mutator_calls_by_name"]
    assert total == 3, (lang, total, got)


@pytest.mark.parametrize("lang,by_type", [("java", True), ("csharp", True),
                                          ("python", False), ("typescript", False)])
def test_the_split_follows_the_language_not_the_call(tmp_path, lang, by_type):
    """Java and C# declare the receiver's type at the call site, so their counts are
    resolved. Python and TypeScript do not, so theirs are name matches and upper bounds."""
    where = _written(tmp_path, lang)
    name, source = _CALLERS[lang]
    (where / name).write_text(source)
    got = promiscuous.promiscuous_state(where, lang)
    assert isinstance(got, dict), got
    if by_type:
        assert got["mutator_calls_by_type"] == 3 and got["mutator_calls_by_name"] == 0
    else:
        assert got["mutator_calls_by_name"] == 3 and got["mutator_calls_by_type"] == 0


def test_a_class_nothing_calls_still_counts_as_promiscuous(tmp_path):
    """The amendment says the count never gates: a programmer can add a caller tomorrow.
    So his Order alone, with no caller anywhere, keeps its promiscuity and reports zero
    calls."""
    got = promiscuous.promiscuous_state(_written(tmp_path, "java"), "java")
    assert isinstance(got, dict), got
    assert got["promiscuous_class_pct"] == 100.0
    assert got["mutator_calls_by_type"] == 0 and got["mutator_calls_by_name"] == 0
