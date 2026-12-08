//! L1.18p: promiscuous state mutation. Ported from l1_analyzer.promiscuous.
//!
//! Not a registered indicator: reported beside L1.18 / L1.18b, no threshold, no band.
//! The unit is the class. Four published numbers: share of classes with mutable fields
//! and two or more public methods that write them; median such methods per class; share
//! of those classes where a mutator takes an unbounded type; share of functions touching
//! a field one of those methods writes.
//!
//! Four languages. Java and C# enforce private, so the modifier decides. TypeScript and
//! Python do not, so a leading underscore counts as private and every row names the rule.

use crate::lang_cfg::LangCfg;
use crate::lang_spec::LangSpec;
use crate::nodes::{children, descendants, field, text};
use crate::{lang, lang_spec, Indicator};
use std::collections::HashSet;
use std::path::Path;
use tree_sitter::Node;

struct Promiscuity {
    fields: &'static [&'static str],
    properties: &'static [&'static str],
    enforced: bool,
    public: &'static str,
    rule: &'static str,
    unbounded: &'static [&'static str],
    unbounded_nodes: &'static [&'static str],
}

const JAVA: Promiscuity = Promiscuity {
    fields: &["field_declaration"],
    properties: &[],
    enforced: true,
    public: "public",
    rule: "Java enforces private, so the declaration says whether a method is public",
    unbounded: &["String", "CharSequence", "List", "ArrayList", "Collection", "Iterable",
                 "Map", "HashMap", "Set", "HashSet", "Object"],
    unbounded_nodes: &["array_type"],
};

const CSHARP: Promiscuity = Promiscuity {
    fields: &["field_declaration"],
    properties: &["property_declaration"],
    enforced: true,
    public: "public",
    rule: "C# enforces private, so the declaration says whether a member is public",
    unbounded: &["string", "List", "IList", "IEnumerable", "ICollection", "Dictionary",
                 "IDictionary", "HashSet", "object"],
    unbounded_nodes: &["array_type"],
};

const TYPESCRIPT: Promiscuity = Promiscuity {
    fields: &["public_field_definition"],
    properties: &[],
    enforced: false,
    public: "public",
    rule: "TypeScript defaults to public, so a leading underscore counts as private",
    unbounded: &["string", "Array", "ReadonlyArray", "Map", "Record", "object", "any",
                 "unknown"],
    unbounded_nodes: &["array_type", "object_type"],
};

const PYTHON: Promiscuity = Promiscuity {
    fields: &[],
    properties: &[],
    enforced: false,
    public: "",
    rule: "Python enforces nothing, so a leading underscore counts as private",
    unbounded: &["str", "bytes", "list", "List", "dict", "Dict", "set", "Set", "tuple",
                 "Tuple", "Any", "object"],
    unbounded_nodes: &[],
};

/// Alphabetical, matching `', '.join(sorted(PROMISCUITY))` on the reference.
const SUPPORTED: &str = "csharp, java, python, typescript";

const MODIFIER_KINDS: &[&str] = &["modifiers", "modifier", "accessibility_modifier"];
const MEMBER_CALLEE: &[&str] = &[
    "field_access", "attribute", "member_access_expression", "member_expression",
];

fn promiscuity(lang: &str) -> Option<&'static Promiscuity> {
    match lang {
        "java" => Some(&JAVA),
        "csharp" => Some(&CSHARP),
        "typescript" => Some(&TYPESCRIPT),
        "python" => Some(&PYTHON),
        _ => None,
    }
}

fn call_spelling(lang: &str) -> Option<(&'static [&'static str], bool)> {
    match lang {
        "java" => Some((&["method_invocation"], true)),
        "csharp" => Some((&["invocation_expression"], true)),
        "typescript" => Some((&["call_expression"], false)),
        "python" => Some((&["call"], false)),
        _ => None,
    }
}

fn deep_nodes<'t>(root: Node<'t>, kinds: &[&str]) -> Vec<Node<'t>> {
    descendants(root).into_iter().filter(|n| kinds.contains(&n.kind())).collect()
}

fn named(node: Node, src: &[u8]) -> String {
    text(field(Some(node), "name"), src)
}

fn modifiers(node: Node, src: &[u8]) -> HashSet<String> {
    let mut out = HashSet::new();
    for child in children(node) {
        if MODIFIER_KINDS.contains(&child.kind()) {
            for word in text(Some(child), src).split_whitespace() {
                out.insert(word.to_string());
            }
        }
    }
    out
}

fn is_public(node: Node, row: &Promiscuity, name: &str, src: &[u8]) -> bool {
    if !row.enforced {
        return !name.starts_with('_');
    }
    modifiers(node, src).contains(row.public)
}

fn declared_names(field_node: Node, src: &[u8]) -> Vec<String> {
    let mut out = Vec::new();
    for child in children(field_node).into_iter().filter(|c| c.is_named()) {
        if matches!(child.kind(), "variable_declarator" | "variable_declaration") {
            let n = named(child, src);
            if !n.is_empty() {
                out.push(n);
            }
        } else if child.kind() == "identifier" {
            let n = text(Some(child), src);
            if !n.is_empty() {
                out.push(n);
            }
        }
    }
    out
}

fn mutable_fields(class_node: Node, row: &Promiscuity, cfg: &LangCfg, src: &[u8]) -> HashSet<String> {
    let mut out = HashSet::new();
    for field_node in deep_nodes(class_node, row.fields) {
        if modifiers(field_node, src).iter().any(|m| cfg.immutable_modifiers.contains(&m.as_str())) {
            continue;
        }
        out.extend(declared_names(field_node, src));
    }
    out
}

fn written_fields(method: Node, spec: &LangSpec, cfg: &LangCfg, src: &[u8]) -> HashSet<String> {
    let mut out = HashSet::new();
    for assignment in deep_nodes(method, spec.assign_types) {
        let Some(left) = field(Some(assignment), "left") else { continue };
        if left.kind() != cfg.member_access {
            continue;
        }
        let holder = field(Some(left), "object").or_else(|| field(Some(left), "expression"));
        if !cfg.this_ident.contains(&text(holder, src).as_str()) {
            continue;
        }
        let name = field(Some(left), "field")
            .or_else(|| field(Some(left), "property"))
            .or_else(|| field(Some(left), "attribute"))
            .or_else(|| field(Some(left), "name"));
        let written = text(name, src);
        if !written.is_empty() {
            out.insert(written);
        }
    }
    out
}

fn takes_unbounded(method: Node, row: &Promiscuity, spec: &LangSpec, src: &[u8]) -> bool {
    for parameter in deep_nodes(method, spec.typed_param_types) {
        let Some(declared) = field(Some(parameter), "type") else {
            if !row.enforced {
                return true;
            }
            continue;
        };
        if row.unbounded_nodes.contains(&declared.kind()) {
            return true;
        }
        let raw = text(Some(declared), src);
        let head = raw.trim_start_matches(':')
            .split('<').next().unwrap_or("")
            .split('[').next().unwrap_or("")
            .trim();
        let head = head.rsplit('.').next().unwrap_or(head);
        if row.unbounded.contains(&head) {
            return true;
        }
    }
    false
}

fn untyped_parameters(method: Node, cfg: &LangCfg, src: &[u8]) -> bool {
    for parameters in deep_nodes(method, &["parameters", "formal_parameters"]) {
        for child in children(parameters).into_iter().filter(|c| c.is_named()) {
            if child.kind() == "identifier"
                && !cfg.this_ident.contains(&text(Some(child), src).as_str())
            {
                return true;
            }
        }
    }
    false
}

struct Mutator {
    name: String,
    unbounded: bool,
}

struct ClassReading {
    mutators: Vec<Mutator>,
    written: HashSet<String>,
}

fn read_class(
    class_node: Node, row: &Promiscuity, spec: &LangSpec, cfg: &LangCfg, src: &[u8],
) -> ClassReading {
    let declared = mutable_fields(class_node, row, cfg, src);
    let mut members: Vec<&str> = spec.func_types.to_vec();
    members.extend(row.properties.iter().copied());
    let mut mutators = Vec::new();
    let mut written = HashSet::new();
    for method in deep_nodes(class_node, &members) {
        let name = named(method, src);
        if name.is_empty() || !is_public(method, row, &name, src) {
            continue;
        }
        let writes = if row.properties.contains(&method.kind()) {
            let accessors = deep_nodes(method, &["accessor_declaration"]);
            if !accessors.iter().any(|a| text(Some(*a), src).trim().starts_with("set")) {
                continue;
            }
            HashSet::from([name.clone()])
        } else {
            let mut writes = written_fields(method, spec, cfg, src);
            if !declared.is_empty() {
                writes.retain(|w| declared.contains(w));
            }
            writes
        };
        if writes.is_empty() {
            continue;
        }
        let unbounded = takes_unbounded(method, row, spec, src)
            || (!row.enforced && untyped_parameters(method, cfg, src));
        written.extend(writes);
        mutators.push(Mutator { name, unbounded });
    }
    ClassReading { mutators, written }
}

fn functions_touching(
    files: &[(String, tree_sitter::Tree, Vec<u8>)], spec: &LangSpec, cfg: &LangCfg,
    written: &HashSet<String>,
) -> (usize, usize) {
    let mut touching = 0usize;
    let mut total = 0usize;
    for (_rel, tree, src) in files {
        for function in deep_nodes(tree.root_node(), spec.func_types) {
            total += 1;
            for access in deep_nodes(function, &[cfg.member_access]) {
                let name = field(Some(access), "field")
                    .or_else(|| field(Some(access), "property"))
                    .or_else(|| field(Some(access), "attribute"))
                    .or_else(|| field(Some(access), "name"));
                if written.contains(&text(name, src)) {
                    touching += 1;
                    break;
                }
            }
        }
    }
    (touching, total)
}

fn called_name(node: Node, src: &[u8]) -> String {
    let Some(callee) = field(Some(node), "function").or_else(|| field(Some(node), "name")) else {
        return String::new();
    };
    if MEMBER_CALLEE.contains(&callee.kind()) {
        let part = field(Some(callee), "field")
            .or_else(|| field(Some(callee), "attribute"))
            .or_else(|| field(Some(callee), "name"))
            .or_else(|| field(Some(callee), "property"));
        return text(part, src);
    }
    if node.kind() == "method_invocation" {
        return text(field(Some(node), "name"), src);
    }
    String::new()
}

fn call_sites(
    files: &[(String, tree_sitter::Tree, Vec<u8>)], lang: &str, mutators: &HashSet<String>,
) -> (usize, usize) {
    let Some((nodes, declares_receiver)) = call_spelling(lang) else { return (0, 0) };
    if mutators.is_empty() {
        return (0, 0);
    }
    let mut hits = 0usize;
    for (_rel, tree, src) in files {
        for node in deep_nodes(tree.root_node(), nodes) {
            if mutators.contains(&called_name(node, src)) {
                hits += 1;
            }
        }
    }
    if declares_receiver { (hits, 0) } else { (0, hits) }
}

/// Python 3 `round(x, 1)`: the IEEE-754 value, then round-half-even at one decimal.
fn python_round1(x: f64) -> f64 {
    (x * 10.0).round_ties_even() / 10.0
}

/// Python 3 `round(numer / denom * 100, 1)`.
///
/// The product is the same float the reference stores. An exact 23/80 is 28.75, but
/// the IEEE value is 28.749999999999996, so Python prints 28.7 rather than 28.8.
fn ratio_pct(numer: usize, denom: usize) -> f64 {
    if denom == 0 {
        return 0.0;
    }
    python_round1(numer as f64 / denom as f64 * 100.0)
}

fn median(mut counts: Vec<usize>) -> f64 {
    counts.sort_unstable();
    let n = counts.len();
    if n % 2 == 1 {
        counts[n / 2] as f64
    } else {
        (counts[n / 2 - 1] + counts[n / 2]) as f64 / 2.0
    }
}

/// One repository reading: the four published numbers, or the reason there is none.
#[derive(Debug)]
pub struct Reading {
    pub promiscuous_class_pct: f64,
    pub median_mutators: f64,
    pub unbounded_class_pct: f64,
    pub functions_touching_pct: f64,
    pub classes: usize,
    pub promiscuous_classes: usize,
    pub access_control_rule: &'static str,
    pub mutator_calls_by_type: usize,
    pub mutator_calls_by_name: usize,
}

fn details_of(r: &Reading) -> String {
    format!(
        "{}/{} classes, median {:.1} mutators, {:.1}% unbounded, {:.1}% of functions touch \
         written fields; {}; {} calls by type, {} by name",
        r.promiscuous_classes, r.classes, r.median_mutators, r.unbounded_class_pct,
        r.functions_touching_pct, r.access_control_rule,
        r.mutator_calls_by_type, r.mutator_calls_by_name
    )
}

pub fn promiscuous_state(repo: &Path, lang: &str) -> Result<Reading, String> {
    let Some(row) = promiscuity(lang) else {
        return Err(format!(
            "promiscuous state mutation is defined for {SUPPORTED} and not for {lang}"
        ));
    };
    let Some(cfg) = lang::cfg(lang) else {
        return Err(format!("no tree-sitter config for {lang}"));
    };
    let Some(spec) = lang_spec::spec_for(lang) else {
        return Err(format!("no language vocabulary for {lang}"));
    };
    let (files, _skipped) = crate::production_files(repo, lang);
    if files.is_empty() {
        return Err(format!("no {lang} production files were parsed"));
    }
    let mut readings = Vec::new();
    for (_rel, tree, src) in &files {
        for node in deep_nodes(tree.root_node(), spec.class_types) {
            readings.push(read_class(node, row, spec, cfg, src));
        }
    }
    if readings.is_empty() {
        return Err(format!(
            "no {lang} classes were found, so there is no class-held state to read"
        ));
    }
    let promiscuous: Vec<&ClassReading> = readings.iter().filter(|r| r.mutators.len() >= 2).collect();
    let counts: Vec<usize> = promiscuous.iter().map(|r| r.mutators.len()).collect();
    let unbounded_n = promiscuous.iter()
        .filter(|r| r.mutators.iter().any(|m| m.unbounded)).count();
    let mut written = HashSet::new();
    for r in &promiscuous {
        written.extend(r.written.iter().cloned());
    }
    let (touching, functions) = functions_touching(&files, spec, cfg, &written);
    let named: HashSet<String> = promiscuous.iter()
        .flat_map(|r| r.mutators.iter().filter(|m| !m.name.is_empty()).map(|m| m.name.clone()))
        .collect();
    let (by_type, by_name) = call_sites(&files, lang, &named);
    Ok(Reading {
        promiscuous_class_pct: ratio_pct(promiscuous.len(), readings.len()),
        median_mutators: if counts.is_empty() { 0.0 } else { python_round1(median(counts)) },
        unbounded_class_pct: if promiscuous.is_empty() {
            0.0
        } else {
            ratio_pct(unbounded_n, promiscuous.len())
        },
        functions_touching_pct: if functions == 0 {
            0.0
        } else {
            ratio_pct(touching, functions)
        },
        classes: readings.len(),
        promiscuous_classes: promiscuous.len(),
        access_control_rule: row.rule,
        mutator_calls_by_type: by_type,
        mutator_calls_by_name: by_name,
    })
}

pub fn analyze(repo: &Path, language: &str) -> Indicator {
    match promiscuous_state(repo, language) {
        Ok(reading) => Indicator {
            code: "L1.18p".into(),
            label: "promiscuous-state".into(),
            value: format!("{:.1}", reading.promiscuous_class_pct),
            band: "n/a".into(),
            details: details_of(&reading),
        },
        Err(reason) => Indicator {
            code: "L1.18p".into(),
            label: "promiscuous-state".into(),
            value: "n/a".into(),
            band: "n/a".into(),
            details: reason,
        },
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::path::PathBuf;

    fn scratch(tag: &str, files: &[(&str, &str)]) -> PathBuf {
        let root = std::env::temp_dir().join(format!(
            "slop-l118p-{tag}-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        let _ = fs::remove_dir_all(&root);
        fs::create_dir_all(&root).unwrap();
        for (name, src) in files {
            fs::write(root.join(name), src).unwrap();
        }
        root
    }

    const JAVA_ORDER: &str = r#"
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
"#;

    const CS_ORDER: &str = r#"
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
"#;

    const TS_ORDER: &str = r#"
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
"#;

    const PY_ORDER: &str = r#"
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
"#;

    fn order(lang: &str) -> (&'static str, &'static str) {
        match lang {
            "java" => ("Order.java", JAVA_ORDER),
            "csharp" => ("Order.cs", CS_ORDER),
            "typescript" => ("order.ts", TS_ORDER),
            "python" => ("order.py", PY_ORDER),
            _ => panic!("{lang}"),
        }
    }

    fn reading(lang: &str) -> (PathBuf, Reading) {
        let (name, src) = order(lang);
        let root = scratch(lang, &[(name, src)]);
        let got = promiscuous_state(&root, lang).unwrap_or_else(|e| panic!("{lang}: {e}"));
        (root, got)
    }

    #[test]
    fn his_order_example_reads_the_same_in_every_language() {
        for lang in ["csharp", "java", "python", "typescript"] {
            let (root, got) = reading(lang);
            assert_eq!(got.classes, 1, "{lang}");
            assert_eq!(got.promiscuous_classes, 1, "{lang}");
            assert_eq!(got.promiscuous_class_pct, 100.0, "{lang}");
            assert_eq!(got.median_mutators, 3.0, "{lang} three public mutators");
            assert_eq!(got.unbounded_class_pct, 100.0, "{lang} addItem takes a string");
            let _ = fs::remove_dir_all(root);
        }
    }

    #[test]
    fn the_private_mutator_and_the_getter_are_left_out() {
        for lang in ["csharp", "java", "python", "typescript"] {
            let (name, src) = order(lang);
            let root = scratch(&format!("names-{lang}"), &[(name, src)]);
            let row = promiscuity(lang).unwrap();
            let cfg = lang::cfg(lang).unwrap();
            let spec = lang_spec::spec_for(lang).unwrap();
            let (files, _) = crate::production_files(&root, lang);
            let mut names = HashSet::new();
            for (_rel, tree, src) in &files {
                for node in deep_nodes(tree.root_node(), spec.class_types) {
                    let reading = read_class(node, row, spec, cfg, src);
                    names.extend(reading.mutators.into_iter().map(|m| m.name));
                }
            }
            assert_eq!(names.len(), 3, "{lang} {names:?}");
            assert!(!names.iter().any(|n| n.to_lowercase().starts_with("reset")
                || n.to_lowercase().starts_with("_reset")), "{lang} {names:?}");
            assert!(!names.iter().any(|n| {
                let l = n.to_lowercase();
                l == "gettotal" || l == "read"
            }), "{lang} {names:?}");
            let _ = fs::remove_dir_all(root);
        }
    }

    #[test]
    fn a_class_whose_fields_are_all_fixed_is_not_promiscuous() {
        let root = scratch("fixed", &[("Fixed.java", r#"
package shop;
public final class Fixed {
    private final double rate;
    private final String name;
    public Fixed(double rate, String name) { this.rate = rate; this.name = name; }
    public double apply(double amount) { return amount * this.rate; }
}
"#)]);
        let got = promiscuous_state(&root, "java").unwrap();
        assert_eq!(got.classes, 1);
        assert_eq!(got.promiscuous_classes, 0);
        assert_eq!(got.promiscuous_class_pct, 0.0);
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn one_public_mutator_is_not_yet_a_combinatorial_problem() {
        let root = scratch("one", &[("One.java", r#"
package shop;
public class One {
    private int count;
    public void bump() { this.count += 1; }
    public int read() { return this.count; }
}
"#)]);
        let got = promiscuous_state(&root, "java").unwrap();
        assert_eq!(got.promiscuous_classes, 0);
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn a_container_parameter_is_unbounded_whatever_it_holds() {
        let root = scratch("bag", &[("Bag.java", r#"
package shop;
public class Bag {
    private int size;
    private int weight;
    public void fill(java.util.List<Order> items) { this.size = items.size(); }
    public void weigh(double each) { this.weight = this.size; }
}
"#)]);
        let got = promiscuous_state(&root, "java").unwrap();
        assert_eq!(got.promiscuous_classes, 1);
        assert_eq!(got.unbounded_class_pct, 100.0);
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn a_class_with_only_scalar_parameters_is_counted_but_not_unbounded() {
        let root = scratch("scalar", &[("Scalar.java", r#"
package shop;
public class Scalar {
    private int a;
    private int b;
    public void setA(int v) { this.a = v; }
    public void setB(boolean flag) { this.b = flag ? 1 : 0; }
}
"#)]);
        let got = promiscuous_state(&root, "java").unwrap();
        assert_eq!(got.promiscuous_classes, 1);
        assert_eq!(got.unbounded_class_pct, 0.0);
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn an_unannotated_python_parameter_counts_as_unbounded() {
        let root = scratch("loose", &[("loose.py", r#"
class Loose:
    def __init__(self):
        self.a = 0
        self.b = 0
    def set_a(self, value):
        self.a = value
    def set_b(self, value: int) -> None:
        self.b = value
"#)]);
        let got = promiscuous_state(&root, "python").unwrap();
        assert_eq!(got.promiscuous_classes, 1);
        assert_eq!(got.unbounded_class_pct, 100.0);
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn a_csharp_property_with_a_setter_counts_as_one_mutator() {
        let root = scratch("prop", &[("Prop.cs", r#"
namespace Shop;
public class Prop
{
    public int Width { get; set; }
    public int Height { get; set; }
    public int Depth { get; }
}
"#)]);
        let got = promiscuous_state(&root, "csharp").unwrap();
        assert_eq!(got.promiscuous_classes, 1, "two settable properties are two mutators");
        assert_eq!(got.median_mutators, 2.0);
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn a_language_nobody_wrote_the_rule_for_is_refused_by_name() {
        let root = scratch("go", &[("main.go", "package main\n\nfunc main() {}\n")]);
        let got = promiscuous_state(&root, "go").unwrap_err();
        assert!(got.contains("go") && got.contains("not"), "{got}");
        let row = analyze(&root, "go");
        assert_eq!(row.value, "n/a");
        assert_eq!(row.band, "n/a");
        assert_ne!(row.band, "not measured");
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn a_repository_with_no_classes_is_told_so_rather_than_scored_zero() {
        let root = scratch("noclass", &[("plain.py", "def add(a: int, b: int) -> int:\n    return a + b\n")]);
        let got = promiscuous_state(&root, "python").unwrap_err();
        assert!(got.contains("no python classes"), "{got}");
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn every_reading_names_the_access_control_rule_it_used() {
        for lang in ["csharp", "java", "python", "typescript"] {
            let (root, got) = reading(lang);
            assert_eq!(got.access_control_rule, promiscuity(lang).unwrap().rule);
            assert!(!got.access_control_rule.trim().is_empty());
            let _ = fs::remove_dir_all(root);
        }
    }

    #[test]
    fn the_two_languages_without_access_control_say_so() {
        assert!(!PYTHON.enforced && !TYPESCRIPT.enforced);
        assert!(JAVA.enforced && CSHARP.enforced);
        assert!(PYTHON.rule.contains("underscore"));
        assert!(TYPESCRIPT.rule.contains("underscore"));
    }

    fn with_callers(lang: &str) -> (PathBuf, Reading) {
        let (order_name, order_src) = order(lang);
        let (call_name, call_src) = match lang {
            "java" => ("Checkout.java", r#"
package shop;
public class Checkout {
    public void run(Order order) {
        order.addItem("pen", 2.0);
        order.applyCoupon(0.1);
        order.applyTax(0.2);
        order.getTotal();
    }
}
"#),
            "csharp" => ("Checkout.cs", r#"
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
"#),
            "python" => ("checkout.py", r#"
def run(order):
    order.add_item("pen", 2.0)
    order.apply_coupon(0.1)
    order.apply_tax(0.2)
    order.get_total()
"#),
            "typescript" => ("checkout.ts", r#"
export function run(order: Order): void {
  order.addItem("pen", 2.0);
  order.applyCoupon(0.1);
  order.applyTax(0.2);
}
"#),
            _ => panic!("{lang}"),
        };
        let root = scratch(&format!("calls-{lang}"), &[(order_name, order_src), (call_name, call_src)]);
        let got = promiscuous_state(&root, lang).unwrap_or_else(|e| panic!("{lang}: {e}"));
        (root, got)
    }

    #[test]
    fn calls_to_a_public_mutator_are_counted() {
        for lang in ["csharp", "java", "python", "typescript"] {
            let (root, got) = with_callers(lang);
            let total = got.mutator_calls_by_type + got.mutator_calls_by_name;
            assert_eq!(total, 3, "{lang} {total} {:?}", (
                got.mutator_calls_by_type, got.mutator_calls_by_name));
            let _ = fs::remove_dir_all(root);
        }
    }

    #[test]
    fn the_split_follows_the_language_not_the_call() {
        for (lang, by_type) in [("java", true), ("csharp", true), ("python", false),
                                ("typescript", false)] {
            let (root, got) = with_callers(lang);
            if by_type {
                assert_eq!(got.mutator_calls_by_type, 3, "{lang}");
                assert_eq!(got.mutator_calls_by_name, 0, "{lang}");
            } else {
                assert_eq!(got.mutator_calls_by_name, 3, "{lang}");
                assert_eq!(got.mutator_calls_by_type, 0, "{lang}");
            }
            let _ = fs::remove_dir_all(root);
        }
    }

    #[test]
    fn a_class_nothing_calls_still_counts_as_promiscuous() {
        let (root, got) = reading("java");
        assert_eq!(got.promiscuous_class_pct, 100.0);
        assert_eq!(got.mutator_calls_by_type, 0);
        assert_eq!(got.mutator_calls_by_name, 0);
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn ratio_pct_matches_python_round_half_even() {
        assert_eq!(ratio_pct(1, 1), 100.0);
        assert_eq!(ratio_pct(0, 1), 0.0);
        assert_eq!(ratio_pct(1, 3), 33.3);
        assert_eq!(ratio_pct(2, 3), 66.7);
        assert_eq!(ratio_pct(1, 16), 6.2);
        assert_eq!(ratio_pct(3, 16), 18.8);
        // Halfway in the rationals, not in IEEE-754: Python's stored float wins.
        assert_eq!(ratio_pct(23, 80), 28.7);
        assert_eq!(ratio_pct(49, 80), 61.3);
    }
}
