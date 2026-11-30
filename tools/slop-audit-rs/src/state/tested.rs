//! Where a value taken from the state reaches a test that the state's own references do
//! not show. Ported from l1_analyzer.state_tested.
//!
//! The carried-value rule clears a state none of whose references sits in a test
//! expression. A reference can hand its value on and have the test happen one step away.
//! Two such steps are read here:
//!
//!   element   a loop walks the state and its body tests the element it binds
//!   local     a read of the state is bound to a local, and the local is tested
//!
//! Either way which branch runs depends on what the state holds, so the state drives a
//! decision. A third step, the state handed to a helper which tests it there, is
//! `tested_in_a_helper` in the callee walk.

use crate::lang_spec::{lookup, LangSpec};
use crate::nodes::{
    children, field, named_descendants, same, sub_collection, text, unwrap_unary,
};
use crate::state::ref_reads;
use tree_sitter::Node;

/// Whether a loop walks this reference and its body puts the element it binds in a test.
pub fn element_tested(reference: Node, sp: &LangSpec, src: &[u8]) -> bool {
    let Some((node, binding_field)) = walking_loop(reference, sp) else { return false };
    let binding = field(Some(node), binding_field);
    let names = names_in_loop_binding(binding, src);
    let scope = if field(Some(node), "body").is_some() { Some(node) } else { node.parent() };
    let body = field(scope, "body");
    let Some(body) = body else { return false };
    !names.is_empty() && named_descendants(body).into_iter().any(|n| {
        sp.name_reference_types.contains(&n.kind())
            && names.contains(&text(Some(n), src))
            && ref_reads::in_test(n, sp)
    })
}

/// The loop that walks this reference, with the field that binds its element.
fn walking_loop<'t>(reference: Node<'t>, sp: &LangSpec) -> Option<(Node<'t>, &'static str)> {
    let mut cur = reference;
    while let Some(parent) = cur.parent() {
        if let Some(walked) = lookup(sp.iterate_types, parent.kind()) {
            let holder = field(Some(parent), walked);
            if holder.is_none()
                || !(same(holder, Some(cur)) || same(unwrap_unary(holder, sp), Some(cur))) {
                return None;
            }
            return lookup(sp.iterate_binding, parent.kind()).map(|binding| (parent, binding));
        }
        let chained = (sp.member_types.contains(&parent.kind())
                       && same(field(Some(parent), sp.mem_object), Some(cur)))
            || (!sp.flat_call && sp.call_types.contains(&parent.kind())
                && same(field(Some(parent), sp.call_fn), Some(cur)))
            || sp.value_wrapper_types.contains(&parent.kind());
        if !chained {
            return None;
        }
        cur = parent;
    }
    None
}

fn names_in_loop_binding(binding: Option<Node>, src: &[u8]) -> std::collections::BTreeSet<String> {
    let Some(binding) = binding else { return std::collections::BTreeSet::new() };
    named_descendants(binding).into_iter()
        .filter(|n| n.kind().contains("identifier") && !n.kind().starts_with("property"))
        .map(|n| text(Some(n), src))
        .collect()
}

/// Whether a read of this reference is bound to a local that a test expression in the
/// same function names. `let v = db.pets[k]; if (!v)` tests `v`, and `v` holds what the
/// state holds at `k`.
pub fn derived_local_tested(reference: Node, sp: &LangSpec, src: &[u8]) -> bool {
    let read = read_of(reference, sp);
    let Some(binding) = bound_by(read, sp) else { return false };
    let names = names_in(binding, src);
    let scope = enclosing_function(read, sp).unwrap_or_else(|| outermost(read));
    !names.is_empty() && named_descendants(scope).into_iter().any(|n| {
        sp.name_reference_types.contains(&n.kind())
            && names.contains(&text(Some(n), src))
            && ref_reads::in_test(n, sp)
            && !within(n, binding)
    })
}

/// The outermost node of the read taken off this reference: `S.pets[k]` for `S`.
fn read_of<'t>(reference: Node<'t>, sp: &LangSpec) -> Node<'t> {
    let mut cur = reference;
    while let Some(parent) = cur.parent() {
        let recv = if sp.flat_call { sp.call_recv } else { sp.call_fn };
        let on_it = (sp.member_types.contains(&parent.kind())
                     && same(field(Some(parent), sp.mem_object), Some(cur)))
            || (sp.call_types.contains(&parent.kind())
                && same(field(Some(parent), recv), Some(cur)))
            || (sp.subscript_types.contains(&parent.kind())
                && same(sub_collection(parent, sp), Some(cur)))
            || sp.passthrough_types.contains(&parent.kind())
            || sp.value_wrapper_types.contains(&parent.kind())
            || sp.suspension_types.contains(&parent.kind());
        if !on_it {
            return cur;
        }
        cur = parent;
    }
    cur
}

/// What binds this value, if it is bound whole to a local.
fn bound_by<'t>(value: Node<'t>, sp: &LangSpec) -> Option<Node<'t>> {
    let mut value = value;
    let mut parent = value.parent();
    if let Some(p) = parent {
        if !sp.lvalue_wrapper.is_empty() && p.kind() == sp.lvalue_wrapper
            && children(p).into_iter().filter(|c| c.is_named()).count() == 1 {
            value = p;
            parent = p.parent();
        }
    }
    let parent = parent?;
    if let Some((_, name_field, value_field)) = sp.local_binding.iter()
        .find(|(kind, _, _)| *kind == parent.kind()) {
        let bound = if let Some(vf) = value_field {
            field(Some(parent), vf)
        } else {
            children(parent).into_iter().filter(|c| c.is_named()).last()
        };
        return if same(bound, Some(value)) { field(Some(parent), name_field) } else { None };
    }
    if sp.assign_types.contains(&parent.kind())
        && same(field(Some(parent), sp.assign_right), Some(value)) {
        return field(Some(parent), sp.assign_left);
    }
    None
}

fn names_in(binding: Node, src: &[u8]) -> std::collections::BTreeSet<String> {
    if binding.kind() == "identifier" {
        return [text(Some(binding), src)].into_iter().collect();
    }
    if !binding.kind().contains("pattern")
        && binding.kind() != "expression_list"
        && binding.kind() != "pointer_declarator" {
        return std::collections::BTreeSet::new();
    }
    named_descendants(binding).into_iter()
        .filter(|n| n.kind() == "identifier" || n.kind() == "shorthand_property_identifier_pattern")
        .map(|n| text(Some(n), src))
        .collect()
}

fn enclosing_function<'t>(node: Node<'t>, sp: &LangSpec) -> Option<Node<'t>> {
    let mut cur = node.parent();
    while let Some(n) = cur {
        if sp.func_types.contains(&n.kind()) {
            return Some(n);
        }
        cur = n.parent();
    }
    None
}

fn outermost<'t>(mut node: Node<'t>) -> Node<'t> {
    while let Some(parent) = node.parent() {
        node = parent;
    }
    node
}

fn within(node: Node, ancestor: Node) -> bool {
    let mut cur = Some(node);
    while let Some(n) = cur {
        if same(Some(n), Some(ancestor)) {
            return true;
        }
        cur = n.parent();
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lang_spec::spec_for;
    use crate::nodes::descendants;
    use crate::parser_for;

    fn parse(source: &str, lang: &str) -> (tree_sitter::Tree, Vec<u8>) {
        let mut parser = parser_for(lang);
        let bytes = source.as_bytes().to_vec();
        (parser.parse(&bytes, None).expect("a parse"), bytes)
    }

    #[test]
    fn a_local_bound_from_a_keyed_read_and_tested_is_a_test_of_the_state() {
        let source = "var db = require('../../db');\n\
                      exports.before = function(req, res, next){\n\
                        var pet = db.pets[req.params.pet_id];\n\
                        if (!pet) return next('route');\n\
                      };\n";
        let (tree, src) = parse(source, "javascript");
        let sp = spec_for("javascript").expect("javascript");
        let refs: Vec<Node> = descendants(tree.root_node()).into_iter()
            .filter(|n| n.kind() == "identifier" && text(Some(*n), &src) == "db")
            .collect();
        let last = *refs.last().expect("db.pets");
        assert!(derived_local_tested(last, sp, &src),
                "if (!pet) tests what db holds at that key");
    }
}
