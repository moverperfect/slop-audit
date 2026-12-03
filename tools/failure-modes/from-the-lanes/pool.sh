#!/bin/bash
# Work a list of repositories, as many of this lane's at a time as tslane/cap allows, and
# survive one of them being killed.
#
# XARGS ABORTS THE WHOLE POOL WHEN ONE CHILD DIES BY A SIGNAL. Proved on this host on
# 2026-11-12: a four-entry list whose second child SIGTERMs itself prints "xargs: terminated
# by signal 15", exits 125, and never reaches entries three and four. That is what stopped
# this lane for 74 minutes. I killed one repository's pipeline by matching its name, the
# match included the `sweepfast.sh` wrapper that xargs had started, and the pool went with
# it. launch.sh was sending the pool's output to /dev/null, so the one line that said so was
# discarded, and from outside a pool that aborted and a pool that finished its list look
# identical.
#
# A loop has no such rule: a child that is killed is one entry lost, and the next one starts.
# Every start is logged with a timestamp, to pool.log, because an idle lane has to be
# visible; status.sh reads that file to say how long it has been since anything began.
#
# Usage: ./pool.sh <list-file> <runner>   runner is sweep.sh or sweepfast.sh
set -u
list="${1:?name a list file}"
runner="${2:?name a runner, sweep.sh or sweepfast.sh}"
cd ~/tslane || exit 1
# The log is the lane's own unless a caller names another, so a test of this pool cannot
# write lines into the record status.sh reads. One did on 2026-11-12, and pool.log now
# carries three lines about a repository called fake/one.
log="${POOL_LOG:-$HOME/tslane/pool.log}"

# The cap is on THIS LANE, not on this pool, so it is read from the runs that say they are
# running rather than from this shell's own children. A run of mine started by hand holds a
# slot too, which is the point. running.sh answers what is running and prunes the record of
# anything that has died.
mine() { "$HOME/tslane/mine.sh"; }
cap() { "$HOME/tslane/cap.sh"; }

# A HALF-WRITTEN LINE OF THE RUNNER RAN FOUR TIMES ON 2026-11-12, and each time the pool
# recorded a repository that had been taken off the queue without being measured:
#
#   ./sweepfast.sh: line 69: ,: command not found      20:34
#   ./sweepfast.sh: line 68: he: command not found      21:05
#   ./sweepfast.sh: line 99: y: command not found       23:51
#   ./sweepfast.sh: line 86: epair: command not found   23:51
#
# `,` and `he` and `y` and `epair` are the middles of words. No edit writes those, and
# `bash -n sweepfast.sh` passes: the file on disk was whole every time. A running shell reads
# its own script from the file by byte offset, and mkrunners.sh regenerates the runner with
# `cat >`, which truncates and rewrites the same inode. Every instance still running then
# resumed at an offset into different text and ran whatever word happened to start there.
# mkrunners.sh now writes beside the file and moves it into place, so a running instance
# keeps the inode it started with. This pool holds the other half of the rule: the runner is
# parsed before the list is walked and the pool runs a COPY named by its digest, so a
# regeneration during a pass cannot reach a run in flight and the log says which version ran.
runner_src="$HOME/tslane/$runner"
if ! bash -n "$runner_src" 2>>"$log"; then
  printf '%s HALTED: %s does not parse, so nothing was started. Fix it and relaunch.\n' \
    "$(date -u +%H:%M:%S)" "$runner_src" >> "$log"
  exit 1
fi
digest=$(sha256sum "$runner_src" | cut -c1-12)
mkdir -p "$HOME/tslane/runners"
snapshot="$HOME/tslane/runners/$(basename "$runner" .sh).$digest.sh"
cp "$runner_src" "$snapshot.partial.$$" \
  && chmod +x "$snapshot.partial.$$" \
  && mv "$snapshot.partial.$$" "$snapshot"

printf '%s pool started over %s with %s (%s entries), running %s\n' \
  "$(date -u +%H:%M:%S)" "$list" "$runner" "$(wc -l < "$list")" "$snapshot" >> "$log"

while read -r name; do
  [ -n "$name" ] || continue
  # TWO QUESTIONS, TWO NUMBERS. How much room ONE repository needs is the driver's
  # HEADROOM, which the runner reads through headroom.py; how many repositories THIS VOLUME
  # can carry at once is the number below, and it is this lane's own because it is a fact
  # about this lane's checkouts. Holding one number for both is how three lanes came to hold
  # three floors - 25 GB, 40 GB and 20 GB - for a question only the driver should answer.
  #
  # This lane holds three of the largest checkouts on /mnt/bigdisk: remotion 9.4 GB,
  # chrome-devtools-mcp 9.2, twenty 7.9. Three slots is 27 GB of checkout before a single
  # dependency is installed, and the volume hit 0 bytes free at 23:20 on 2026-11-12. So
  # below this mark the pool holds two whatever the cap file says, logs that it did, and
  # recovers by itself when room comes back rather than waiting for somebody to notice.
  CARRIES_THREE_ABOVE_GB=40
  room=$(df --output=avail -BG /mnt/bigdisk 2>/dev/null | tail -1 | tr -dc '0-9')
  allowed=$(cap)
  if [ -n "$room" ] && [ "$room" -lt "$CARRIES_THREE_ABOVE_GB" ] && [ "$allowed" -gt 2 ]; then
    printf '%s %sG free, under the %sG this volume carries three checkouts above, so holding at 2 rather than %s\n' \
      "$(date -u +%H:%M:%S)" "$room" "$CARRIES_THREE_ABOVE_GB" "$allowed" >> "$log"
    allowed=2
  fi
  while [ "$(mine)" -ge "$allowed" ]; do sleep 20; done
  # Which log this pass writes, so a run that executed and produced nothing can be told from
  # a guard that refused before running anything. A refusal leaves no `.incomplete`.
  safe="${name//\//__}"
  where="$HOME/tslane/$([ "$runner" = "sweep.sh" ] && echo logs || echo fastlogs)"
  incomplete="$where/$safe.log.incomplete"
  rm -f "$incomplete"
  # THE FILE THE MEASUREMENT WRITES ABOUT ITSELF. The wrapper creates this the moment it
  # starts the measurement, and only this repository's wrapper writes this name. The call to
  # mine() above has just pruned it if a dead run left it behind, so whatever appears here
  # from now on belongs to the child started below.
  mark="$HOME/tslane/running/$safe.pid"
  began=$(date +%s)
  printf '%s starting %s\n' "$(date -u +%H:%M:%S)" "$name" >> "$log"
  # Not backgrounded into this shell's job table: the wrapper detaches so that killing a
  # repository's pipeline by name cannot reach this loop the way it reached xargs.
  setsid "$snapshot" "$name" >> "$log" 2>&1 &
  child=$!
  # THE POOL WAITS ON THE CHILD IT STARTED, AND ON NOTHING ELSE. It used to compare this
  # lane's whole count before and after the start, which is a different question with two
  # ways to answer it wrongly: `uv run` reaches an interpreter in seconds on a quiet box and
  # in minutes on a loaded one, and another repository finishing inside the window cancels
  # out the one that began. Both read as "I cannot see my work", and on 2026-11-13 the first
  # one stopped this lane for 77 minutes while socketio/socket.io, which it had declared
  # invisible, ran on to finish and write its verdict at 02:31.
  #
  # Two outcomes, both about this child: the mark appears, so the measurement started, or the
  # child exits, which is what a guard refusal does immediately and is why this cannot simply
  # sleep. There is no third answer to wait for and nothing to halt over. A start that is
  # merely slow is now just slow, and it is said once so a reader of the log can see it.
  visible="no"
  said_slow="no"
  while kill -0 "$child" 2>/dev/null; do
    [ -s "$mark" ] && { visible="yes"; break; }
    if [ "$said_slow" = "no" ] && [ $(( $(date +%s) - began )) -ge 600 ]; then
      printf '%s %s has not reached its measurement after 600s; load %s, still waiting on pid %s\n' \
        "$(date -u +%H:%M:%S)" "$name" "$(awk '{print $1}' /proc/loadavg)" "$child" >> "$log"
      said_slow="yes"
    fi
    sleep 2
  done
  # A wrapper that exited without ever writing its mark is a guard refusal, which is ordinary.
  [ "$visible" = "yes" ] || printf '%s %s did not start a measurement (refused by a guard)\n' \
    "$(date -u +%H:%M:%S)" "$name" >> "$log"
  # AND A RUN THAT EXECUTED AND DIED IN SECONDS IS THE HOST REFUSING, NOT A MEASUREMENT.
  # When /mnt/bigdisk filled on 2026-11-12 each run died in milliseconds creating its work
  # folder, nothing lived long enough for a gate to count, and the Python lane's pool walked
  # its whole list in seconds: one host condition cost 48 rows rather than one. No repository
  # clones and installs in half a minute, so a run that produced an `.incomplete` that fast
  # is the host, and the pass stops rather than spending the queue on it.
  if [ -f "$incomplete" ] && [ $(( $(date +%s) - began )) -lt 30 ]; then
    printf '%s HALTED: %s ran and produced no verdict in %ss, which is the host refusing '\
'rather than a measurement. Nothing more will start. Its output ends: %s\n' \
      "$(date -u +%H:%M:%S)" "$name" "$(( $(date +%s) - began ))" \
      "$(tail -2 "$incomplete" | tr '\n' ' ' | cut -c1-200)" >> "$log"
    exit 1
  fi
done < "$list"

# Wait for the last ones, by the same count the cap uses rather than by `wait`, since the
# children are detached.
while [ "$(mine)" -gt 0 ]; do sleep 20; done
printf '%s pool finished %s\n' "$(date -u +%H:%M:%S)" "$list" >> "$log"
