#!/bin/bash
# Start the next repositories in the TypeScript lane, two at a time, and never into a
# loaded box.
#
# THE CAP IS NOT A TUNING KNOB, and it lives in one file, tslane/cap, read by cap.sh. bigvps is a 24-core host carrying four
# language lanes at once, and it ran at load 137 to 177 through 2026-11-12. A starved suite
# fails on timing, so L1.20 counts the contention as the project's own flakiness and the
# next person chases a failure the host caused.
#
# Usage: ./launch.sh <list-file> [runner] [--wait]
#   list-file   repos_queue.txt, or any file of owner/repo lines
#   runner      sweep.sh for the panel's own 3600s suite timeout (the measurement),
#               sweepfast.sh for 600s with PANEL_SEEDS=1 (repair; its timeouts are its own)
#   --wait      hold until the lane has room rather than refusing, so a queue started in the
#               background drains by itself as earlier repositories finish
#   --loop      walk the list again after the pool reaches the end of it, through keep.sh,
#               until a pass answers nothing new. A pool walks its list once, and an entry
#               that produced no verdict is simply gone from that pass: remotion, twenty and
#               directus were each dropped that way on 2026-11-12. The guards make another
#               pass cost two seconds per answered row, so looping is how a queue empties
#               without somebody watching it.
set -u
list="${1:?name a list file, such as repos_queue.txt}"
runner="sweep.sh"
wait_for_room="no"
loop="no"
for argument in "${@:2}"; do
  case "$argument" in
    --wait) wait_for_room="yes" ;;
    --loop) loop="yes" ;;
    *) runner="$argument" ;;
  esac
done

# THE LIST IS NOT THE QUESTION; THE PANEL IS. repos.txt was typed by hand and held 74 names
# while the panel's own sample holds 75 TypeScript repositories, so calcom/cal.diy was in no
# queue, no status line and no report, and nothing in this lane could have noticed: every
# tool here reads repos.txt and treats it as what the lane owes. status.sh would have printed
# a clean 74 of 74 for ever. covers.py recomputes the panel's set from the driver's own
# samples_v2.json and corpus_v2.json and refuses a lane whose list is not that set. The check
# is on repos.txt and not on the list this pass walks, because a queue is allowed to be a
# subset and the lane's own list is not.
if ! python3 -I "$HOME/tslane/covers.py" --quiet; then
  echo "refusing to start: the lane's list is not the panel's TypeScript set, see above." >&2
  exit 1
fi

# The ceiling depends on what the pass is for. A measurement pass holds at 48, because a
# starved suite fails on timing and L1.20 then records the host's load as the project's
# flakiness. A repair pass runs one seed, withholds the band for it, and keeps nothing, so a
# timing-sensitive failure there costs a wrong diagnosis and costs the data nothing.
ceiling=48
[ "$runner" = "sweepfast.sh" ] && ceiling=72

# One line per python interpreter actually driving a run, not one per process in the
# pipeline: a single repository is a timeout, a uv and a python, and counting processes
# reported ten repositories where two were running.
mine() { "$HOME/tslane/mine.sh"; }
cap() { "$HOME/tslane/cap.sh"; }

while :; do
  running=$(mine)
  load=$(awk '{printf "%d", $1}' /proc/loadavg)
  if [ "${running:-0}" -lt "$(cap)" ] && [ "$load" -le "$ceiling" ]; then
    break
  fi
  if [ "$wait_for_room" = "no" ]; then
    [ "${running:-0}" -ge 2 ] \
      && echo "$running of this lane's measurements are already running; the cap is $(cap)." \
      || echo "one-minute load average is $load, above $ceiling. Not starting."
    exit 1
  fi
  # TEN SECONDS, NOT SIXTY, and the ceiling above is untouched. bigvps carries four language
  # lanes and its one-minute load swung between 65 and 100 all through the night of
  # 2026-11-13: this loop looked once a minute, found 82, 87, 98, and walked past a dip to 67
  # that lasted less than a minute. A pass that can only start in a dip has to be looking when
  # one comes. Polling faster asks the same question more often; it does not lower the bar.
  sleep 10
done

cd ~/tslane || exit 1
# pool.sh, not xargs, and its output is kept rather than discarded. xargs aborts the whole
# pool when one child dies by a signal, and sending its output to /dev/null threw away the
# one line that said so: this lane sat idle for 74 minutes on 2026-11-12 because killing one
# repository's pipeline by name reached the wrapper xargs had started. See pool.sh.
driver="./pool.sh"
[ "$loop" = "yes" ] && driver="./keep.sh"
nohup setsid "$driver" "$list" "$runner" >> ~/tslane/pool.log 2>&1 </dev/null &
echo "started $driver over $list with $runner, $(cap) at a time; pool.log has every start"
