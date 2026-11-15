#!/bin/bash
# What the Python lane is doing, and one line per repository it has measured.
#
# IT SAYS WHEN NOTHING IS MEASURING, at the top, before anything else. A stopped pool and a
# finished pool look identical from outside: this lane's own load gate stopped the queue for 41
# minutes because a count printed "0" and exited 1, and nobody would have known from the logs.
# A reader sees the stall here whether or not they thought to ask.
#
# THE HARNESS'S OWN VERDICT WORD DECIDES, never a phrase found in prose. runone.py prints
# WE STOPPED IT when a limit of ours ran out and DID NOT RUN when the repository's own suite did
# not, and that distinction is the whole triage question. Reading the log for "timed out" would
# be reading the audited project's output: a suite that prints those words is not our stopwatch.
#
# THE NUMBERS COME FROM THE KEPT JSON WHERE THERE IS ONE. runone.py writes the analyzer's whole
# answer beside each run, written once and completely, where a log line can sit in a buffer: this
# lane read its own log and reported the opposite of the truth twice because a print had no
# flush. The log is read for the verdict word, which is one flushed line, and for runs that
# predate the kept answer.
#
# usage: pystatus.sh [<logdir> ...]   (default: every pyq* and pyrun* directory)
KEPT=/mnt/bigdisk/tmp/runone
BOX_RE='/mnt/bigdisk/tmp/runone/[^/]*'

in_flight() {
  ls -l /proc/*/cwd 2>/dev/null | grep -o "$BOX_RE" \
    | sed 's|.*/||; s|-[0-9]*$||' | sort -u
}

# MY LANE'S REPOSITORIES, from the worklist that defines the lane, and not from whatever boxes
# happen to sit in the shared work directory: all four lanes use it, and filtering against its
# contents claimed ChromeDevTools, grpc-java and langchain4j as this lane's work. That is the
# third counter here to measure the wrong population, after a count of processes standing in for
# a count of repositories and a `pgrep -fc` whose exit code stood in for its output.
LANE=$(mktemp)
trap 'rm -f "$LANE"' EXIT
python3 -c "
import json
for row in json.load(open('$HOME/worklists2/python.json')):
    print(row['repo'].replace('/', '__'))
" > "$LANE" 2>/dev/null
mine_now=$(in_flight | grep -Fxf "$LANE" 2>/dev/null)
pools=$(pgrep -f 'pyqueue\.sh' | wc -l | tr -d ' ')
# The log of the pool we were ASKED about, when we were asked about one. Falling back to the
# newest of every pyq*/queue.log reported pyq6's, 218 minutes stale, as the current figure while
# the question was about pyq7, whose log did not exist yet. A status tool quoting a stale number
# as a current one is the same defect as a log line sitting unflushed, in the tool built to catch
# it: a reader cannot tell the difference and acts on it either way.
if [ -n "$1" ] && [ -d "$1" ]; then
  last_log="$1/queue.log"
  [ -f "$last_log" ] || last_log=""
else
  last_log=$(ls -t ~/pyq*/queue.log 2>/dev/null | head -1)
fi
idle="never"
[ -n "$last_log" ] && idle=$(( ( $(date +%s) - $(stat -c %Y "$last_log") ) / 60 ))

live_count=$(printf '%s\n' "$mine_now" | grep -c . | tr -d ' ')
if [ "${live_count:-0}" -eq 0 ]; then
  if [ "$pools" -eq 0 ]; then
    echo "STALLED: nothing is measuring and NO POOL IS RUNNING"
  else
    echo "STALLED: nothing is measuring, though $pools pool process(es) are alive"
  fi
  echo "         ${last_log:-no queue log} last touched ${idle} minutes ago"
  echo "         restart with: PANEL_SEEDS=1 PANEL_LOAD_CEILING=72 ./pyqueue.sh 2 72 ~/pyqN <repos>"
  echo
elif [ "$idle" != "never" ] && [ "$idle" -ge 60 ]; then
  echo "STALLING: $live_count measuring, but nothing has started in ${idle} minutes"
  echo
else
  echo "measuring now: $(printf '%s ' $mine_now)"
  echo
fi

dirs=("$@")
if [ ${#dirs[@]} -eq 0 ]; then
  dirs=($HOME/pyq $HOME/pyq[0-9] $HOME/pyrun[0-9])
fi
for d in "${dirs[@]}"; do
  for f in "$d"/*.log; do
    [ -f "$f" ] || continue
    name=$(basename "$f" .log)
    [ "$name" = "queue" ] && continue
    verdict=$(grep -o 'VERDICT: .*' "$f" | head -1 | sed 's/VERDICT: //')
    answer="$KEPT/$name.json"
    if [ -f "$answer" ]; then
      read -r l19 l20 < <(python3 - "$answer" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
panel = d.get("panel", {})
l20 = panel.get("L1.20", {})
print(panel.get("l1_19_pct"), l20.get("value") if isinstance(l20, dict) else None)
PY
)
      src="kept"
    else
      l19=$(grep -o 'l1_19_pct *[^ ]*' "$f" | head -1 | awk '{print $2}')
      l20=$(grep -o '[0-9]* of [0-9]* randomized-order runs passed cleanly' "$f" \
            | head -1 | awk '{print $1"/"$3}')
      src="log"
    fi
    printf '%-42s %-14s l19=%-7s l20=%-6s (%s)\n' "$name" "${verdict:-running}" \
      "${l19:--}" "${l20:--}" "$src"
  done
done
