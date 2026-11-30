"""One line per C# repository measured, and every refusal classified by its reason.

The word DID NOT RUN says nothing on its own. What matters is whose limit ended the run, so
each refusal is read and sorted into one of four classes, and the default is the one that
demands attention rather than the one that closes the row:

  OURS     a limit this harness chose ended the run: our suite timeout, our cap on candidate
           solutions, our depth of directory search. The repository is still owed a real
           measurement and this row never satisfies a guard that would stop us retrying.
  HOST     this machine cannot run it: no Windows desktop runtime, no .NET workload, no
           process table. The repository is owed a measurement on a host that can.
  PROJECT  the repository's own tree ends the run: a package published nowhere, a private
           feed that refuses us, no test project at all. Evidence to escalate, not to fix.
  UNREAD   a reason no rule here recognises. Suspect by default, and the reason is printed in
           full so it can be read and then classified.

A verdict is current only when the instrument that produced it is the one standing now. The
runner stamps each answer with the driver's digest over every analyzer module and the driver
itself, and a row whose stamp does not match is marked STALE.

STALE is a fact recorded on the row and not an item owed anything. It does not matter which
version of the analyzer measured a repository as long as the row says which, which is the same
rule that covers the repository's own commit, so nothing is re-measured on these grounds. The
final serial run happens because of load: a determinism count taken while four lanes share 24
cores records our contention as the project's flakiness, and that is a defect in the number
rather than a question about which code produced it.

Each row is judged from the answer the runner kept as JSON, which is written once and
completely, in preference to the text log, which is written as the run goes. A row with no
kept answer says so in its reason. Judging from a log is what put six wrong verdicts in this
lane: the driver keyed the L1.20 count on the band, a repair pass at one run withholds every
band, and a suite that ran then recorded no count at all.

usage: python3 cssum.py [-v]
"""
import json
import pathlib
import re
import sys
import time

from l1_analyzer.boundary import boundary

LOGS = pathlib.Path("/home/debian/cslane2/logs")

# Each class, as the phrases a reason carries. Ours first, because a reason naming both our
# timeout and a project's missing package is still a run we cut short.
CLASSES: list[tuple[str, tuple[str, ...]]] = [
    ("OURS", ("timed out before coverage could be measured", "a run timed out",
              "raise it with --timeout", "this harness offered",
              "within five directory levels",
              "this harness stopped the run before it finished")),
    ("HOST", ("Microsoft.WindowsDesktop.App", "no readable process table",
              "workloads must be installed", "Could not find 'mono' host",
              "No frameworks were found", "host for the 'ARM64' architecture",
              "framework 'Microsoft.WindowsDesktop.App'",
              # WinUI's XAML compiler is a Windows program. files-community/Files builds its
              # test project through Microsoft.UI.Xaml.Markup.Compiler and stops on "Xaml
              # Internal Error error WMC9999", which is the compiler refusing to run here
              # rather than anything about their XAML.
              "WMC9999", "Xaml Internal Error", "Microsoft.UI.Xaml.Markup.Compiler",
              # A pre-build step calling a Visual Studio batch file. ScreenToGif's own
              # application project does this, so its solution cannot build without Visual
              # Studio even before its test host is asked for.
              "vsvars32.bat", "MSB3073")),
    ("PROJECT", ("Unable to find package", "403 (Forbidden)", "NU1301", "NU1101", "NU1102",
                 "holds no .sln", "test discoverer & executors",
                 "was not found", "no test project named as a test project")),
]


def classify(reason: str) -> str:
    for name, phrases in CLASSES:
        if any(phrase in reason for phrase in phrases):
            return name
    return "UNREAD"


KEPT = pathlib.Path("/mnt/bigdisk/tmp/csone")

# The three hours the box carried a load of 98 to 125, because another lane's pool started 41
# measurements at once: its cap counted a command pattern that no longer matched what it
# started, so the count never rose. Nothing measured in that window is wrong in the way a
# coverage figure can be wrong, because L1.19 counts the branches a suite reaches and
# contention does not change which ones those are, and this lane runs one seed with the band
# withheld, so no determinism figure from it was published as one. What a count from that
# window cannot support is a statement about a project's flakiness: a test cancelled on a
# timeout under our load looks exactly like a test that is flaky. StockSharp/StockSharp is the
# row that matters here, 78 failed of 6,528 in 11 minutes 39 seconds with MSTest's
# CancellationTokenSource in the stack, which is the shape of our load and not of its suite.
CONTENDED = (
    time.mktime(time.strptime("2026-11-12 16:41", "%Y-%m-%d %H:%M")),
    time.mktime(time.strptime("2026-11-12 19:49", "%Y-%m-%d %H:%M")),
)
COUNT = re.compile(r"\d+/\d+")
DRIVER = ("/home/debian/dev/honest/adamzwasserman/slop-audit/"
          "openhonest-paper-a-finite-testability/run_panel.py")


@boundary
def current_instrument() -> str:
    """The digest of the instrument as it stands now, by the driver's own reckoning.

    The driver hashes every analyzer module and itself. One digest over one set of inputs,
    because three lanes with three digests would each invalidate a different set of answers,
    which is worse than none."""
    import importlib.util
    import tempfile

    spec = importlib.util.spec_from_file_location("rp", DRIVER)
    driver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)
    return str(driver.write_manifest(
        pathlib.Path(tempfile.mkdtemp()) / "panel_instrument.json")["instrument"])


@boundary
def kept_answers(repo: str) -> list[tuple[str, float]]:
    """Every kept answer for this repository, as its text and the moment it was written.

    It obtains data and decides nothing: which of them is this repository's answer is decided
    by `kept` below, over the text obtained here. A file that will not open contributes
    nothing, which is the same answer as one that is not there."""
    found: list[tuple[str, float]] = []
    for path in KEPT.glob(f"*/{repo.replace('/', '__')}.json"):
        try:
            found.append((path.read_text(errors="ignore"), path.stat().st_mtime))
        except OSError:
            continue
    return found


def kept(answers: list[tuple[str, float]]) -> dict | None:
    """The analyzer's whole answer for this repository, as the runner kept it, with the moment
    it was taken added under `measured_at` so a row can say whether it came from the three
    hours this box was contended. Pure."""
    for said, when in answers:
        try:
            whole = json.loads(said)
        except json.JSONDecodeError:
            continue
        whole["measured_at"] = when
        return whole
    return None


def four_conditions(whole: dict) -> tuple[str, str, str, str, str]:
    """The verdict computed from the answer itself, by the four conditions the brief names.

    Not read off the VERDICT line a previous run printed. That line was wrong for six
    repositories: the driver's `resolved` keyed the L1.20 count on the band, and a repair pass
    at one run withholds every band, so a suite that ran 2,270 tests recorded no count and the
    runner called it DID NOT RUN. A limit of ours had become the repository's answer. The
    count is read from the value here for the same reason the driver now reads it there:
    digits on both sides of a slash is a reading, whatever the band says about comparability.
    """
    panel, install = whole.get("panel") or {}, whole.get("install") or {}
    l19 = (panel.get("L1.19") or {}).get("value")
    l20 = str((panel.get("L1.20") or {}).get("value"))
    installed = bool(install.get("installed"))
    numeric = isinstance(panel.get("l1_19_pct"), (int, float))
    counted = bool(COUNT.fullmatch(l20))
    said = []
    for key in ("L1.19", "L1.20"):
        block = panel.get(key)
        said.append(str(block.get("details")) if isinstance(block, dict) else "")
    verdict = "RAN" if installed and numeric and counted else "DID NOT RUN"
    return (verdict, str(installed), str(l19), l20, " ".join(said))


@boundary
def log_text(log: pathlib.Path) -> str:
    """One run's log, as written. It reads and decides nothing."""
    return log.read_text(errors="ignore")


def read(text: str) -> tuple[str, str, str, str, str]:
    """What a text log says about a run, read from the text alone. Pure."""
    verdict = ("RAN" if "VERDICT: RAN" in text
               else "DID NOT RUN" if "VERDICT: DID NOT RUN" in text else "RUNNING")
    installed = re.search(r"installed: (\w+)", text)
    found = []
    for key in ("L1.19", "L1.20"):
        match = re.search(rf"{re.escape(key)}: (\S+) \| (.{{0,900}})", text)
        found.append((match.group(1), match.group(2)) if match else ("-", ""))
    return (verdict, installed.group(1) if installed else "?",
            found[0][0], found[1][0], f"{found[0][1]} {found[1][1]}")


@boundary
def every_command_line() -> list[list[str]]:
    """Every process's arguments, from the process table. A process that has gone between the
    listing and the read contributes nothing. It obtains data and decides nothing."""
    found: list[list[str]] = []
    for entry in pathlib.Path("/proc").glob("[0-9]*"):
        try:
            found.append(entry.joinpath("cmdline").read_bytes()
                         .decode(errors="ignore").split("\0"))
        except OSError:
            continue
    return found


def in_flight(command_lines: list[list[str]]) -> set[str]:
    """Which repositories this lane is measuring right now, read from the process arguments.

    A log with no verdict means one of two things, and they are not the same: a run still
    going, or a run this harness stopped. The second is a limit of ours as surely as a timeout
    is, so it is named and counted rather than left looking like progress.

    Pure: it reads the arguments it is handed and opens nothing."""
    found: set[str] = set()
    for args in command_lines:
        if any(piece.endswith("csone.py") for piece in args):
            found.update(piece for piece in args if "/" in piece and not piece.startswith("/"))
    return found


def main() -> None:
    running = in_flight(every_command_line())
    now = current_instrument()
    rows = []
    # `<name>.1.log` and so on are what a previous attempt said, kept rather than overwritten
    # so a re-run cannot destroy evidence. They are prior attempts and not repositories.
    for log in sorted(p for p in LOGS.glob("*.log")
                      if not p.stem.rsplit(".", 1)[-1].isdigit()):
        name = log.stem.replace("__", "/")
        whole = kept(kept_answers(name))
        if whole is not None:
            verdict, installed, l19, l20, reason = four_conditions(whole)
        else:
            # No kept answer, so this row is read from a text log, which is written as the run
            # goes. The runner flushes every print now, so a line that is there is there; what
            # a log still cannot say is whether more is coming. The source is named on the row
            # rather than assumed, because a reader deciding what to re-measure needs to know
            # which rows were judged from a file that was still being written.
            verdict, installed, l19, l20, reason = read(log_text(log))
            reason = f"[read from the log, not from a kept answer] {reason}"
        if verdict == "RUNNING" and name not in running:
            verdict, reason = "DID NOT RUN", "this harness stopped the run before it finished"
        # A verdict counts only when the instrument that produced it is the current one. A
        # harness fix invalidates exactly the answers it could have changed, and nobody has to
        # remember to clear anything. An answer taken before the stamp existed carries no
        # digest and is stale by the same rule: it cannot say what produced it.
        stamp = str(whole.get("instrument")) if whole else ""
        stale = stamp != now
        taken = float(whole.get("measured_at", 0)) if whole else 0.0
        kind = classify(reason) if verdict == "DID NOT RUN" else ""
        if stale:
            kind = f"{kind} STALE".strip()
        if CONTENDED[0] <= taken <= CONTENDED[1]:
            kind = f"{kind} CONTENDED".strip()
        rows.append((verdict, kind, name, installed, l19, l20, reason))
    order = {"DID NOT RUN": 0, "RUNNING": 1, "RAN": 2}
    rank = {"UNREAD": 0, "OURS": 1, "HOST": 2, "PROJECT": 3, "": 4}
    def place(kind: str) -> int:
        return rank.get(kind.replace("STALE", "").replace("CONTENDED", "").strip(), 4)

    rows.sort(key=lambda r: (order[r[0]], place(r[1]), r[2]))
    for verdict, kind, name, installed, l19, l20, reason in rows:
        print(f"{verdict:12} {kind:26} {name:52} inst={installed:5} 19={l19:9} 20={l20}")
        if (kind.replace("STALE", "").replace("CONTENDED", "").strip()
                in ("UNREAD", "OURS")) or "-v" in sys.argv:
            print(f"      reason: {reason[:600]}")
    print()
    for kind in ("UNREAD", "OURS", "HOST", "PROJECT"):
        count = sum(1 for row in rows
                    if row[1].replace("STALE", "").replace("CONTENDED", "").strip() == kind)
        if count:
            print(f"{kind}: {count}")
    stale = [row for row in rows if "STALE" in row[1]]
    print(f"\nthe instrument now: {now}")
    print(f"answers taken on an older instrument: {len(stale)} of {len(rows)}.")
    loaded = [row for row in rows if "CONTENDED" in row[1]]
    if loaded:
        print(f"\nanswers taken while this box was contended: {len(loaded)}.")
        print("Their coverage figures stand, because L1.19 counts the branches a suite reaches "
              "and our load does not change which ones those are, and no determinism figure "
              "from them was published as one, because this lane runs one seed with the band "
              "withheld. What they cannot support is a statement about a project's flakiness: "
              "a test cancelled on a timeout under our load reads exactly like a flaky test. "
              "Not re-queued, because the panel of record re-measures all 300 at five seeds on "
              "a quiet machine, and not diagnosed from either.")
        for row in loaded:
            print(f"    taken under load: {row[2]} (reads {row[0]} {row[5]})")
    print("A recorded fact and nothing owed. It does not matter which version of the analyzer "
          "measured a repository as long as the row says which, and the digest beside each "
          "answer says it. Nothing is measured again on these grounds. The final serial run "
          "happens for load and for nothing else: a determinism count taken while four lanes "
          "share 24 cores records our contention as the project's flakiness, which is a "
          "defect in the number rather than a question about versions.")
    print(f"RAN: {sum(1 for r in rows if r[0] == 'RAN')}, "
          f"still running: {sum(1 for r in rows if r[0] == 'RUNNING')}, "
          f"of {len(rows)} measured")
    print("\nEvery OURS row is owed a real measurement and no summary here closes one out.")


if __name__ == "__main__":
    main()
