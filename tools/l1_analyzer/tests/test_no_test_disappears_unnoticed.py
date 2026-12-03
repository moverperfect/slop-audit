"""A test deleted from this repository must not pass unnoticed.

Every other kind of damage to a suite announces itself. A broken test fails, a renamed import
raises, a changed signature errors. A deletion does nothing: a run that ends "163 passed" says
nothing about the two tests that were there an hour earlier. On 2026-11-12 an edit replaced
everything from one function to the end of a file and took two tests with it, and the guard
those two covered then shipped a defect that reached a published number.

`scripts/test_inventory.py` records every test function by name, and this holds it to the
inventory. A deliberate deletion is recorded by regenerating that file, which puts the removal
in the diff where a reader meets it.
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

INVENTORY = (pathlib.Path(__file__).resolve().parents[3] / "scripts" / "test_inventory.py")


def test_every_recorded_test_is_still_here():
    ran = subprocess.run([sys.executable, str(INVENTORY), "--check"],
                         capture_output=True, text=True, check=False)
    assert ran.returncode == 0, ran.stdout + ran.stderr


def test_a_deletion_is_refused_and_named():
    """The guard must see a deletion, not only pass when there is none.

    Proved against a one-line inventory of its own rather than by editing the real one, so
    this test cannot damage the thing it is testing."""
    import tempfile
    with tempfile.TemporaryDirectory() as box:
        fake = pathlib.Path(box) / "tests-inventory.txt"
        fake.write_text("tools/l1_analyzer/tests/test_nothing.py::test_was_here_yesterday\n")
        script = INVENTORY.read_text().replace(
            'INVENTORY = REPO / "tests-inventory.txt"', f'INVENTORY = pathlib.Path({str(fake)!r})')
        copy = pathlib.Path(box) / "inventory_copy.py"
        copy.write_text(script)
        ran = subprocess.run([sys.executable, str(copy), "--check"],
                             capture_output=True, text=True, check=False)
    assert ran.returncode == 1, ran.stdout + ran.stderr
    assert "test_was_here_yesterday" in ran.stderr
    assert "A deleted test fails nothing" in ran.stderr
