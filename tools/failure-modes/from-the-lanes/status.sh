#!/bin/bash
# One line per repository in the lane: what the measurement pass found, what the repair pass
# triaged, or that it is running or queued.
#
# THE HARNESS'S OWN VERDICT WORD DECIDES, not a phrase found in prose. runone.py prints
# WE STOPPED IT when a limit of ours ran out and DID NOT RUN when the repository's own suite
# did not, and that distinction is the whole triage question. This script used to grep the
# log for "allowed 600s" to make the same call, which was a guess at the wording of a
# sentence somebody else owns.
#
# AND THE NUMBERS COME FROM THE KEPT JSON WHERE THERE IS ONE. runone.py writes the analyzer's
# whole answer beside each run as <owner__repo>.json, written once and completely, where a log
# line can sit in a buffer: the Python lane read its own log and reported the opposite of the
# truth twice because a print had no flush. The log is read only for the verdict word, which
# is one flushed line, and as the fallback for a run that predates the kept answer.
cd ~/tslane || exit 1
KEPT=/mnt/bigdisk/tmp/runone

# THE LANE SAYS WHEN IT IS IDLE, at the top, before anything else. It sat stopped for 74
# minutes on 2026-11-12 and the only reason anybody noticed was that the coordinator went
# looking: the pool had aborted and a pool that aborted looks exactly like a pool that
# finished. A reader of this script now sees the stall whether or not they thought to ask.
# ASKED OF running.sh, not of a pattern this file spells for itself. This script carried a
# fifth copy of the regex over the process table, and it was not the same regex: it required
# the executable to be python3 AND the runner to follow a space, which the four others did
# not. A lane that reports what is running from one pattern while its cap is held by another
# can say STALLED over two live measurements.
running=$(./mine.sh)
last_start=$(grep -h 'starting ' pool.log 2>/dev/null | tail -1)
idle_for="never"
if [ -f pool.log ]; then
  idle_for=$(( ( $(date +%s) - $(stat -c %Y pool.log) ) / 60 ))
fi
if [ "${running:-0}" -eq 0 ]; then
  pool=$(pgrep -fc 'pool\.sh' >/dev/null 2>&1 && echo "a pool is running" || echo "NO POOL IS RUNNING")
  echo "STALLED: nothing is measuring, $pool, pool.log last touched ${idle_for} minutes ago"
  [ -n "$last_start" ] && echo "         last start was: $last_start"
  echo "         restart with: ./launch.sh repos_queue.txt sweepfast.sh --wait"
  echo
elif [ "$idle_for" != "never" ] && [ "$idle_for" -ge 60 ]; then
  echo "STALLING: $running measuring, but nothing has started in ${idle_for} minutes"
  echo
fi
live=$(./running.sh | awk '{print $2}' | sort -u)

verdict_in() { [ -f "$1" ] && grep -o "VERDICT: .*" "$1" | tail -1 | sed 's/VERDICT: //'; }

# installed, L1.19 and L1.20 out of the kept answer, falling back to the log's summary lines.
numbers() {
  local safe="$1" log="$2"
  if [ -f "$KEPT/$safe.json" ]; then
    python3 - "$KEPT/$safe.json" <<'PY'
import json, sys
whole = json.load(open(sys.argv[1]))
panel = whole.get("panel") or {}
install = whole.get("install") or {}
print("inst={:<6} 19={:<7} 20={}".format(
    str(install.get("installed")), str(panel.get("l1_19_pct")),
    str(panel.get("l1_20_passing_runs"))))
PY
  else
    printf 'inst=%-6s 19=%-7s 20=%s' \
      "$(grep -h -o 'installed: [A-Za-z]*' "$log" 2>/dev/null | head -1 | awk '{print $2}')" \
      "$(grep -h -o 'l1_19_pct *[0-9.A-Za-z]*' "$log" 2>/dev/null | head -1 | awk '{print $2}')" \
      "$(grep -h -o 'l1_20_passing_runs *[0-9/A-Za-z]*' "$log" 2>/dev/null | head -1 | awk '{print $2}')"
  fi
}

while read -r r; do
  safe="${r//\//__}"
  measured=$(verdict_in "logs/$safe.log")
  triaged=$(verdict_in "fastlogs/$safe.log")
  if [ -n "$measured" ] && [ "$measured" != "WE STOPPED IT" ]; then
    printf '%-42s %-14s %s\n' "$r" "$measured" "$(numbers "$safe" "logs/$safe.log")"
  elif echo "$live" | grep -qxF "$r"; then
    printf '%-42s %s\n' "$r" "RUNNING"
  elif [ "$measured" = "WE STOPPED IT" ] || [ "$triaged" = "WE STOPPED IT" ]; then
    # A limit of ours ran out. Not an answer about the repository, and still owed a run.
    printf '%-42s %-14s (a limit of ours ran out)\n' "$r" "our limit"
  elif [ -n "$triaged" ]; then
    # The repair pass answered it, and the answer does not depend on the budget: shannon
    # declares no test command in any of its three manifests whatever it was allowed.
    printf '%-42s %-14s %s\n' "$r" "$triaged" "$(numbers "$safe" "fastlogs/$safe.log")"
  else
    printf '%-42s %s\n' "$r" "queued"
  fi
done < repos.txt
