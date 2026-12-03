"""The register of failure modes has to match the code it was read out of.

Every rule in this package that a real repository forced carries a comment naming that
repository and the date, and `tools/failure-modes/harvest.py` reads those out of the source
into `tools/failure-modes/FAILURE-MODES.md`. This test is the only thing that keeps the two
together: without it the register is a copy, and the first fix that lands without
regenerating it makes the register wrong with nothing to say which half to trust.

The same contract `generate_env.py --check` holds for the environment allowlist, and for the
same reason.
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

HARVEST = (pathlib.Path(__file__).resolve().parents[3]
           / "tools" / "failure-modes" / "harvest.py")


def test_the_register_matches_the_code_it_was_read_from():
    ran = subprocess.run([sys.executable, str(HARVEST), "--check"],
                         capture_output=True, text=True, check=False)
    assert ran.returncode == 0, (
        "the failure-mode register no longer matches this package. Regenerate it with "
        "`uv run python tools/failure-modes/harvest.py`.\n" + ran.stdout + ran.stderr)


def test_a_mode_without_the_repository_that_forced_it_is_still_recorded():
    """Half of these comments name no repository, and that is allowed.

    A rule can be forced by a language's own documentation rather than by a project, and
    demanding a repository for every one would push the next person to invent one. What is
    not allowed is a register that quietly covers fewer files than it claims, which is why
    `modes` refuses a named file it cannot read instead of harvesting nothing from it."""
    ran = subprocess.run([sys.executable, str(HARVEST), "--also", "/nonexistent/driver.py"],
                         capture_output=True, text=True, check=False)
    assert ran.returncode != 0
    assert "nothing to harvest" in (ran.stdout + ran.stderr)
