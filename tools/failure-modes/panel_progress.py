"""How many of the panel's 300 repositories hold each reading, from the result files.

WHY THIS EXISTS. Four lanes each report their own progress from their own summary, and each
summary counts that lane's own working list. Three of those lists were short, so the four
figures could not be added: 23 repositories were in no list at all, and 39 measured rows
carry a figure the current instrument would not write. This reads every kept result file
instead and answers one question per repository.

WHAT A FINISHED ROW IS. Four readings, and the panel's own registration names them: the
install verified, the suite executed, L1.19 a number, L1.20 a count of clean runs.

WHAT EACH READING IS TAKEN FROM, and why not from somewhere easier:

`install.installed`, and not the top-level `installed` key, which does not exist. Reading it
there returns None for every row, which reads as "not installed" and would have reported the
whole panel uninstalled.

L1.19 is a number only when it is a share: 0 to 100. A larger number in that field is the
branch count the old fallback published there, which is a count and not a share. 33 rows
still hold one.

L1.20 is a count only when it reads digits-slash-digits. "n/a" carries a slash of its own, so
a reader testing for a slash takes the refusal for a reading; the driver's own `count()`
refuses that for the same reason and says so.

The suite executed when L1.20's denominator is at least one, because the denominator counts
the runs this harness made. It is not asked of the prose: a classification read out of a
reason string is a classification waiting to be wrong, which is a rule the register already
carries for this harness.
"""
from __future__ import annotations

import json
import pathlib
import sys

# THE DRIVER'S OWN RULE, IMPORTED RATHER THAN COPIED. This script spelled out its own
# reading of what a row holds, and the two drifted within a morning: `what_this_row_still_owes`
# learned that a coverage share above zero is evidence a suite executed, because seven C# rows
# held a share and denied their own suite, and this file did not. It then reported 11
# repositories as missing an executing suite while their rows carried a share. That is the
# "a rule with four owners has four behaviours" entry in the failure-mode register, written
# this morning, reproduced here by the person who wrote it.
#
# Imported from the driver that measures the panel, so there is one answer to what a row owes.
PAPER = pathlib.Path("/home/debian/dev/honest/adamzwasserman/slop-audit/"
                     "openhonest-paper-a-finite-testability")
if str(PAPER) not in sys.path:
    sys.path.insert(0, str(PAPER))
import run_panel  # noqa: E402

SHARE_CEILING = 100

WORK = pathlib.Path("/mnt/bigdisk/tmp")
STORES = ("runone", "csone", "installonly", "jvmlane", "verify", "jwork")
PANEL = pathlib.Path("/home/debian/panel")

# THE FOUR LISTS BY NAME, not every .txt in the directory. Globbing it read `Java-nine.txt`,
# a nine-name worklist a lane had put there, as a fifth language and added its four finished
# rows to the total; it also read `progress.txt`, this script's OWN OUTPUT, as a panel of 247
# repositories with no result files. The printed total came to 62 where the four language
# lines summed to 58, which is the only reason it was caught. A population assembled by a
# wildcard is a population nobody chose.
THE_FOUR_LISTS = {"Java": "Java.txt", "Python": "Python.txt",
                  "TypeScript": "TypeScript.txt", "C#": "Csharp.txt"}


def the_panel() -> dict[str, list[str]]:
    """The 75 repositories each language was drawn with, from the panel's own four lists."""
    out: dict[str, list[str]] = {}
    for language, filename in THE_FOUR_LISTS.items():
        listed = PANEL / filename
        names = [line.strip() for line in listed.read_text().splitlines() if "/" in line]
        if len(names) != 75:
            raise SystemExit(f"{listed} holds {len(names)} names and the panel draws 75 per "
                             f"language. Rebuild it from samples_v2.json before counting.")
        out[language] = names
    return out


def every_kept_result() -> dict[str, pathlib.Path]:
    """The newest result file for each repository, keyed by its file-name spelling."""
    newest: dict[str, pathlib.Path] = {}
    for store in STORES:
        here = WORK / store
        if not here.is_dir():
            continue
        for found in sorted(here.glob("*.json")) + sorted(here.glob("*/*.json")):
            key = found.stem.lower()
            if key not in newest or found.stat().st_mtime > newest[key].stat().st_mtime:
                newest[key] = found
    return newest


def how_a_result_file_might_be_named(full_name: str) -> tuple[str, ...]:
    owner, _, repo = full_name.partition("/")
    return (f"{owner}__{repo}".lower(), f"{owner}_{repo}".lower())


def what_this_row_holds(result: pathlib.Path) -> tuple[str, list[str]] | None:
    """(the verdict, what this row still owes), from the driver's own rule.

    `install.installed`, and not the top-level `installed` key, which does not exist. Reading
    it there returns None for every row, which reads as "not installed" and would have
    reported the whole panel uninstalled.
    """
    try:
        row = json.loads(result.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    install = row.get("install")
    panel = row.get("panel")
    if not isinstance(panel, dict):
        return None
    l20 = panel.get("L1.20") or {}
    return run_panel.what_this_row_still_owes(
        installed=bool(isinstance(install, dict) and install.get("installed")),
        l19=(panel.get("L1.19") or {}).get("value"),
        l20=l20.get("value"),
        tests_reported=l20.get("tests_reported"),
        # A limit of ours having run out is on the install row, where it is recorded.
        ours_ran_out=bool(isinstance(install, dict) and install.get("ours_ran_out")))


def main() -> int:
    panel, results = the_panel(), every_kept_result()
    lines: list[str] = []
    finished_everywhere = 0
    for language, drawn in sorted(panel.items()):
        finished, partial, absent = [], [], []
        for full_name in sorted(drawn):
            result = next((results[key] for key in how_a_result_file_might_be_named(full_name)
                           if key in results), None)
            held = what_this_row_holds(result) if result else None
            if held is None:
                absent.append(full_name)
                continue
            verdict, owed = held
            if verdict == "RAN":
                finished.append(full_name)
            else:
                partial.append((full_name, verdict, owed))
        finished_everywhere += len(finished)
        lines.append(f"{language}: {len(finished)} of {len(drawn)} hold all four readings, "
                     f"{len(partial)} hold some, {len(absent)} have no result file")
        for full_name, verdict, owed in partial:
            lines.append(f"    {verdict:28} {full_name}  owes: {', '.join(owed)}")
        for full_name in absent:
            lines.append(f"    {'NO ROW':28} {full_name}")
    lines.append(f"\n{finished_everywhere} of 300 hold all four readings. "
                 f"{len(results)} result files were read.")
    text = "\n".join(lines)
    (PANEL / "progress.txt").write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
