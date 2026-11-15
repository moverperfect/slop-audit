"""Run one repository (or several) through the whole chain and say whether its tests ran.

Usage:  uv run python runone.py <language> <owner/repo> [<owner/repo> ...]
        uv run python runone.py --keep <language> <owner/repo>     # leave the checkout

Prints the four conditions the brief names: installed, suite executed, L1.19 a number,
L1.20 a count. Exit status is the number of repositories that did not meet all four.
"""
import importlib.util
import json
import os
import pathlib
import shutil
import sys

HERE = "/home/debian/dev/honest/adamzwasserman/slop-audit/openhonest-paper-a-finite-testability"
spec = importlib.util.spec_from_file_location("rp", HERE + "/run_panel.py")
rp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rp)
# THREE OVERRIDES AND NOTHING ELSE. This file is runone.py with a repair pass budget, and it
# is regenerated from it rather than edited, because the last hand-made copy missed seven
# flush=True calls that runone.py had grown: an unflushed line leaves a log claiming a run is
# still cloning hours after it finished, and this lane reads logs to decide what is queued.
#
# THE SUITE BOUND COMES FROM THE DRIVER, through PANEL_SUITE_TIMEOUT, which the generated
# runner sets. This file used to lower it to 600 seconds to surface causes across many
# repositories quickly, and that made OUR limit the answer on three rows: siyuan, GitNexus and
# mermaid each read WE STOPPED IT, which is a sentence about this harness. Three readings are
# now asked of this pass, so it gets the published hour and the row says WE STOPPED IT only
# when an hour was not enough.
#
# Recorded in the log, because the guard in the wrapper has to know which budget produced an
# answer before it decides that running the row again would reach the same sentence.
print(f"  OUR SUITE BOUND: {rp.SUITE_TIMEOUT}", flush=True)
# One randomized run rather than five. A repair pass asks only whether the suite executes, and
# determinism_band refuses to band a run shorter than the published five, so it cannot be read
# as a determinism measurement.
os.environ["PANEL_SEEDS"] = "1"
# And a higher ceiling, because with one seed a timing-sensitive failure costs a wrong
# diagnosis and costs the data nothing: none of these readings is kept.
rp.LOAD_CEILING = 72.0

argv = sys.argv[1:]
keep = "--keep" in argv
argv = [a for a in argv if a != "--keep"]
language, repos = argv[0], argv[1:]

work = pathlib.Path("/mnt/bigdisk/tmp/runone")
work.mkdir(parents=True, exist_ok=True)
bad = 0
for name in repos:
    # The pid in the folder name. Two runs of the SAME repository at once were two runs
    # of the same folder, and the first thing each does is delete it: on 2026-11-12 a
    # second batch rebuilt mem0's checkout under the first, and that row recorded "0
    # finite decision points across 0 files" and an interpreter that "could not be run".
    # A silent corruption that reads as a measurement is the worst kind, so the folder is
    # now this process's own.
    box = work / (name.replace("/", "__") + f"-{os.getpid()}")
    shutil.rmtree(box, ignore_errors=True)
    (box / "tmp").mkdir(parents=True)
    target, scratch = str(box / "repo"), str(box / "tmp")
    print(f"\n===== {name} ({language})", flush=True)
    # Not while the box is already saturated. See run_panel.wait_for_room: a suite
    # starved of cores fails on timing, and L1.20 counts runs that pass.
    rp.wait_for_room(lambda line: print("  " + line, flush=True))
    refused = rp.clone(name, target, scratch)
    if refused:
        print("  CLONE FAILED:", refused[:300], flush=True); bad += 1; continue
    print("  commit:", rp.head_commit(target), flush=True)
    got = rp.install_dependencies(target, language, scratch)
    print(f"  installed: {got.get('installed')}  by: {got.get('by')}  "
          f"verified: {got.get('verified')}", flush=True)
    if not got.get("installed"):
        for a in (got.get("attempts") or []):
            print("    attempt:", str(a)[:400], flush=True)
    panel = rp.slop_audit_panel(target, language, scratch, got.get("python"),
                                got.get("jdk"), got.get("node"))
    # The analyzer's whole answer, and the install's, kept beside the run. Printed output is a
    # summary and a summary is lossy: the count-keyed-on-band defect wrote five wrong verdicts
    # in this lane and six in the C# lane, and the C# lane recovered its six without re-running
    # because it had kept the JSON. Four of this lane's five were recovered from a sentence that
    # happened to carry the number; the fifth cost a 59-minute run. A measurement that took an
    # hour is worth a few kilobytes.
    kept = pathlib.Path(work / f"{name.replace('/', '__')}.json")
    kept.write_text(json.dumps({"full_name": name, "language": language,
                                "commit": rp.head_commit(target),
                                "install": got, "panel": panel}, default=str, indent=1))
    print("  kept:", kept, flush=True)
    l19, l20 = panel.get("l1_19_pct"), panel.get("l1_20_passing_runs")
    for key in ("l1_18_pct", "l1_19_pct", "l1_line_pct", "l1_20_passing_runs", "l1_19_uncollected"):
        print(f"  {key:20} {panel.get(key)}", flush=True)
    for key in ("L1.19", "L1.20"):
        block = panel.get(key)
        if isinstance(block, dict):
            # 1600 and not 500. A reason is the whole point of a row, and the sentences this
            # harness now writes are long: L1.20 carries five seeds' counts, the order source,
            # the share of test tasks reached, and the names of the tests that failed in every
            # run. At 500 characters apple/pkl's row ended "so the suite did not v" and cut off
            # the test name, which is the one fact that tells a broken test from a flaky suite.
            print(f"  {key}: {str(block.get('details'))[:1600]}", flush=True)
    # A limit of OURS running out is not a verdict about the repository. The install step
    # records it where it fires, so this reads the field rather than the prose, and prints
    # WE STOPPED IT instead of DID NOT RUN: a repair pass that cannot tell the two apart will
    # go looking in somebody else's project for a number this harness chose.
    # A suite timeout is one of our limits too, and the analyzer reports it in prose rather
    # than in a field, because L1Result is shared by nine languages and adding a key is not
    # this lane's to do. So these two sentences are matched, and they are OURS: both are
    # written by this harness when a run hits SUITE_TIMEOUT, neither is anything a project
    # prints. The residual risk is a suite that prints one of them itself and lands it in the
    # tail we keep, which would mark a row provisional that was not; a field from the analyzer
    # is the real answer and it is on the list to ask for.
    OUR_SUITE_SENTENCES = ("timed out before coverage could be measured",
                           "a randomized run timed out")
    said = " ".join(str(panel.get(key, {}).get("details", ""))
                    for key in ("L1.19", "L1.20")
                    if isinstance(panel.get(key), dict))
    suite_stopped = [one for one in OUR_SUITE_SENTENCES if one in said]
    stopped = got.get("our_limits") or []
    ok = (bool(got.get("installed")) and isinstance(l19, (int, float))
          and isinstance(l20, str) and l20.partition("/")[0].isdigit())
    if got.get("ours_ran_out"):
        for one in stopped:
            print(f"  OUR LIMIT: {one.get('limit')} allowed {one.get('allowed')} "
                  f"while {one.get('what')}", flush=True)
    for one in suite_stopped:
        print(f"  OUR LIMIT: SUITE_TIMEOUT ran out, which the row states as \"{one}\"",
              flush=True)
    ours = bool(got.get("ours_ran_out")) or bool(suite_stopped)
    print("  VERDICT:", "RAN" if ok else ("WE STOPPED IT" if ours else "DID NOT RUN"),
          flush=True)
    bad += 0 if ok else 1
    if keep:
        print("  kept at", target, flush=True)
    else:
        shutil.rmtree(box, ignore_errors=True)
print(f"\n{len(repos) - bad} of {len(repos)} ran", flush=True)
sys.exit(bad)
