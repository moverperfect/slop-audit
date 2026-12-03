"""Run the whole Layer 1 panel against this repository and ratchet the slop count.

The pre-commit gate runs THREE checks: god-files, finite-testability and the type-escape
ratchet. The panel is twenty indicators. Until 2026-08-18 nothing ran the other
seventeen against our own tree, and one run of them produced two findings the gate could
not see: a credential in a specification reported as production code, and six git
indicators publishing a band with no counts behind it.

Why this is a ratchet and not a gate. The three the gate enforces are bright lines, pass
or fail. The other seventeen are graded, and this repository is Slop on L1.5 and L1.6
today, honestly: it adds far more than it deletes. A gate demanding zero would block
every commit; a gate demanding nothing would keep missing what this found. So the
baseline records what is true today and the build fails when it gets WORSE.

    uv run python scripts/self_audit.py            # compare against the baseline
    uv run python scripts/self_audit.py --record   # accept today's panel as the baseline

Recording is deliberate and separate, so a regression cannot be absorbed by the same
command that detects it.
"""

from __future__ import annotations

import ast
import json
import pathlib
import sys

from l1_analyzer import git_indicators, indicators, vacuity
from l1_analyzer.boundary import boundary

REPO = pathlib.Path(__file__).resolve().parents[3]
BASELINE = pathlib.Path(__file__).resolve().parent / "self-audit-baseline.json"


def panel(repo: pathlib.Path) -> dict[str, str]:
    """Every indicator's band, keyed by indicator. `--no-exec`, so L1.19 and L1.20 are
    n/a: executing an arbitrary test suite is not something a ratchet should do."""
    results = git_indicators.compute_git_indicators(repo, None, None)
    results.update(indicators.compute_config_indicators(repo))
    results.update(indicators.compute_source_indicators(
        repo, lang="auto", exec_tests=False, timeout_seconds=60, classify_state_bounds=False,
        # No suite runs with exec_tests False, so there is no interpreter for this call to
        # choose. Stated rather than defaulted: the default is what let the gate's own call
        # site be missed when every other one was updated.
        python_executable=None, build_args=(), selected=None))
    return {k: str(v.get("band")) for k, v in sorted(results.items())
            if k.startswith("L1.") and isinstance(v, dict)}


def slop_keys(bands: dict[str, str]) -> list[str]:
    return [k for k, b in bands.items() if b == "Slop"]


def vacuous_paths() -> int:
    """How many vacuous paths `vacuity.check` finds in the analyzer package.

    vacuity.py is 892 lines that only its own test imports, which L1.12 reports as
    test-only. It is not dead: it found the L1.4 and L1.5 empty-denominator defect on
    2026-08-18, a false Slop published over any range that added nothing. A checker that
    finds real defects and that nothing runs is a gate nobody wired, so it is wired here.

    Counted rather than gated, and ratcheted with the panel rather than given its own
    hook, for the same reason: it reports ten today, so a bar demanding zero would fail
    every commit and teach everyone to pass --no-verify."""
    return len(vacuity.check(REPO / "tools" / "l1_analyzer" / "l1_analyzer")["findings"])


def vacuity_checker() -> str:
    """Which checker produced a vacuous-path count, as a short hash of what it decides on.

    A count is only comparable to a count the same instrument produced. Storing a bare
    number means that when the checker improves, the stored figure and the fresh one come
    from two different instruments and the comparison means nothing.

    Both rule files, because `vacuity_size` holds rules the same check applies and a change
    there moves the count exactly as a change to the other one does.

    Hashed over the parse tree with the prose taken out, never over the bytes. A comment or
    a docstring does not decide anything, so an edit to one leaves the count where it was
    and must leave this identity where it was. Hashing bytes makes every prose edit read as
    a new instrument, the ratchet refuses a comparison that was valid, and whoever meets
    that learns to re-record the baseline without reading it."""
    import hashlib

    return hashlib.sha256(b"".join(_rules_in(s) for s in _checker_sources())).hexdigest()[:12]


def _rules_in(source: str) -> bytes:
    """One rule file reduced to what it decides on: the tree, minus every docstring.

    `ast.parse` drops comments on its own, because they reach no node. A docstring does
    reach one, as the first statement of a module, class or function, so it is removed by
    name here.
    """
    tree = ast.parse(source)
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if not isinstance(body, list) or not body:
            continue
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                                 ast.AsyncFunctionDef)):
            continue
        first = body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) \
                and isinstance(first.value.value, str):
            body.pop(0)
            if not body:
                body.append(ast.Pass())
    return ast.dump(tree).encode()


@boundary
def _checker_sources() -> list[str]:
    """The text of the rule files, read from disk. The one edge this identity needs."""
    from l1_analyzer import vacuity_size

    return [pathlib.Path(m.__file__).read_bytes().replace(b"\r\n", b"\n")
            for m in (vacuity, vacuity_size)]


def vacuity_verdict(count: int, recorded: dict[str, object], checker: str) -> str:
    """What this run may say about the count, given what produced the recorded one.

    Four answers, and the fourth is the one that was missing. Two counts from one checker
    compare as they always did. Two counts from different checkers are incomparable, and
    saying so beats a verdict nothing supports: a ratchet that cannot tell "the code got
    worse" from "the checker got better" teaches whoever meets it to run --record, which
    discards whichever of the two it actually was.

    A baseline recorded before this rule carries no checker at all. That is the same
    situation and must not be read as agreement."""
    was = recorded.get("vacuity")
    if not isinstance(was, int) or recorded.get("vacuity_checker") != checker:
        return "incomparable"
    if count > was:
        return "regressed"
    if count < was:
        return "improved"
    return "unchanged"


def main(argv: list[str]) -> int:
    bands = panel(REPO)
    slop = slop_keys(bands)
    measured = len([b for b in bands.values() if b != "n/a"])
    vacuous = vacuous_paths()
    print(f"slop signals: {len(slop)} of {measured} measured  ({', '.join(slop) or 'none'})")
    print(f"vacuous paths: {vacuous}")

    if "--record" in argv:
        BASELINE.write_text(json.dumps(
            {"slop": slop, "bands": bands, "vacuity": vacuous,
             "vacuity_checker": vacuity_checker()}, indent=1, sort_keys=True) + "\n")
        print(f"recorded {BASELINE.name}")
        return 0

    if not BASELINE.is_file():
        print(f"no baseline at {BASELINE}; run with --record", file=sys.stderr)
        return 2

    was = json.loads(BASELINE.read_text())
    new = sorted(set(slop) - set(was["slop"]))
    gone = sorted(set(was["slop"]) - set(slop))
    for k in gone:
        print(f"  improved: {k} is no longer Slop")
    for k in new:
        print(f"  REGRESSED: {k} is now Slop (was {was['bands'].get(k)})", file=sys.stderr)
    was_vacuous = was.get("vacuity")
    verdict = vacuity_verdict(vacuous, was, vacuity_checker())
    if verdict == "regressed":
        print(f"  REGRESSED: {vacuous} vacuous paths, was {was_vacuous}", file=sys.stderr)
        new = new + ["vacuity"]
    elif verdict == "improved":
        print(f"  improved: {vacuous} vacuous paths, was {was_vacuous}")
        gone = gone + ["vacuity"]
    elif verdict == "incomparable" and was_vacuous is not None:
        print(f"  vacuous paths: {vacuous} now, {was_vacuous} recorded, and the two counts "
              "came from different checkers, so neither is a verdict about the other. Run "
              "--record to read this checker's answer as the new baseline.")
    if new:
        print("\nThe panel got worse. Fix it, or run --record in the same commit that "
              "explains why the new reading is the honest one.", file=sys.stderr)
        return 1
    if gone:
        print("\nThe panel improved. Run --record to hold the gain.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
