"""The Rust port's generators must decide about every key the reference declares.

Two tables cross the line between the Python reference and the Rust port, and each
generator renders a hand-written subset of the reference's keys. That subset is right: a
field no Rust code reads is a field no Rust test can check, so the keys of an unported
indicator stay out of the generated struct. What was missing until 2026-11-08 was any
record of the keys left out, and the consequence was not theoretical.

Commit 1ee2063 added `immutable_types` and `class_decl_types` to LANG_CFG, which is how the
Python reader learned to follow a field marked `final` to its declared type instead of
clearing the field on the keyword. The pre-commit hook named "rust port's language config
matches the reference" passed on that commit with neither key in the port, because the
check asked whether the generated file matched what the generator would produce rather than
whether the generator covered the reference. The Rust reader went on reading redis/jedis at
12.0 per cent against the corrected 48.7.

These tests live in the analyzer's suite because the crate has no Python test runner of its
own, and the sibling tests here already reach across to it. The first four need no reference
and no parser: `subscribed_keys` is a pure function over plain names, so the rule can be
checked without either table. The last three read the real tables.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

CRATE = Path(__file__).resolve().parents[2] / "slop-audit-rs"
if str(CRATE) not in sys.path:
    sys.path.insert(0, str(CRATE))

from parity_harness import subscribed_keys

_ROWS = {"java": {"read_me": ["x"], "skip_me": ["y"]},
         "csharp": {"read_me": ["z"], "skip_me": []}}


def test_a_key_in_neither_list_refuses_and_names_itself():
    with pytest.raises(SystemExit) as refusal:
        subscribed_keys("TABLE", _ROWS, ("read_me",), ())
    assert "skip_me" in str(refusal.value)


def test_the_refusal_says_which_two_lists_can_take_the_key():
    with pytest.raises(SystemExit) as refusal:
        subscribed_keys("TABLE", _ROWS, ("read_me",), ())
    said = str(refusal.value)
    assert "TABLE" in said and "UNREAD" in said


def test_a_name_the_table_no_longer_declares_refuses():
    with pytest.raises(SystemExit) as refusal:
        subscribed_keys("TABLE", _ROWS, ("read_me", "deleted_last_year"), ("skip_me",))
    assert "deleted_last_year" in str(refusal.value)
    assert "no longer declares" in str(refusal.value)


def test_a_decided_table_returns_the_rendered_keys_in_their_own_order():
    rows = {"java": {"a": [], "b": [], "c": []}}
    assert subscribed_keys("TABLE", rows, ("c", "a"), ("b",)) == ["c", "a"]


def test_every_lang_cfg_key_is_either_rendered_or_recorded_as_unread():
    from generate_lang_cfg import NOTES, UNREAD, reference_cfg

    rows = reference_cfg()
    assert subscribed_keys("LANG_CFG", rows, tuple(NOTES), tuple(UNREAD)) == list(NOTES)


def test_every_lang_spec_key_is_either_rendered_or_recorded_as_unread():
    from generate_lang_spec import NEEDED, UNREAD, reference_spec

    rows = reference_spec()
    assert subscribed_keys("LANG_SPEC", rows, tuple(NEEDED), tuple(UNREAD)) == list(NEEDED)


def test_the_two_keys_that_slipped_through_1ee2063_are_decided_now():
    """The regression this file exists for, stated as the commit left it.

    The keys are in UNREAD rather than NOTES while the Rust reader still clears a final
    field on the keyword; slop-audit-il9 moves them across when it ports the rule. Either
    list passes this test, because what failed before was neither.
    """
    from generate_lang_cfg import NOTES, UNREAD

    decided = set(NOTES) | set(UNREAD)
    assert {"immutable_types", "class_decl_types"} <= decided
