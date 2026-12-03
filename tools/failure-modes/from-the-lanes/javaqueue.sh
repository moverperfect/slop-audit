#!/bin/bash
# Work the Java repositories that are still owed a reading, N at a time.
#
# IT COMPUTES ITS OWN LIST. The argument is the whole manifest of the lane, and
# javaremaining.py decides which of those are still owed by reading the logs. The list used to
# be built by hand with "a VERDICT appears, so it is done", and that let a limit of ours close
# a repository out: NationalSecurityAgency/ghidra was killed at the 900-second install budget,
# recorded DID NOT RUN, and only a person reading the log kept it queued. A limit this harness
# chose is never a reading about the project, so it can never be this queue answer either.
#
# A LOOP AND NOT `xargs -P`, BECAUSE XARGS ABORTS ITS WHOLE RUN WHEN ONE CHILD DIES BY A
# SIGNAL. The TypeScript lane proved it on this host on 2026-11-12: a four-entry list whose
# second child SIGTERMs itself prints "xargs: terminated by signal 15", exits 125, and entries
# three and four never run. That lane lost 74 minutes to it, after a kill aimed at one
# repository matched the wrapper xargs had started. This lane kills analyzer processes by PID
# all day, by instruction, and any one of them can be a child of the pool. In a loop a killed
# child costs one entry and the next one starts.
#
# IT HOLDS NO LOAD GATE OF ITS OWN. runone.py calls run_panel.wait_for_room before each
# repository, which reads the one-minute average against PANEL_LOAD_CEILING, so every stream
# obeys the rule and not only this wrapper.
#
# The two variables a repair pass sets: the panel of record leaves both unset and gets the
# published five randomized runs at a ceiling of 48. A repair pass asks only whether a suite
# executes, so one run answers it, and determinism_band withholds the band below five so the
# cheap reading cannot be mistaken for a measurement. With the runs down to one a
# timing-sensitive failure costs a diagnosis rather than a number, so the ceiling can sit
# higher.
#
#   ./javaqueue.sh 2 javarepos.txt
set -u

# IT NEVER RUNS FROM THIS FILE. A running bash reads its script from disk as it goes, so an
# edit to this file while a pool is running makes bash carry on at the same byte offset in the
# new text. That restarted a pool over a stale list on 2026-11-12, and an hour later, adding
# four lines of comment to this very file while a pool waited on it moved the tail of the loop
# out from under the running shell. Twice in one day is the shape being wrong rather than the
# hand being careless, so the pool copies itself and re-execs the copy, which no edit reaches.
if [ "${JAVAQUEUE_COPY:-}" != "yes" ]; then
  copy=$(mktemp /tmp/javaqueue-pool.XXXXXX.sh)
  cat "$0" > "$copy"
  chmod +x "$copy"
  exec env JAVAQUEUE_COPY=yes bash "$copy" "$@"
fi

export PATH="$HOME/.local/bin:$PATH"
export PANEL_SEEDS="${PANEL_SEEDS:-1}"
export PANEL_LOAD_CEILING="${PANEL_LOAD_CEILING:-72}"
slots=${1:?how many at once}
manifest=${2:?the lane s whole manifest, one owner/repo per line}
mkdir -p "$HOME/javalogs/q"
pool="$HOME/javalogs/pool.log"

# The cap is on THIS LANE and not on this pool, read from the processes actually driving a
# measurement rather than from this shell children. A run of mine started by hand holds a slot
# too, which is the point. The pattern names the real interpreter, because the `uv run`
# wrapper and every `bash -c` around it carry the same words and would each be counted.
#
# ONE VARIABLE FOR THE COMMAND AND THE PATTERN. They were written separately and drifted the
# moment the command grew a path: the pattern wanted a bare `runone.py` and the command said
# `$HOME/runone.py`, so the count never rose. A pattern is not a contract, so there is one
# name here and the loop runs from the home folder to match it.
cd "$HOME" || exit 1
runner="runone.py"
# `[^ ]*` before the name, so a run started with a path counts too. Without it the cap
# saw only the children this pool had started: at 19:46 it started three while two
# older runs it could not see were already measuring.
mine() { pgrep -cf "python3[^ ]* [^ ]*$runner Java" || true; }

owed=$(mktemp)
# AND IF IT REFUSES, THE POOL STOPS. javaremaining.py exits non-zero when it cannot read the
# process list, because an owed list built blind can start a second run of a repository that
# is already being measured. Without this check that refusal arrives as an empty list, which
# reads as "nothing is owed" and is the same silence one step along.
if ! uv run python "$HOME/javaremaining.py" "$manifest" > "$owed"; then
  printf "%s STOPPING: javaremaining.py refused, so there is no owed list\n" \
    "$(date -u +%H:%M:%S)" | tee -a "$pool"
  exit 1
fi
grep -v "^[[:space:]]*#" "$owed" | grep -v "^[[:space:]]*$" > "$owed.list"
printf "%s pool started over %s owed of %s in the manifest, %s at a time, seeds=%s ceiling=%s\n" \
  "$(date -u +%H:%M:%S)" "$(wc -l < "$owed.list")" "$(grep -vc "^#" "$manifest")" \
  "$slots" "$PANEL_SEEDS" "$PANEL_LOAD_CEILING" | tee -a "$pool"

while read -r name; do
  [ -n "$name" ] || continue
  while [ "$(mine)" -ge "$slots" ]; do sleep 20; done
  before=$(mine)
  printf "%s starting %s\n" "$(date -u +%H:%M:%S)" "$name" | tee -a "$pool"
  log="$HOME/javalogs/q/$(echo "$name" | tr / _).log"
  # APPENDED, NEVER TRUNCATED. A `>` empties the file the instant the new run starts, so
  # starting a repository and then killing it destroyed the answer the previous attempt had
  # produced, and javaremaining.py reads these logs to decide what is still owed: a killed
  # retry could turn a repository the project itself had answered back into one that has
  # never been measured. The TypeScript lane hit this from the other side on 2026-11-12 and
  # answered it by writing a .partial and moving it over only on a verdict. Appending suits
  # this lane instead, because javaremaining.py already splits a log into one section per
  # attempt and keeps the best state across them, so history costs a few kilobytes and a
  # killed attempt cannot erase a reading.
  # Detached on purpose: killing one repository pipeline by name must not be able to reach
  # this loop the way such a kill reached xargs. I proved that risk on myself within ten
  # minutes of writing this, cleaning up a throwaway test: I ran kill over `pgrep -f
  # faketest`, the pattern matched the shell running it, and I killed my own session. A
  # pattern cannot tell a target from its hunter, and under the old pool that kill would have
  # taken the whole queue with it.
  setsid uv run python "$runner" Java "$name" >> "$log" 2>&1 &
  child=$!
  # A STARTED CHILD IS NOT A COUNTABLE ONE FOR SEVERAL SECONDS, because `uv run` resolves the
  # project before any python appears. The TypeScript lane started four repositories inside
  # two seconds under a cap of two that way, so each start waits until it can be seen, or
  # until the child exits, which is what a refusal does at once and is why this cannot sleep.
  waited=$(date +%s)
  while kill -0 "$child" 2>/dev/null && [ "$(mine)" -le "$before" ]; do
    [ $(( $(date +%s) - waited )) -ge 90 ] && break
    sleep 2
  done
  # A CAP IS WORTHLESS IF THE POOL CANNOT SEE ITS OWN WORK, so a child that is alive and still
  # invisible after 90 seconds stops the pool. On 2026-11-12 this loop started all 52 owed
  # repositories at 90-second intervals for exactly that reason: the count never rose, every
  # wait timed out, and a cap of two let 41 measurements run at once on a 24-core box shared
  # with three other lanes, for three hours. The loop carrying on was the whole of the damage,
  # and this is the guard that makes the next disagreement cost one repository.
  if kill -0 "$child" 2>/dev/null && [ "$(mine)" -le "$before" ]; then
    printf "%s STOPPING: started %s and cannot see it, so the cap of %s cannot hold\n" \
      "$(date -u +%H:%M:%S)" "$name" "$slots" | tee -a "$pool"
    exit 1
  fi
done < "$owed.list"

# Wait for the last ones by the same count the cap uses, since the children are detached and
# `wait` cannot see them.
while [ "$(mine)" -gt 0 ]; do sleep 20; done
printf "%s pool finished %s\n" "$(date -u +%H:%M:%S)" "$manifest" | tee -a "$pool"
rm -f "$owed" "$owed.list"
