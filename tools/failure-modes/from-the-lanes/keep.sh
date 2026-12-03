#!/bin/bash
# Keep the queue moving until every entry has an answer.
#
# A POOL THAT EXITS WHEN ITS LIST IS EXHAUSTED LEAVES WORK BEHIND. The list is walked once,
# top to bottom, and an entry that produced no verdict is simply gone from that pass:
# remotion, twenty and directus were each taken off the queue on 2026-11-12 by a generation
# of the runner whose command line was mangled, so each one logged "command not found" and
# the pass moved on. The guards are built for exactly this - a repository with no verdict is
# measured, one with a verdict is skipped - so another pass over the same list costs nothing
# for the answered rows and picks up every row that still owes one.
#
# It stops when a pass answers nothing new, because then the remaining rows are failing for
# a reason a further pass will not change, and a loop that keeps trying is a treadmill.
#
# Usage: ./keep.sh <list-file> <runner>
set -u
list="${1:?name a list file}"
runner="${2:?name a runner}"
cd ~/tslane || exit 1
log="$HOME/tslane/pool.log"

# WHICH ANSWER THIS PASS IS COUNTING. The measurement pass writes logs/ and the repair pass
# writes fastlogs/, and a repair answer is not a measurement: a row that the repair pass
# triaged as DID NOT RUN still owes the five seeds and the L1.20 count, so counting it as
# answered made a measurement pass that measured only such rows look like a pass that
# answered nothing new, and this loop would have stopped on the rows it exists to drive.
case "$runner" in
  sweep.sh) which_dirs="logs" ;;
  *)        which_dirs="logs fastlogs" ;;
esac

answered() {
  # How many entries in the list already carry a verdict, by the runner's own word.
  local n=0
  local name
  local safe
  local d
  while read -r name; do
    [ -n "$name" ] || continue
    safe="${name//\//__}"
    for d in $which_dirs; do
      if [ -f "$d/$safe.log" ] && grep -q 'VERDICT: ' "$d/$safe.log"; then
        n=$(( n + 1 )); break
      fi
    done
  done < "$list"
  echo "$n"
}

pass=0
while :; do
  pass=$(( pass + 1 ))
  before=$(answered)
  printf '%s pass %s over %s: %s of %s already answered\n' \
    "$(date -u +%H:%M:%S)" "$pass" "$list" "$before" "$(wc -l < "$list")" >> "$log"
  ./pool.sh "$list" "$runner" || {
    printf '%s pass %s stopped because the pool halted; see above\n' \
      "$(date -u +%H:%M:%S)" "$pass" >> "$log"
    exit 1
  }
  after=$(answered)
  if [ "$after" -le "$before" ]; then
    printf '%s pass %s answered nothing new (%s of %s); stopping rather than looping\n' \
      "$(date -u +%H:%M:%S)" "$pass" "$after" "$(wc -l < "$list")" >> "$log"
    exit 0
  fi
done
