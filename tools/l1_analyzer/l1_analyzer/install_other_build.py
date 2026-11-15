"""Install one repository whose build system is neither Maven nor Gradle, and print the row.

WHO CALLS THIS AND WHY IT IS A PROGRAM. The panel driver's `install_java` tries seven
commands, four of them Gradle's and three Maven's, and three repositories in the Paper A
panel are built by none of them: projectlombok/lombok by Apache Ant, openjdk/jdk by make and
jtreg, and JetBrains/intellij-community by Bazel. `build_systems.driver_for` says which, and
each driver's `install` does the work. This is the program that joins the two, so that the
driver can call it the way it already calls the analyzer.

A PROGRAM AND NOT AN IMPORT, which is the whole reason this file exists rather than two lines
in the driver. The driver's own project declares four tree-sitter grammars; the analyzer's
declares eleven packages. An import of the analyzer from inside the driver fails on whichever
one the driver's environment lacks, and it would fail at the top of the run rather than at
the repository that needed it. The driver already runs the analyzer through `uv run
--project`, and this is that same call with a different module name.

WHAT IT PRINTS. One JSON object on stdout and nothing else, so the caller parses rather than
reads. `recognised` is false, with no other key, for every repository no driver claims, which
is every Maven and Gradle repository in the panel; the caller then does what it did before.

Run it as:

    uv run --project tools/l1_analyzer python -m l1_analyzer.install_other_build \\
        <repository> <scratch directory> <seconds>
"""

from __future__ import annotations

import json
import pathlib
import sys

from l1_analyzer import build_systems


def row(repo: pathlib.Path, scratch: pathlib.Path, timeout_seconds: float) -> dict[str, object]:
    """What the install of this repository produced, or that nothing here recognised it.

    The driver's row is built by the driver, out of the four keys this returns, because the
    shape of a row in the panel's log belongs to the program that writes that log. What this
    promises is `installed`, `verified`, `by` and `jdk`, and `attempts` beside them."""
    driver = build_systems.driver_for(repo)
    if driver is None:
        return {"recognised": False}
    return {"recognised": True, "build_system": driver["name"],
            **driver["install"](repo, scratch, timeout_seconds)}


def main(argv: list[str]) -> int:
    """Print the row for the repository named on the command line.

    Three arguments and no defaults. A default timeout would absorb a caller that forgot to
    say how long its install may take, and the one number this program must not invent is the
    caller's own bound."""
    if len(argv) != 3:
        print(json.dumps({"recognised": False,
                          "verified": f"install_other_build takes a repository, a scratch "
                                      f"directory and a timeout in seconds; it was given "
                                      f"{len(argv)} argument(s)"}))
        return 2
    repo, scratch, seconds = argv
    print(json.dumps(row(pathlib.Path(repo), pathlib.Path(scratch), float(seconds)),
                     default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
