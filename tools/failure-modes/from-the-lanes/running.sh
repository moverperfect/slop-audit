#!/bin/bash
# Which measurements of this lane are running right now: one line per run, "<pid> <owner/repo>".
# The one owner of that question. mine.sh counts these lines and status.sh reads these names.
#
# A POOL THAT ASKS A PATTERN CANNOT SEE ITS OWN WORK. pool.sh started socketio/socket.io at
# 01:40:57 on 2026-11-13, asked `pgrep -af 'run(one|fast)\.py TypeScript'` whether the lane's
# count had risen, got the same number for 120 seconds, and halted the pass. The measurement
# was running the whole time: the box was at load 523, `uv run` took longer than two minutes
# to reach an interpreter, and socket.io went on to finish at 02:31 and write its verdict. The
# pool started one process and then asked a different question about the whole process table,
# so a slow start and a wrong pattern looked identical and neither could be told from a run
# that had finished. Nothing else started for 77 minutes.
#
# SO A RUN NOW SAYS WHO IT IS. The wrapper that starts a measurement writes
# tslane/running/<owner__repo>.pid holding its own pid and the repository's name, and removes
# it when it exits. That file is written by the process that starts the measurement, so it
# cannot drift from the command the way a regex over the process table drifted in the Java
# lane: its cap of two held while 41 measurements ran for three hours on 2026-11-12, because
# its pattern required `runone.py` to follow a space and its runner came to be invoked by
# absolute path.
#
# THE PATTERN STAYS AS A NET, not as the owner. A measurement started by hand as
# `uv run python runfast.py TypeScript foo/bar`, with no wrapper, writes no file, and the cap
# has to count it: it holds a slot whether or not it told anybody. Both sources are read and
# the lines are deduplicated on the session id, which is the same number for a wrapper and the
# python it started because the pool starts each wrapper with setsid. A measurement counted
# twice holds the pool back for a while; one counted zero times is the load that makes L1.20
# record our own contention as the project's flakiness.
#
# AND A PID IS NOT A PROMISE. A wrapper killed by SIGKILL never runs its trap, so its file
# outlives it, and pids are reused. So a file counts only while a live process of that pid
# still names that repository on its command line; otherwise the file is stale and removed
# here, by the reader, rather than left for somebody to notice.
set -u
reg="$HOME/tslane/running"
mkdir -p "$reg" 2>/dev/null || true

{
  for f in "$reg"/*.pid; do
    [ -e "$f" ] || continue
    pid=""; name=""
    read -r pid name < "$f" || true
    if [ -n "$pid" ] && [ -n "$name" ] && [ -r "/proc/$pid/cmdline" ] \
       && tr -d '\0' < "/proc/$pid/cmdline" 2>/dev/null | grep -qF -- "$name"; then
      printf '%s %s\n' "$pid" "$name"
    else
      rm -f "$f"
    fi
  done

  # The EXECUTABLE must be a python, read as the second field of pgrep's output, not the
  # pattern appearing anywhere in the line. Matching anywhere counted an ssh command that
  # merely quoted an interpreter path and reported four runs where two were going. The
  # repository is the last field of the runner's command line.
  pgrep -af 'run(one|fast)\.py TypeScript' 2>/dev/null \
    | awk '$2 ~ /python[0-9.]*$/ {print $1, $NF}' \
    | while read -r pid name; do
        sid=$(ps -o sid= -p "$pid" 2>/dev/null | tr -dc '0-9')
        [ -n "$sid" ] && printf '%s %s\n' "$sid" "$name"
      done
} | sort -u -k1,1
