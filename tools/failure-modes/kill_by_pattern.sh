#!/bin/bash
# Kill the processes a pattern selects, and never the shell doing the killing.
#
# WHY THIS EXISTS. Three lanes have now killed their own shell with a pattern select. A
# disk watcher on 2026-11-12 selected with `pgrep -f bazel` while its own command line
# carried the word bazel. A probe killer on 2026-11-13 selected with `pgrep -f
# jupiter_engine` from a shell whose command line carried that word. Both printed every
# command line as they killed, which is the house rule, and the rule did not save either of
# them: printing tells you afterwards what you did, and the selector is what decides.
#
# So the selector excludes, by construction, this script, the shell that called it, and
# every ancestor of that shell up to init. Those are the processes that carry the pattern
# because they were asked about it, and they are the ones a pattern select can never mean.
#
# It also refuses to signal a process this user does not own, and prints what it is about
# to kill before it kills it, one line each. A kill that reports "killed 0" because every
# signal was refused on permissions is the shape that let an attempt to kill systemd's
# daemons on 2026-11-13 read as a clean no-op.
#
# Usage:
#   kill_by_pattern.sh <extended-regex>            list what matches, kill nothing
#   kill_by_pattern.sh <extended-regex> --kill     kill what matches
#   kill_by_pattern.sh <extended-regex> --kill -9  kill with SIGKILL
set -u

pattern="${1:-}"
if [ -z "$pattern" ]; then
  echo "usage: $(basename "$0") <extended-regex> [--kill] [-9]" >&2
  exit 2
fi
do_kill="no"
signal="-TERM"
for arg in "${@:2}"; do
  case "$arg" in
    --kill) do_kill="yes" ;;
    -9|-KILL|-SIGKILL) signal="-KILL" ;;
    *) echo "unknown argument: $arg" >&2; exit 2 ;;
  esac
done

me="$$"
mine="$(basename "$0")"

# Every ancestor of this script, up to init. `ps -o ppid=` is asked one pid at a time
# rather than listing the table, so no option can override the selection the way `-e`
# overrode `-C` on 2026-11-13 and turned a list of dotnet processes into a list of init's
# children, including systemd's daemons.
ancestors=""
walk="$me"
while [ -n "$walk" ] && [ "$walk" != "1" ] && [ "$walk" != "0" ]; do
  ancestors="$ancestors $walk"
  walk="$(ps -o ppid= -p "$walk" 2>/dev/null | tr -d ' ')"
done

# EVERY NAME IN HERE IS LOCAL, and that is the point rather than tidiness. This function
# first iterated with a variable named `pid`, which is the name the loop below reads each
# process into, and a shell function shares the caller's scope. So every call left the
# loop's `pid` holding the last ancestor in the chain, which on this box is sshd at 639.
# The script then printed the target's command line beside sshd's number and sent its
# signal to sshd, where the kill was refused on permissions and read as "killed 0". That is
# the same failure as the `ps -e` that overrode `-C` on 2026-11-13: the mechanism ran, the
# thing it ran on was not the thing the message named.
excluded() {
  local candidate="$1"
  local ancestor
  for ancestor in $ancestors; do
    [ "$candidate" = "$ancestor" ] && return 0
  done
  return 1
}

found=0
killed=0
refused=0
while read -r pid rest; do
  [ -z "$pid" ] && continue
  if excluded "$pid"; then
    echo "SKIP  $pid  (this script or an ancestor of it)  $rest"
    continue
  fi
  case "$rest" in
    *"$mine"*) echo "SKIP  $pid  (another run of $mine)  $rest"; continue ;;
  esac
  found=$((found + 1))
  echo "MATCH $pid  $rest"
  if [ "$do_kill" = "yes" ]; then
    if kill "$signal" "$pid" 2>/dev/null; then
      killed=$((killed + 1))
    else
      refused=$((refused + 1))
      echo "      REFUSED: this user cannot signal $pid. It is somebody else's process."
    fi
  fi
done < <(pgrep -af "$pattern" 2>/dev/null)

echo "matched $found"
if [ "$do_kill" = "yes" ]; then
  echo "killed $killed, refused $refused"
  # A run where every signal was refused killed nothing and must not read as success.
  [ "$found" -gt 0 ] && [ "$killed" -eq 0 ] && exit 1
fi
exit 0
