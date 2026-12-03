"""Does the lane's list cover every TypeScript repository the panel names?

A REPOSITORY MISSING FROM THE LIST IS NEVER MEASURED AND NEVER MISSED. repos.txt was typed
by hand and held 74 names; the panel's own sample holds 75 TypeScript repositories, and
calcom/cal.diy was in neither the queue nor any status line nor any report on 2026-11-12.
Nothing could have noticed: every tool in this lane reads repos.txt and treats it as the
question, so a name absent from it is absent from the answer as well. status.sh would have
printed a clean 74 of 74 forever.

The panel's set is computed the way the panel computes it: the three samples of 100 in
samples_v2.json, crossed with the language field of corpus_v2.json. Both files belong to the
driver, so this check reads them rather than holding its own copy of the list.

Usage: python3 covers.py [--quiet]      exit 0 when the list covers the panel's set
"""
import json
import pathlib
import sys

from l1_analyzer.boundary import boundary

HERE = pathlib.Path("/home/debian/dev/honest/adamzwasserman/slop-audit/"
                    "openhonest-paper-a-finite-testability")
LIST = pathlib.Path("/home/debian/tslane/repos.txt")
LANGUAGE = "TypeScript"


@boundary
def the_panels_json() -> tuple[str, str]:
    """The corpus and the sample draw, as text. It reads and decides nothing."""
    return ((HERE / "corpus_v2.json").read_text(), (HERE / "samples_v2.json").read_text())


def panel_set(corpus_said: str, samples_said: str) -> set[str]:
    """Every repository of this lane's language that the panel names. Pure."""
    corpus = json.loads(corpus_said)
    rows = (corpus if isinstance(corpus, list)
            else corpus.get("repositories") or corpus.get("rows") or [])
    language = {row["full_name"]: str(row.get("language")) for row in rows
                if isinstance(row, dict) and row.get("full_name")}
    samples = json.loads(samples_said)["samples"]
    named = [name for which in sorted(samples) for name in samples[which]]
    return {name for name in named if language.get(name) == LANGUAGE}


def main(argv: list[str]) -> int:
    quiet = "--quiet" in argv
    wanted = panel_set(*the_panels_json())
    held = set(LIST.read_text().split())
    missing = sorted(wanted - held)
    foreign = sorted(held - wanted)
    if missing or foreign:
        for name in missing:
            print(f"MISSING from {LIST}: {name}, which the panel names as {LANGUAGE}",
                  file=sys.stderr)
        for name in foreign:
            print(f"IN {LIST} and not in the panel's {LANGUAGE} set: {name}", file=sys.stderr)
        return 1
    if not quiet:
        print(f"{LIST} covers all {len(wanted)} {LANGUAGE} repositories the panel names")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
