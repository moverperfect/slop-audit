"""The type-escape walk L1.15 and the gate's ratchet share.

Split out of `indicators` when that module crossed the god-file line this package gates on
itself: upstream's L1.15 walk plus this fork's declaration-file filter and indicator
selection no longer fit in one file. Nothing here reads a repository. The indicator that
does is still `_compute_type_escapes` in `indicators`, so a caller that asked for a density
keeps asking there.
"""

from __future__ import annotations

import re
from pathlib import Path

from tree_sitter import Node

from l1_analyzer.lang_cfg import LangCfg
from l1_analyzer.ts_nodes import descendants

_COMMENT_TYPE_ESCAPES = ("# type: ignore", "// @ts-ignore", "/* @ts-ignore")


def _annotation_name(node: Node) -> str:
    """The name an annotation declares, read from the grammar's `name` field.

    The field is followed down as far as it goes, so a scoped annotation
    (`@java.lang.SuppressWarnings`) reads as `SuppressWarnings`: a scoped_identifier
    carries its own `name` field holding the final segment. Reading the field beats
    splitting the node's text, which is the mistake ../../../research/amendments/amendment-2026-08-02-rust-
    receiver-and-static.md records.
    """
    name = node.child_by_field_name("name")
    while name is not None:
        node = name
        name = node.child_by_field_name("name")
    return node.text.decode("utf8", errors="ignore") if node.text else ""


def _is_a_bare_generic(node: Node, cfg: LangCfg, text: str) -> bool:
    """Whether this node names a container without saying what it holds.

    `dict` means dict[Any, Any], the least precise mapping Python has. It carries no escape
    token, so a counter reading tokens scored it clean, while scoring the better
    `dict[str, Any]` as an escape. An adopter found that by writing out six annotations they
    already meant and watching our number get worse. An author who watches the number learns
    to write `dict`, which is worse and which we could not see at all.

    Told apart from `dict[str, str]` by where it sits rather than by reading its text: a
    parameterised generic hangs under a generic type node and a bare one hangs directly in
    the type. A `dict()` call and an `isinstance(x, dict)` sit somewhere else again and are
    not annotations at all."""
    if text not in cfg["bare_generics"] or node.named_children:
        return False
    parent = node.parent
    return parent is not None and parent.type in cfg["type_position_types"]


def _count_type_escapes_in_tree(root: Node, cfg: LangCfg) -> int:
    """Count type-escape hatches in one parsed tree.

    The whole vocabulary is read from `cfg` here rather than unpacked by each caller.
    Two callers unpacked it (L1.15 and the pre-commit ratchet in cli.py), so adding a
    vocabulary was a silent measurement split waiting to happen: the gate would keep
    counting the old way while the indicator counted the new way.

    A type token (Any, object, dynamic, ...) is matched only on a leaf node whose
    exact text is one of `escape_tokens`, so it catches real annotations without
    matching parent nodes (which would double count) or the builtin `any()` call.

    Two refinements keep the count on annotations and suppressions rather than on
    prose and data, both of which the meter must not charge against itself:

    A leaf inside a string is data, not an annotation. `("Any",)` in a pattern table,
    an "object" key in a C# message, a "dynamic" label: none of them opt out of a type
    checker. In a language whose escape token is `object` or `Object`, charging every
    string that says "object" would swamp the measure.

    That exclusion is not the whole string rule, because the cost it would carry, a
    stringified forward reference, is not rare. `cast("dict[str, Any]", ctx)`
    is the ordinary way to write the one acknowledged escape at a framework seam whose
    signature forces `dict[str, Any]`, and the exclusion dropped it. So the same code
    scored 2 unquoted and 1 quoted, and a reader could move the number by adding
    quotation marks. `type_cast_calls` names, per language, the calls whose first
    argument IS a type, and a string there is counted like the annotation it is.

    A token in a NON-type position is not an escape however exactly it matches.
    `from typing import Any` makes a symbol available and types nothing; it was charged
    one escape, so every statically-typed Python file carried a floor of one and a file
    that imported the name without using it was charged for the import alone. The same
    held for `import java.lang.Object`, `import {any}`, and TypeScript's `{any: 1}`,
    where the token is a field name. `type_escape_nonpositions` names those positions
    per language.

    The rule is stated as a refusal rather than an allow-list on purpose. Go and C#
    leave a bare type sitting directly in a declaration with no node to key on, so an
    allow-list of type positions would silently stop counting them. Naming the places a
    match is NOT a type keeps the default counted, which is the direction that fails
    toward reporting an escape rather than hiding one.

    A comment counts only when it BEGINS with a marker, which is what a real suppression
    looks like. A comment that mentions `# type: ignore` while explaining the rule is
    documentation. This module's own pattern list is the proof: it described the marker
    three times and was charged three escapes for saying so.

    A suppression written as an annotation is counted where the grammar puts it. Java's
    `@SuppressWarnings` is an `annotation` node, so the comment path never saw it and
    Java's real suppression marker went uncounted. One annotation is one escape however
    many warnings it names, the same rule `# type: ignore[a, b]` already gets.
    """
    escape_tokens = frozenset(cfg["type_escape_patterns"])
    nonpositions = frozenset(cfg["type_escape_nonpositions"])
    cast_calls = frozenset(cfg["type_cast_calls"])
    annotation_nodes = frozenset(cfg["annotation_escape_nodes"])
    annotation_names = frozenset(cfg["annotation_escape_names"])
    count = 0

    def in_string(n: Node) -> bool:
        parent = n.parent
        while parent is not None:
            if "string" in parent.type:
                return True
            parent = parent.parent
        return False

    for n in descendants(root, "all"):
        if not n.children:  # leaf token
            text = n.text.decode("utf8", errors="ignore") if n.text else ""
            if text in escape_tokens and not in_string(n) and not _in_non_type_position(n, nonpositions) or _is_a_bare_generic(n, cfg, text) and not in_string(n):
                count += 1
        if "comment" in n.type:
            text = n.text.decode("utf8", errors="ignore") if n.text else ""
            if any(text.lstrip().startswith(pat) for pat in _COMMENT_TYPE_ESCAPES):
                count += 1
        if n.type in annotation_nodes and _annotation_name(n) in annotation_names:
            count += 1

    for named in _cast_type_strings(root, cast_calls):
        count += sum(1 for tok in escape_tokens if re.search(rf"\b{re.escape(tok)}\b", named))
    return count


def _in_non_type_position(leaf: Node, nonpositions: frozenset[str]) -> bool:
    """True when a matching token sits somewhere its language says is not a type: an
    import or using declaration that names the symbol, or an object key spelled like it.

    Stated as a refusal rather than an allow-list of type positions, because Go and C#
    put a bare type straight into a declaration with no node to key on. An empty
    vocabulary refuses nothing, which is the counted direction."""
    parent = leaf.parent
    while parent is not None:
        if parent.type in nonpositions:
            return True
        parent = parent.parent
    return False


def _cast_type_strings(root: Node, cast_calls: frozenset[str]) -> list[str]:
    """The type names written as strings in a cast, which the leaf walk cannot see
    because it drops everything inside a string.

    `cast("dict[str, Any]", ctx)` names a type. `("Any",)` in a pattern table does not.
    The call name is what separates them, and each language declares its own in
    `type_cast_calls`. A language declaring none gets no walk."""
    if not cast_calls:
        return []
    out: list[str] = []
    for call in _refs_of_type(root, "call"):
        fn = call.child_by_field_name("function")
        if fn is None or _node_text(fn) not in cast_calls:
            continue
        args = call.child_by_field_name("arguments")
        first = next((c for c in args.named_children), None) if args is not None else None
        if first is not None and "string" in first.type:
            out.append(_node_text(first))
    return out


def _refs_of_type(root: Node, node_type: str) -> list[Node]:
    """Every node of one type in a tree, in document order."""
    return [n for n in descendants(root, "all") if n.type == node_type]


def _node_text(n: Node) -> str:
    return n.text.decode("utf8", errors="ignore") if n.text else ""


# TypeScript's declaration files, in each module flavour. They describe code that lives
# somewhere else, often JavaScript with no types at all.
_DECLARATION_SUFFIXES = (".d.ts", ".d.mts", ".d.cts")


def type_checked_files(files: list[tuple[Path, bytes]]) -> list[tuple[Path, bytes]]:
    """The files L1.15 measures: every production file but a TypeScript declaration file.

    The canon's TypeScript escape is "`any` in TypeScript (excluding declaration files)". A
    declaration's `any` says what somebody else's code accepts, not where this codebase stopped
    checking, and `wrangler types` alone writes a sixteen-thousand-line one into every
    Cloudflare Workers project. Out of both halves of the density: counting its lines while
    ignoring its escapes would dilute the figure with code the definition does not measure.

    One function, read by the indicator and by the gate's ratchet, so the two cannot count by
    different rules; that is the drift `_count_type_escapes_in_tree` was centralised to stop."""
    return [(path, src) for path, src in files if not path.name.lower().endswith(_DECLARATION_SUFFIXES)]
