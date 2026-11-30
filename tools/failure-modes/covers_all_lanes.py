"""Which repositories of the panel no lane has touched, by either a queue or a log.

WHY THIS EXISTS. The TypeScript lane's list held 74 names where the panel names 75, and
calcom/cal.diy was in no queue, no status line and no report. Nothing in that lane could
have noticed, because every tool there reads the lane's own list as the question. A panel
short by one repository measures 299 and says 300.

ASKED OF BOTH PLACES A LANE REMEMBERS, which the first version of this script got wrong. It
compared the panel against each lane's current pass queue, and a pass queue holds what is
still owed: the C# lane's pass 9 list holds 18 names and that lane has measured 26, so the
script reported 57 of 75 missing and every one of those was a repository already done. A
lane remembers a repository in two places, the list it is queued on and the log it wrote,
so the question has to be asked of both.

THE PANEL IS samples_v2.json, the union of its three samples: 25 repositories per language
per sample, 75 per language, 300 in all. A lane's list is a working copy of that and this
prints where the two differ.
"""
from __future__ import annotations

import json
import pathlib

from l1_analyzer.boundary import boundary

HERE = pathlib.Path("/home/debian")
PAPER = HERE / "dev/honest/adamzwasserman/slop-audit/openhonest-paper-a-finite-testability"

QUEUES: dict[str, tuple[pathlib.Path, ...]] = {
    "TypeScript": (HERE / "tslane/repos.txt",),
    "Java": (HERE / "javarepos.txt",),
    "C#": (HERE / "cslane2/pass9_lane0.txt", HERE / "cslane2/pass9_lane1.txt"),
    "Python": (HERE / "python_lane_list.txt",),
}

# FOUND RATHER THAN LISTED, and that is the correction that matters. The first version of
# this script named the log directories it knew about, so a lane's logs it had not been told
# about read as repositories nobody had touched: it reported 27 of 300 untouched, and
# google/guice was in `rows.json` and in four other files all along. There are 561 of these
# logs in 25 directories across nine of the lanes' passes, and no list of mine would have
# stayed current with them. So the logs are found by their own two spellings instead.
@boundary
def every_log_file_name() -> list[str]:
    """The bare name of every per-repository log any lane has written, wherever it wrote it.

    It obtains data and decides nothing: which repository a name belongs to is decided by
    `every_per_repository_log` below, over names alone."""
    home = pathlib.Path("/home/debian")
    found: list[str] = []
    for pattern in ("*__*.log", "*_*.log", "*__*.json"):
        found += [path.name for path in home.glob(f"*/{pattern}")]
        found += [path.name for path in home.glob(f"*/*/{pattern}")]
        found += [path.name for path in home.glob(pattern)]
    return found


def every_per_repository_log(names: list[str]) -> set[str]:
    """Every repository any lane has written a log for, read out of the log names. Pure."""
    return {_without_its_suffixes(name) for name in names}


def _without_its_suffixes(name: str) -> str:
    name = name.lower()
    for suffix in (".log", ".json", ".jsonl", ".out", ".partial"):
        name = name.removesuffix(suffix)
    # A repeated pass appends `.1`, `.2` to the same repository's log.
    while name and name.rsplit(".", 1)[-1].isdigit() and "." in name:
        name = name.rsplit(".", 1)[0]
    return name


def how_the_lanes_spell_it(full_name: str) -> set[str]:
    """Every file name and list entry this repository could be written as.

    Three spellings are in use and all three are in the logs: `owner/repo` on a list,
    `owner__repo` in a file name, and `owner_repo` in the Python lane's file names. Case
    varies too. Generated from the panel's name rather than parsed out of a file name,
    because `ccxt_ccxt.log` cannot be split back into an owner and a repository when either
    one may itself hold an underscore.
    """
    owner, _, repo = full_name.partition("/")
    return {f"{owner}/{repo}".lower(), f"{owner}__{repo}".lower(), f"{owner}_{repo}".lower()}


@boundary
def what_each_list_says(paths: tuple[pathlib.Path, ...]) -> list[str]:
    """The text of each queue list that exists, in the order named. A list that is not there
    contributes nothing, which is the same answer as an empty one: the lane never queued it."""
    return [path.read_text() for path in paths if path.is_file()]


def what_a_lane_has_on_a_list(texts: list[str]) -> set[str]:
    """Every repository named on the lists whose text is handed in. Pure."""
    held: set[str] = set()
    for text in texts:
        for line in text.splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                held.add(line.split()[0].strip().lower())
    return held


def main() -> int:
    samples = json.loads((PAPER / "samples_v2.json").read_text())["samples"]
    corpus = {row["full_name"]: row["language"]
              for row in json.loads((PAPER / "corpus_v2.json").read_text())}
    panel: dict[str, list[str]] = {}
    for drawn in samples.values():
        for full_name in drawn:
            panel.setdefault(corpus[full_name], []).append(full_name)

    untouched = 0
    for language, drawn in sorted(panel.items()):
        queued = what_a_lane_has_on_a_list(what_each_list_says(QUEUES[language]))
        logged = every_per_repository_log(every_log_file_name())
        known = queued | logged
        missing = [name for name in sorted(drawn)
                   if not (how_the_lanes_spell_it(name) & known)]
        print(f"{language}: the panel names {len(drawn)}, the lane knows "
              f"{len(drawn) - len(missing)} of them ({len(queued)} on a list, "
              f"{len(logged)} with a log), {len(missing)} in neither place")
        for name in missing:
            print(f"    IN NEITHER A QUEUE NOR A LOG  {name}")
            untouched += 1
    print(f"\n{untouched} of 300 are in no lane's queue and have no log")
    return 1 if untouched else 0


if __name__ == "__main__":
    raise SystemExit(main())
