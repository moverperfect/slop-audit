"""Every test this repository has, recorded by name, so a deletion cannot pass unnoticed.

WHY A DELETION NEEDS ITS OWN GUARD. Every other kind of damage to a test suite announces
itself: a broken test fails, a renamed import raises, a changed signature errors. A deleted
test does nothing at all, and a suite that ends with "163 passed" says nothing about the two
tests that were there yesterday. On 2026-11-12 an edit in the C# lane replaced everything from
one function to the end of a file and took two tests for the coverage-report guard with it.
Nobody noticed, because nothing failed, and the guard they covered then had a defect in it
that reached a published number.

HOW IT DECIDES. The inventory is the test functions this repository defines, read from the
source rather than from a run, so it needs no toolchain and no collection. `--check` fails
when a name in the inventory is gone, and says which. Added names are reported and never
refused, since adding tests is the point. A deliberate deletion is recorded by regenerating
the file, which puts the removal in the diff where a reader meets it.

NAMES AND NOT PARAMETRIZED IDS. One parametrized test can carry hundreds of ids that move
whenever a case list is edited, and an inventory that churned on every case would be
regenerated without being read, which is the same as having none.
"""
from __future__ import annotations

import ast
import pathlib
import sys

from l1_analyzer.boundary import boundary

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
INVENTORY = REPO / "tests-inventory.txt"
TEST_DIRECTORIES = ("tools/l1_analyzer/tests", "validation/tests")


@boundary
def test_sources() -> list[tuple[str, str]]:
    """Every test file this repository holds, as its repository-relative path and its text.

    It obtains data and decides nothing: which of those names is a test is decided below,
    with no filesystem under it."""
    out: list[tuple[str, str]] = []
    for directory in TEST_DIRECTORIES:
        root = REPO / directory
        if not root.is_dir():
            continue
        for source in sorted(root.rglob("test_*.py")):
            out.append((source.relative_to(REPO).as_posix(), source.read_text(errors="replace")))
    return out


def test_names(sources: list[tuple[str, str]]) -> tuple[list[str], list[str]]:
    """`path::function` for every test defined in `sources`, sorted, and the files that did
    not parse.

    Pure. The unparsed files are returned rather than printed, because a reader of this
    function's answer cannot see a message the function sent somewhere else."""
    found: list[str] = []
    unparsed: list[str] = []
    for where, text in sources:
        try:
            tree = ast.parse(text)
        except SyntaxError:
            unparsed.append(where)
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.startswith("test_"):
                    found.append(f"{where}::{node.name}")
    return sorted(set(found)), unparsed


def main(argv: list[str]) -> int:
    now, unparsed = test_names(test_sources())
    for where in unparsed:
        print(f"{where} does not parse; nothing counted from it", file=sys.stderr)
    if "--check" not in argv:
        INVENTORY.write_text("\n".join(now) + "\n")
        print(f"wrote {INVENTORY}: {len(now)} tests")
        return 0
    if not INVENTORY.is_file():
        print(f"{INVENTORY} does not exist; write it with "
              "`uv run python scripts/test_inventory.py`", file=sys.stderr)
        return 2
    was = [line for line in INVENTORY.read_text().splitlines() if line.strip()]
    gone = [name for name in was if name not in set(now)]
    added = [name for name in now if name not in set(was)]
    if added:
        print(f"{len(added)} test(s) added since the inventory was written")
    if gone:
        print(f"{len(gone)} test(s) in the inventory are gone:", file=sys.stderr)
        for name in gone:
            print(f"  {name}", file=sys.stderr)
        print("A deleted test fails nothing, so this is the only thing that will tell you. "
              "If the removal is deliberate, regenerate the inventory with "
              "`uv run python scripts/test_inventory.py` so the deletion is in the diff.",
              file=sys.stderr)
        return 1
    print(f"all {len(was)} recorded tests are still here")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
