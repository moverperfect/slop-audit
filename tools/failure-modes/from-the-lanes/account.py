"""What each repository in the TypeScript lane still owes, and why.

Three readings per row: a verified install, a suite that executed, and L1.19 as a number. The
five-seed L1.20 belongs to the panel of record, which runs one repository at a time on a quiet
box, because a determinism count taken while four lanes share 24 cores records our own
contention as the project's flakiness (FINAL-RUN.md). A count over fewer runs is printed with
its run count beside it and is not a shortfall of this lane's.

Usage: python3 account.py
"""
import json
import pathlib
import re

LANE = pathlib.Path("/home/debian/tslane")
# <clean>/<runs>, and nothing else. L1.20 writes "n/a" when it has no reading, which holds a
# slash and is not a count: splitting on the slash and reading the second half gave int("a").
# The same shape stale_rows.py matches when it looks for a count the band threw away.
A_RUN_COUNT = re.compile(r"^[0-9]+/[0-9]+$")
KEPT = pathlib.Path("/mnt/bigdisk/tmp/runone")


def verdict_of(path: pathlib.Path) -> str:
    if not path.is_file():
        return ""
    found = re.findall(r"VERDICT: (.*)", path.read_text(errors="replace"))
    return found[-1].strip() if found else ""


def reason_of(path: pathlib.Path) -> str:
    """The one sentence that says why, shortest useful form."""
    if not path.is_file():
        return ""
    text = path.read_text(errors="replace")
    install = re.search(r"installed: (\w+)", text)
    if install and install.group(1) == "False":
        first = re.search(r"attempt: (.*)", text)
        return "install refused: " + (first.group(1)[:150] if first else "no attempt logged")
    for key in ("L1.20", "L1.19"):
        said = re.search(rf"{re.escape(key)}: (.*)", text)
        if said:
            return key + ": " + said.group(1)[:220]
    return ""


rows = []
for name in (LANE / "repos.txt").read_text().split():
    safe = name.replace("/", "__")
    measured = verdict_of(LANE / "logs" / f"{safe}.log")
    triaged = verdict_of(LANE / "fastlogs" / f"{safe}.log")
    kept = KEPT / f"{safe}.json"
    inst = l19 = l20 = None
    # THE VERDICT WORD DECIDES WHETHER THERE IS AN ANSWER AT ALL, and only then are its
    # numbers read. The kept JSON outlives the log: a log moved aside because our side
    # changed under it leaves <owner__repo>.json where it was, and reading that first
    # reported install: True and L1.19 None for remotion, videojs and project-nomad minutes
    # after their answers were withdrawn, so all three were filed as waiting on a fix that
    # had already landed instead of being queued. status.sh says the same rule in its own
    # words: the harness's own verdict word decides, not a figure found beside it.
    if not (measured or triaged):
        rows.append({"name": name, "complete": False, "measured": "-", "triaged": "-",
                     "inst": None, "l19": None, "l20": None,
                     "short": ["install", "a suite that executed", "L1.19"], "why": ""})
        continue
    unreadable = ""
    if kept.is_file():
        try:
            whole = json.loads(kept.read_text())
            inst = (whole.get("install") or {}).get("installed")
            panel = whole.get("panel") or {}
            l19, l20 = panel.get("l1_19_pct"), panel.get("l1_20_passing_runs")
            # A SHARE CANNOT EXCEED 100, AND A ROW THAT HOLDS A LARGER FIGURE THERE IS STALE.
            # Where a coverage run refused, the analyzer used to fall back to a static count of
            # decision branches and write it into the field a reader takes for the share:
            # videojs/video.js read 10,242. The count has its own field now and the share is
            # withheld, so a figure over 100 dates the row to before that fix, and counting it
            # as a reading would report a repository as finished on a number that cannot mean
            # what the column says. tools/failure-modes/stale_rows.py found three in this lane.
            if isinstance(l19, (int, float)) and l19 > 100:
                l19 = None
            # AND A RUN COUNT THROWN AWAY WITH ITS BAND IS STILL A RUN COUNT. The driver used
            # to read its flat column off the L1.20 band, and L1.20 withholds the band when
            # part of a suite never loaded, so mem0ai/mem0 ran 2,270 tests in a randomized
            # order, reported "0 of 1 runs passed cleanly" and recorded no count at all. The
            # block itself carries the value, so it is read when the flat column is empty.
            if l20 is None:
                block = panel.get("L1.20")
                if (isinstance(block, dict) and isinstance(block.get("value"), str)
                        and A_RUN_COUNT.match(block["value"])):
                    l20 = block["value"]
        # AN ANSWER THAT WILL NOT OPEN IS NOT AN ABSENT ANSWER. This caught the failure and
        # carried on, so a row whose kept JSON was truncated mid-write read exactly like a
        # row the runner had never reached, and the fallback below then filed it as waiting
        # on a measurement that had already been taken. The reason goes on the row instead.
        except (OSError, json.JSONDecodeError) as exc:
            unreadable = f"{kept.name} would not open ({exc.__class__.__name__})"
    # AND THE LOG WHERE THERE IS NO KEPT ANSWER. runone.py began keeping the whole answer
    # beside each run partway through 2026-11-12, so the earliest measurement rows - echarts,
    # lossless-cut, AdGuardHome and five others - have a log and no JSON. Reading only the
    # JSON reported one complete row where there were seven, which is the same kind of wrong
    # answer as reading only the log: status.sh falls back the same way and says why.
    if inst is None and l19 is None and l20 is None:
        for directory in ("logs", "fastlogs"):
            log = LANE / directory / f"{safe}.log"
            if not log.is_file():
                continue
            text = log.read_text(errors="replace")
            said = re.search(r"installed: (\w+)", text)
            number = re.search(r"l1_19_pct\s+([0-9.]+|None)", text)
            count = re.search(r"l1_20_passing_runs\s+(\S+)", text)
            if said:
                inst = said.group(1) == "True"
            if number and number.group(1) != "None":
                l19 = float(number.group(1))
            if count and count.group(1) != "None":
                l20 = count.group(1)
            if inst is not None:
                break
    # A SUITE THAT EXECUTED IS A RUN COUNT, whatever the count of clean runs is. L1.20 reads
    # "<clean>/<runs>", so a denominator of one or more says the suite was run that many
    # times; zero clean runs out of five is a suite that executed and failed, which is a
    # reading, and None is a suite that never ran at all.
    runs = 0
    if isinstance(l20, str) and A_RUN_COUNT.match(l20):
        runs = int(l20.partition("/")[2])
    complete = bool(inst and isinstance(l19, (int, float)) and runs >= 1)
    short = []
    if not inst:
        short.append("install")
    if runs < 1:
        short.append("a suite that executed")
    if not isinstance(l19, (int, float)):
        short.append("L1.19")
    rows.append({"name": name, "complete": complete, "measured": measured or "-",
                 "triaged": triaged or "-", "inst": inst, "l19": l19, "l20": l20,
                 "short": short,
                 "why": " ".join(part for part in (
                     unreadable,
                     reason_of(LANE / "logs" / f"{safe}.log")
                     or reason_of(LANE / "fastlogs" / f"{safe}.log")) if part)})

done = [r for r in rows if r["complete"]]
print(f"{len(done)} of {len(rows)} repositories have all three readings\n")
print("COMPLETE")
for r in done:
    print(f"  {r['name']:<42} inst={r['inst']} 19={r['l19']} "
          f"20={r['l20']} (the panel of record replaces this count)")
print("\nSHORT")
for r in rows:
    if r["complete"]:
        continue
    print(f"  {r['name']:<42} measured={r['measured']:<14} repair={r['triaged']:<14} "
          f"short of: {', '.join(r['short'])}")
    if r["why"]:
        print(f"      why: {r['why']}")

# A COUNT PER REASON, because "68 short" is not a work list. The buckets are what each row
# needs next, not what it reported last.
buckets: dict[str, list[str]] = {}
for r in rows:
    if r["complete"]:
        continue
    if r["measured"] == "-" and r["triaged"] == "-":
        key = "never attempted: no install, no suite, no reason"
    elif r["measured"] == "WE STOPPED IT" or r["triaged"] == "WE STOPPED IT":
        key = "a limit of ours ran out; owed a run at the budget this pass now has"
    elif not r["inst"]:
        key = "install refused"
    else:
        key = "installed, but the suite did not execute"
    buckets.setdefault(key, []).append(r["name"])
print()
for key, names in sorted(buckets.items(), key=lambda kv: -len(kv[1])):
    print(f"{len(names):>3}  {key}")
    for name in names:
        print("       ", name)


# THE QUEUE IS WRITTEN FROM THE ANSWER, not typed again beside it. A hand-made list is how
# calcom/cal.diy came to be in no queue at all, and a list built from "what is unmeasured"
# while runs are in flight is how Fission-AI/OpenSpec came to run twice at once. This file is
# the one place that decides what is short, so it is the one place that writes the list.
def write_list(name: str, chosen: list[dict]) -> None:
    path = LANE / name
    draft = path.with_suffix(".txt.partial")
    draft.write_text("".join(f"{row['name']}\n" for row in chosen))
    draft.replace(path)
    print(f"wrote {path}: {len(chosen)} rows")


short = [r for r in rows if not r["complete"]]
# A row installed, whose suite did not execute, is waiting on a fix of ours rather than on a
# slot: mocha driven under c8, a custom node script, playwright, and the @swc/jest transform
# that instruments nothing. Running it again before the fix spends the budget to reach the
# same sentence.
# The test is INSTALLED AND NO L1.19, whatever the verdict word said. A row that installed and
# produced no number has been looked at once and stopped somewhere we own: the suite did not
# execute, or it executed and the coverage report named no file. react-hook-form is the second
# kind - 1,924 of its tests pass and its @swc/jest transform instruments nothing - and a filter
# written on the words "a suite that executed" missed it.
on_our_fix = [r for r in short
              if r["inst"] and not isinstance(r["l19"], (int, float))
              and r["measured"] != "WE STOPPED IT" and r["triaged"] != "WE STOPPED IT"]
now = [r for r in short if r not in on_our_fix]
print()
write_list("repos_short.txt", short)
write_list("repos_now.txt", now)
write_list("repos_on_our_fix.txt", on_our_fix)


# WHICH KEPT RESULT FILES HOLD A FIGURE THE CURRENT INSTRUMENT WOULD NOT WRITE. Not a second
# script: this file already decides what each row owes, and a row resting on a stale figure
# owes a re-run. The two shapes are tools/failure-modes/stale_rows.py's, which read every kept
# result file under /mnt/bigdisk/tmp rather than any lane's summary, because no lane's summary
# can tell a stale row from a current one. A share cannot exceed 100: where a coverage run
# refused, the analyzer used to write a static count of decision branches into the field a
# reader takes for the share, and chrome-devtools-mcp held 2,005, claude-code-router 16,232 and
# shannon 3,497. A run count is still a count when L1.20 withheld its band, and the driver used
# to key its flat column on the band and lose both.
#
# The figures live in the result file, so only a re-run clears them. A row named here is one
# whose kept answer must not be read as a reading until that run has happened.
stale_share = []
lost_count = []
for name in (LANE / "repos.txt").read_text().split():
    kept = KEPT / f"{name.replace('/', '__')}.json"
    if not kept.is_file():
        continue
    try:
        panel = json.loads(kept.read_text()).get("panel")
    except (OSError, json.JSONDecodeError):
        continue
    if not isinstance(panel, dict):
        continue
    said = (panel.get("L1.19") or {}).get("value")
    count = (panel.get("L1.20") or {}).get("value")
    if isinstance(said, (int, float)) and said > 100:
        stale_share.append(f"{name} (the share field holds {said})")
    if (isinstance(count, str) and A_RUN_COUNT.match(count)
            and panel.get("l1_20_passing_runs") is None):
        lost_count.append(f"{name} (the L1.20 block holds {count} and the flat column none)")
print(f"\nkept result files holding a count in the share field: {len(stale_share)}")
for one in stale_share:
    print("   ", one)
if lost_count:
    print(f"kept result files whose run count went with its band: {len(lost_count)}")
    for one in lost_count:
        print("   ", one)
