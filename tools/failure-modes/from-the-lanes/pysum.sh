#!/bin/bash
# One line per repository: name, verdict, installed, L1.19, L1.20, and whether one of OUR OWN
# limits ended the run.
#
# The last column is the one that decides what gets queued again. A row marked OURS exists
# because a budget we chose ran out, so it is not an answer about that repository and the
# repository is still owed a reading: a limit this harness picked must never become a
# repository's permanent verdict. keras-team/keras is the case that found it here, where an
# install that had worked was recorded as `installed: false` because the import check that
# followed ran out of its 120 seconds.
#
# usage: pysum.sh <logdir> [<logdir> ...]
for d in "$@"; do
  for f in "$d"/*.log; do
    [ -f "$f" ] || continue
    n=$(basename "$f" .log)
    # The queue's own log is not a repository. Listed as one, it read as a row with no verdict
    # and would have gone into a requeue list as a name nobody can clone.
    [ "$n" = "queue" ] && continue
    v=$(grep -o 'VERDICT: .*' "$f" | head -1 | sed 's/VERDICT: //')
    inst=$(grep -o 'installed: [A-Za-z]*' "$f" | head -1 | sed 's/installed: //')
    l19=$(grep -o 'l1_19_pct *[^ ]*' "$f" | head -1 | awk '{print $2}')
    l20=$(grep -o 'l1_20_passing_runs *[^ ]*' "$f" | head -1 | awk '{print $2}')
    # Read from what the harness recorded about itself, not from the project's output: a
    # suite that prints "timed out" is not our stopwatch. runone prints OUR LIMIT lines and a
    # WE STOPPED IT verdict when install_dependencies' own field says a limit of ours fired.
    ours=""
    grep -q 'OUR LIMIT:' "$f" && ours="OURS-RAN-OUT"
    printf '%-42s %-12s inst=%-6s l19=%-7s l20=%-6s %s\n' \
      "$n" "${v:-running}" "${inst:--}" "${l19:--}" "${l20:--}" "$ours"
  done
done
