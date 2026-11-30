//! Where a plain-name callee lives: in this file, or nowhere this reader follows.
//!
//! Ported from l1_analyzer.state_callees, same-file half first. A state handed to one of
//! this repository's own functions was every `unmodeled_callee` the reader could have
//! opened and had not. The helper is read ONE LEVEL deep: the parameter the state was
//! passed as is found, and that parameter's references are read with the same rows the
//! state's own references get. A second hop stays silent.
//!
//! Cross-file imports (package.json, tsconfig aliases, path resolution) are the rest of
//! the reference module. They are not here: a helper declared in the same file is the
//! hop the pinned corpus actually takes.

use crate::lang_spec::LangSpec;
use crate::nodes::{children, descendants, field, same, text};
use crate::state::partition::Reach;
use std::cell::{Cell, RefCell};
use std::collections::BTreeMap;
use tree_sitter::Node;

/// What a helper does with one parameter: the reach of its references, and whether the
/// value comes back out of the helper so the caller should follow the call's own value on.
#[derive(Clone)]
pub struct Followed {
    pub reach: Reach,
    pub comes_back: bool,
}

/// One file's top-level functions, and the cache of parameter reaches already read.
///
/// `follow` is false inside a helper already being read, which is what keeps the reading
/// one level deep. Carried as a cell so entering a helper can switch it off for the nested
/// walk and restore it, rather than cloning the whole context.
pub struct CallContext<'t> {
    pub functions: BTreeMap<String, Option<Node<'t>>>,
    pub follow: Cell<bool>,
    pub reaches: RefCell<BTreeMap<(usize, usize, Option<i64>), Followed>>,
}

/// One file's calls, readable: the functions it declares at its top level.
pub fn context<'t>(root: Node<'t>, sp: &LangSpec, src: &[u8]) -> CallContext<'t> {
    CallContext {
        functions: functions_in(root, sp, src),
        follow: Cell::new(true),
        reaches: RefCell::new(BTreeMap::new()),
    }
}

/// The functions a module declares at its top level, by name, as `function f` or
/// `const f = (...) => ...`. A name with two bodies is None: which one runs is a question
/// this reader does not answer.
fn functions_in<'t>(root: Node<'t>, sp: &LangSpec, src: &[u8]) -> BTreeMap<String, Option<Node<'t>>> {
    let mut found: BTreeMap<String, Option<Node<'t>>> = BTreeMap::new();
    for statement in children(root) {
        let declaration = if statement.kind() == "export_statement" {
            field(Some(statement), "declaration").unwrap_or(statement)
        } else {
            statement
        };
        for (name, fn_node) in declared_functions(declaration, sp, src) {
            found.insert(name.clone(), if found.contains_key(&name) { None } else { Some(fn_node) });
        }
    }
    found
}

/// The (name, function) pairs one top-level declaration binds, each with a body.
fn declared_functions<'t>(declaration: Node<'t>, sp: &LangSpec, src: &[u8]) -> Vec<(String, Node<'t>)> {
    if sp.func_types.contains(&declaration.kind()) && field(Some(declaration), "body").is_some() {
        return match field(Some(declaration), "name") {
            Some(name) => vec![(text(Some(name), src), declaration)],
            None => Vec::new(),
        };
    }
    let mut pairs = Vec::new();
    let named: Vec<Node> = children(declaration).into_iter().filter(|c| c.is_named()).collect();
    for declarator in named {
        let Some((_, name_field, value_field)) = sp.local_binding.iter()
            .find(|(kind, _, _)| *kind == declarator.kind()) else { continue };
        let name = field(Some(declarator), name_field);
        let value = value_field.and_then(|vf| field(Some(declarator), vf));
        if let (Some(name), Some(value)) = (name, value) {
            if name.kind() == "identifier" && sp.func_types.contains(&value.kind())
                && field(Some(value), "body").is_some() {
                pairs.push((text(Some(name), src), value));
            }
        }
    }
    pairs
}

/// The NAME a function binds its `index`th argument to, or None when that parameter is
/// not one plain name: destructured, gathered by a rest, or not there at all. A typed or a
/// defaulted parameter is still one plain name.
pub fn parameter<'t>(fn_node: Node<'t>, index: usize, sp: &LangSpec) -> Option<Node<'t>> {
    let single = field(Some(fn_node), "parameter");
    let listed = field(Some(fn_node), "parameters");
    let params: Vec<Node> = if let Some(one) = single {
        vec![one]
    } else if let Some(list) = listed {
        children(list).into_iter().filter(|c| c.is_named() && c.kind() != "comment").collect()
    } else {
        Vec::new()
    };
    if index >= params.len() {
        return None;
    }
    let mut node = Some(params[index]);
    for _ in 0..3 {
        let Some(n) = node else { return None };
        if n.kind() == "identifier" {
            return Some(n);
        }
        if sp.destructuring_types.contains(&n.kind()) || n.kind().contains("rest") {
            return None;
        }
        node = field(Some(n), "pattern").or_else(|| field(Some(n), "left"));
    }
    None
}

/// Whether a function takes a parameter of this name, so a reference to the name inside
/// it means its own parameter and not one from further out.
pub fn binds(fn_node: Node, name: &str, sp: &LangSpec, src: &[u8]) -> bool {
    let listed = field(Some(fn_node), "parameters");
    let count = listed.map(|l| children(l).into_iter().filter(|c| c.is_named()).count())
        .unwrap_or(1);
    (0..count).any(|i| parameter(fn_node, i, sp).map(|p| text(Some(p), src) == name).unwrap_or(false))
}

/// The callee's name when it is a plain identifier, and nothing otherwise.
fn plain_callee(call: Option<Node>, sp: &LangSpec, src: &[u8]) -> String {
    let Some(call) = call else { return String::new() };
    let fn_node = if sp.flat_call { None } else { field(Some(call), sp.call_fn) };
    if fn_node.map(|n| n.kind() == "identifier").unwrap_or(false) {
        text(fn_node, src)
    } else {
        String::new()
    }
}

/// The function in this file a call's plain-name callee is. None when the callee is not a
/// plain name, or resolves to no single function with a body.
pub fn callee_function<'t>(call: Option<Node<'t>>, calls: &CallContext<'t>, sp: &LangSpec,
                           src: &[u8]) -> Option<Node<'t>> {
    let name = plain_callee(call, sp, src);
    if name.is_empty() {
        return None;
    }
    calls.functions.get(&name).copied().flatten()
}

/// The helper a value is passed to as itself, and that parameter's references inside it.
pub fn helper_parameter<'t>(value: Node<'t>, call: Option<Node<'t>>, sp: &LangSpec, src: &[u8],
                            calls: Option<&CallContext<'t>>) -> Option<(Node<'t>, Vec<Node<'t>>, usize)> {
    let calls = calls?;
    if !calls.follow.get() {
        return None;
    }
    if sp.holding_types.contains(&value.kind()) || sp.passthrough_types.contains(&value.kind()) {
        return None;
    }
    let fn_node = callee_function(call, calls, sp, src)?;
    let args = field(call, sp.call_args)?;
    let arg_nodes: Vec<Node> = children(args).into_iter()
        .filter(|c| c.is_named() && c.kind() != "comment")
        .collect();
    let index = arg_nodes.iter().position(|a| same(Some(*a), Some(value)))?;
    let param = parameter(fn_node, index, sp)?;
    let body = field(Some(fn_node), "body")?;
    let name = text(Some(param), src);
    let uses: Vec<Node> = descendants(body).into_iter()
        .filter(|n| sp.name_reference_types.contains(&n.kind()) && text(Some(*n), src) == name)
        .filter(|n| same(binding_function(*n, &name, sp, src), Some(fn_node)))
        .collect();
    Some((fn_node, uses, index))
}

/// Whether a reference hands the state to one of this file's helpers that puts it in a
/// test expression. The state's own references never show that test, so the carried-value
/// rule, which clears a state none of whose references sits in a test, would clear a
/// state the helper branches on.
pub fn tested_in_a_helper(refs: &[Node], sp: &LangSpec, src: &[u8],
                          calls: Option<&CallContext>) -> bool {
    for &reference in refs {
        let Some(parent) = reference.parent() else { continue };
        if !sp.arglist_types.contains(&parent.kind()) {
            continue;
        }
        let Some((_, uses, _)) = helper_parameter(reference, parent.parent(), sp, src, calls) else {
            continue;
        };
        if uses.iter().any(|u| crate::state::ref_reads::in_test(*u, sp)) {
            return true;
        }
    }
    false
}

/// The nearest enclosing function that takes a parameter of this name: the one a
/// reference to the name means. A nested function with a parameter of its own name
/// shadows the helper's, and its references are not the state's.
fn binding_function<'t>(reference: Node<'t>, name: &str, sp: &LangSpec, src: &[u8]) -> Option<Node<'t>> {
    let mut scope = reference.parent();
    while let Some(node) = scope {
        if sp.func_types.contains(&node.kind()) && binds(node, name, sp, src) {
            return Some(node);
        }
        scope = node.parent();
    }
    None
}

