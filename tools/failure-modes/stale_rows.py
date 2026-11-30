"""Which measured rows were taken before a fix that moved their reading, by language.

WHY THIS EXISTS. Two defects in the shared analyzer and driver were fixed on 2026-11-12 and
2026-11-13, and every row measured before each one carries a figure the current instrument
would not write. Nothing re-measures a row on its own, and no lane's summary can tell a
stale row from a current one, because both look like answers.

THE TWO SHAPES.

L1.19 is a share of decision branches, so it cannot exceed 100. When a coverage run refused,
the analyzer used to fall back to a static count of those branches and put the count in the
field a reader takes for the share: videojs read 10,242 and NETworkManager 5,945. The
analyzer now refuses where the figure is meaningless and gives the count its own
`decision_points` field, so a value over 100 in the share field dates the row.

L1.20 is a count of clean runs out of the runs made, and the driver used to read its flat
column off the L1.20 band. L1.20 withholds the band when part of a suite never loaded,
because a band claims a comparability a partial reading has not got, so keying the column on
the band threw the count away with it: mem0ai/mem0 ran 2,270 tests in a randomized order,
reported "0 of 1 runs passed cleanly" and recorded no count at all. The driver reads the
value itself now, so a row whose L1.20 block holds a real count while the flat column holds
nothing dates the row too.

READ FROM THE KEPT RESULT FILES AND NOT FROM THE LOGS, which is the correction that made
this work at all. The first version went through each lane's log looking for a `kept json:`
line. Only the C# lane writes that line: the Python lane writes `kept:`, and the Java lane's
per-repository logs record a checkout directory and no result file. So it read 67 C# rows
and zero of everything else, and printed "0 stale" for three lanes it had not looked at. A
figure over a population you did not read is not a measurement. The result files are the
store every lane writes, so they are what this reads.
"""
from __future__ import annotations

import collections
import json
import pathlib
import re

from l1_analyzer.boundary import boundary

A_RUN_COUNT = re.compile(r"^[0-9]+/[0-9]+$")
# A share, and nothing else, runs from 0 to 100. Anything larger in that field is the branch
# count the old fallback published there, which is what dates the row.
SHARE_CEILING = 100

WORK = pathlib.Path("/mnt/bigdisk/tmp")
# Every directory a lane has kept a result file in. One level down as well, because the C#
# lane keeps its two passes in `csone/p0` and `csone/p1`.
STORES = ("runone", "csone", "installonly", "jvmlane", "verify", "jwork")
PANEL = pathlib.Path("/home/debian/panel")


@boundary
def every_kept_result() -> list[pathlib.Path]:
    """Every result file any lane has kept, in store order. It lists and decides nothing."""
    found: list[pathlib.Path] = []
    for store in STORES:
        here = WORK / store
        if here.is_dir():
            found += sorted(here.glob("*.json")) + sorted(here.glob("*/*.json"))
    return found


@boundary
def the_panels_lists() -> list[tuple[str, str]]:
    """Each of the panel's lists, as its stem and its text. It reads and decides nothing."""
    return [(listed.stem, listed.read_text()) for listed in PANEL.glob("*.txt")]


def the_language_of_each_repository(lists: list[tuple[str, str]]) -> dict[str, str]:
    """Which language the panel drew each repository under, keyed by its file-name spelling.

    From the panel's own four lists rather than from the row, because a row carries the
    language the lane passed to the analyzer and a row measured under the wrong one would
    then classify itself.

    Pure: it reads the text it is handed and opens nothing.
    """
    out: dict[str, str] = {}
    for stem, text in lists:
        language = {"Csharp": "C#"}.get(stem, stem)
        for line in text.splitlines():
            if "/" in line:
                owner, _, repo = line.strip().partition("/")
                out[f"{owner}__{repo}".lower()] = language
                out[f"{owner}_{repo}".lower()] = language
    return out


def main() -> int:
    language_of = the_language_of_each_repository(the_panels_lists())
    read = 0
    stale: dict[str, dict[str, set[str]]] = collections.defaultdict(
        lambda: {"count-as-share": set(), "count-lost": set()})
    unplaced: set[str] = set()
    for result in every_kept_result():
        try:
            panel = json.loads(result.read_text()).get("panel")
        except (OSError, json.JSONDecodeError, AttributeError):
            continue
        if not isinstance(panel, dict):
            continue
        read += 1
        name = result.stem
        language = language_of.get(name.lower())
        if language is None:
            unplaced.add(name)
            continue
        l19 = (panel.get("L1.19") or {}).get("value")
        l20 = (panel.get("L1.20") or {}).get("value")
        if isinstance(l19, (int, float)) and l19 > SHARE_CEILING:
            stale[language]["count-as-share"].add(name)
        if (isinstance(l20, str) and A_RUN_COUNT.match(l20)
                and panel.get("l1_20_passing_runs") is None):
            stale[language]["count-lost"].add(name)

    total = 0
    for language in sorted(stale):
        kinds = stale[language]
        names = kinds["count-as-share"] | kinds["count-lost"]
        total += len(names)
        print(f"{language}: {len(names)} stale "
              f"({len(kinds['count-as-share'])} with a count in the share field, "
              f"{len(kinds['count-lost'])} whose run count was thrown away with its band)")
        for name in sorted(names):
            marks = [kind for kind in ("count-as-share", "count-lost") if name in kinds[kind]]
            print(f"    {name}  [{', '.join(marks)}]")
        slug = language.replace("#", "sharp")
        (PANEL / f"{slug}_stale.txt").write_text("\n".join(sorted(names)) + "\n")
    print(f"\n{read} kept result files read, {total} stale across {len(stale)} lanes. "
          f"Each needs a re-run under the current instrument, not a repair.")
    if unplaced:
        print(f"{len(unplaced)} result files name a repository that is in none of the "
              f"panel's four lists, so they are not counted here: {sorted(unplaced)[:6]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
