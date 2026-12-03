"""The repositories this lane has never asked a question about, as a list for the repair pass.

A row with no verdict in either logs/ or fastlogs/ has not been attempted once: no install, no
suite, no reason. Those come first, because an unknown cause cannot be fixed and 48 of the
lane's 75 rows were in that state at 03:00 on 2026-11-13.
"""
import pathlib
import re

LANE = pathlib.Path("/home/debian/tslane")


def answered(name: str) -> str:
    safe = name.replace("/", "__")
    for directory in ("logs", "fastlogs"):
        log = LANE / directory / f"{safe}.log"
        if log.is_file():
            found = re.findall(r"VERDICT: (.*)", log.read_text(errors="replace"))
            if found:
                return f"{directory}:{found[-1].strip()}"
    return ""


never = [name for name in (LANE / "repos.txt").read_text().split() if not answered(name)]
out = LANE / "repos_unasked.txt"
draft = out.with_suffix(".txt.partial")
draft.write_text("".join(f"{name}\n" for name in never))
draft.replace(out)
print(f"{len(never)} repositories have never been attempted; wrote {out}")
for name in never:
    print("   ", name)
