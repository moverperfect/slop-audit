"""What every parity script here needs, in one place.

Five scripts diff the Rust port against the Python reference: the whole panel, the state
census, the classifier's enumerator, the position predicates and the false-positive filters.
Each carried its own copy of the staleness refusal and its own copy of the boundary marker,
which is four copies of one rule, and the fifth never had it at all.

That cost a real measurement. `validate.py` reads the RELEASE binary while the other four
read the debug one, and nothing checked its age, so on 2026-09-21 it reported three
indicators as needing tools the binary stopped needing weeks earlier, and reported a newly
ported indicator as not ported. Every line of it was about a build from another day, and the
run said EQUAL.

The three table generators sit here too, for the same reason and at a higher price:
`subscribed_keys` is the rule that a reference key the port does not render has to be a
decision somebody wrote down. Two generators had written that rule as a hand-kept list with
no check against the reference, and the second one published a wrong ratio for a day.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path


def boundary(fn):
    """Mark a function as one of these scripts' edges, and change nothing about it.

    The analyzer package declares its edges with a decorator of this name. These scripts sit
    beside that package rather than inside it, so they say the same thing in their own words
    rather than importing across the boundary between a Rust crate's helper and the Python
    tool it validates."""
    return fn


def subscribed_keys(table: str, rows: Mapping[str, Mapping[str, object]],
                    read: Sequence[str], unread: Sequence[str]) -> list[str]:
    """The keys of `table` this port renders, refusing a key nobody has decided about.

    Each generator subscribes to a hand-written list of the reference keys it renders, which
    is right: a field no Rust code reads is a field no Rust test can check, so an unported
    indicator's keys stay out of the struct. What was missing is a decision. A key the
    reference grew sat in neither list and the generator dropped it without a word, so
    `--check` compared the generated file against what the generator would produce and said
    the port matched the reference while a key was missing from both.

    It cost a wrong published number. Commit 1ee2063 on 2026-11-08 added `immutable_types`
    and `class_decl_types` to LANG_CFG, so the Python reader followed a `final` field to its
    declared type and stopped clearing the field on the keyword alone. The hook named "rust
    port's language config matches the reference" passed on that commit with neither key in
    the port, and the Rust reader went on publishing a median of 28.6 per cent against the
    corrected 43.8, twenty median points low on Java.

    So every reference key must be in one list or the other, and a key in neither stops the
    generator by name. Both lists are checked against the reference in both directions,
    because a name that outlives the key it described is the same silence facing backwards.
    """
    present = {key for row in rows.values() for key in row}
    decided = set(read) | set(unread)
    undecided = sorted(present - decided)
    if undecided:
        raise SystemExit(
            f"{table} declares {', '.join(undecided)}, which this generator neither renders "
            f"nor records as unread. Add each to the rendered keys to port it, or to UNREAD "
            f"with the reason the port does not read it.")
    stale = sorted(decided - present)
    if stale:
        raise SystemExit(
            f"{table} no longer declares {', '.join(stale)}, which this generator still "
            f"names. Delete each from the rendered keys or from UNREAD.")
    return list(read)


@boundary
def binary_is_stale(binary: Path, src: Path) -> str:
    """Why a run of `binary` would report on code nobody is looking at, or the empty string.

    Refused rather than rebuilt. A harness that quietly rebuilds hides which build produced
    a number, and the answer a reader wants is the build command, not a number from a binary
    they did not ask for. The message names the command for the binary in front of it, so a
    reader of the release harness is not sent to rebuild the debug one.
    """
    build = "cargo build --release" if binary.parent.name == "release" else "cargo build"
    if not binary.exists():
        return f"no binary at {binary}; run `{build}` first"
    built = binary.stat().st_mtime
    newer = [path for path in src.rglob("*.rs") if path.stat().st_mtime > built]
    if newer:
        names = ", ".join(sorted(p.name for p in newer)[:3])
        return (f"{binary.name} in {binary.parent.name}/ is older than {len(newer)} source "
                f"file(s) ({names}); run `{build}` first, or this run reports on the "
                "previous build")
    return ""
