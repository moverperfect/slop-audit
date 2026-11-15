#!/bin/bash
# Write sweep.sh and sweepfast.sh, which differ only in the runner, the budget and where
# they log. Generated rather than hand-edited, because the last two hand-made copies each
# drifted from the other.
set -eu
out="${1:?name the directory to write into}"

# A BACKTICK INSIDE THE TEMPLATE IS A COMMAND, NOT A QUOTATION MARK. The template below is a
# heredoc whose delimiter is unquoted, because the parameters of each runner are substituted
# into it, and that substitution reaches every backtick in it as well. A sentence written
# "see `uv run`" therefore ran uv, printed "uv: command not found", and left the generated
# comment reading "see ". That is the generator emitting text nobody wrote, which is the
# failure this file already carries a check for in its runner line. Comments in this file's
# OWN body are not expanded, so the check is on the template alone.
if awk '/<<RUNNER$/ {inside = 1; next} /^RUNNER$/ {inside = 0} inside' "$0" | grep -q '`'; then
  echo "REFUSING: the template between <<RUNNER and RUNNER holds a backtick, which the" >&2
  echo "unquoted heredoc would run. Write the sentence without one." >&2
  awk '/<<RUNNER$/ {inside = 1; next} /^RUNNER$/ {inside = 0} inside' "$0" | grep -n '`' >&2
  exit 1
fi

# The last field says whether a row this pass stopped is owed a LARGER budget than this
# pass has. The repair pass has one; the measurement pass is the largest there is.
# The last field is the SUITE bound this pass gives one run of a suite, which is not the
# wrapper budget beside it: the wrapper has to cover a clone, an install and that suite. An
# empty field leaves the bound to the driver, which is what the panel of record does.
for pair in "sweep:runone.py:21600:logs:done.txt:the measurement:no:" \
            "sweepfast:runfast.py:10800:fastlogs:donefast.txt:this repair:yes:3600"; do
  IFS=: read -r base runner budget dir donefile which owed bound <<<"$pair"
  suite_env=""
  [ -n "$bound" ] && suite_env="export PANEL_SUITE_TIMEOUT=$bound"
  # WRITTEN BESIDE AND MOVED INTO PLACE, NOT REWRITTEN WHERE IT LIES. `cat > sweepfast.sh`
  # truncates and refills the same inode, and a running shell reads its own script from that
  # inode by byte offset. Four instances were running when this file last regenerated them,
  # and each resumed at an offset into different text:
  #
  #   ./sweepfast.sh: line 69: ,: command not found      20:34
  #   ./sweepfast.sh: line 68: he: command not found      21:05
  #   ./sweepfast.sh: line 99: y: command not found       23:51
  #   ./sweepfast.sh: line 86: epair: command not found   23:51
  #
  # `,`, `he`, `y` and `epair` are the middles of words; no edit writes those, and `bash -n`
  # passed on the file every time. A move within one directory replaces the name and leaves
  # the old inode alone, so an instance in flight finishes reading the version it started
  # with. pool.sh holds the other half of the rule and runs a copy named by its digest.
  draft="$out/$base.sh.partial.$$"
  cat > "$draft" <<RUNNER
#!/bin/bash
# Run one repository through $runner and record its verdict. \$1 = owner/repo
set -u
export PATH="\$HOME/.local/bin:\$PATH"
$suite_env
name="\$1"
safe="\${name//\\//__}"
log="\$HOME/tslane/$dir/\$safe.log"
stamp="\$HOME/tslane/$dir/\$safe.instrument"
mark="\$HOME/tslane/running/\$safe.pid"
cd "\$HOME" || exit 1

# WHICH INSTRUMENT PRODUCED AN ANSWER, so a fixed harness does not inherit a wrong verdict.
#
# ASKED OF THE DRIVER, never computed here. run_panel.write_manifest hashes every analyzer
# module and the driver itself, and it is what stamps the panel's own results. This script
# computed its own for an hour and got a7afccef8bba906c where the driver said
# 17063914270cb896, because it hashed the file digests rather than the name-and-digest pairs
# the driver hashes. Two digests that disagree about what the instrument is are worse than
# none, because each of the three lanes using this would invalidate a different set of
# answers. See tslane/instrument.py.
instrument() {
  uv run python "\$HOME/tslane/instrument.py" 2>/dev/null
}

# A VOLUME WITH NO ROOM TURNS EVERY REPOSITORY INTO A FALSE FAILURE. /mnt/bigdisk filled to
# 0 bytes free at about 23:20 on 2026-11-12 and the next eight repositories each died in
# under a second with FileNotFoundError creating their own work folder - directus,
# cherry-studio, tabby, cypress, marktext, mermaid, socket.io and nestjs - which is a full
# disk wearing eight repositories' names. The Python lane lost 48 rows to the same minute.
# The driver has free_bytes() and a cache barrier for the sweep; the per-repository runner
# had nothing. A clone and an install need room measured in gigabytes, and this lane holds
# three of the largest checkouts on the volume - remotion 9.4 GB, chrome-devtools-mcp 9.2,
# twenty 7.9 - so 20 is the floor for one of them.
floor=\$(uv run python "\$HOME/tslane/headroom.py" 2>/dev/null)
room=\$(df --output=avail -B1 /mnt/bigdisk 2>/dev/null | tail -1 | tr -dc '0-9')
if [ -z "\$floor" ] || [ -z "\$room" ]; then
  echo "\$name not started: could not read the free space or the driver's floor" >&2
  exit 0
fi
if [ "\$room" -lt "\$floor" ]; then
  echo "\$name not started: /mnt/bigdisk has \$(( room / 1024 / 1024 / 1024 ))G free and the driver's floor is \$(( floor / 1024 / 1024 / 1024 ))G" >&2
  exit 0
fi

# THREE REASONS NOT TO START, all checked before anything is cloned.
#
# ALREADY RUNNING. A queue list is built from what is unmeasured, and a repository in flight
# is unmeasured, so a list built while two runs were going started one of them a second
# time: Fission-AI/OpenSpec ran twice at once on 2026-11-12, two clones of one repository
# competing for the same cores under a cap meant to stop exactly that.
#
# ASKED OF running.sh, which is the one place that answers what is running. This guard used
# to carry its own copy of the pattern over the process table, and a pattern that each of
# four callers spells for itself is four chances to drift: the Java lane's cap of two held
# while 41 measurements ran, because its runner came to be invoked by absolute path and its
# pattern required a space. running.sh reads what each wrapper wrote about itself AND the
# process table, so it also sees a run in the minutes that uv run spends before any
# interpreter exists, which the pattern could not see at all.
if "\$HOME/tslane/running.sh" | awk -v n="\$name" '\$2 == n { seen = 1 } END { exit !seen }'; then
  echo "\$name is already running; not starting a second copy" >&2
  exit 0
fi

verdict=""
[ -f "\$log" ] && verdict=\$(grep -o 'VERDICT: .*' "\$log" | tail -1 | sed 's/VERDICT: //')

# ALREADY ANSWERED. The log is opened for writing, so restarting a repository destroys the
# verdict it had produced: abhigyanpatwari/GitNexus finished, a resumed queue started it
# again, and its result was gone. Skipping an answered repository is also what makes the
# queue resumable, which is worth more than the duplicate it prevents.
#
# A STALE DIGEST IS NOT A REASON TO RUN ONE AGAIN. It was, for an hour, and that is a
# treadmill: the authoritative panel is one serial run of all 300 on a quiet host, so every
# row is re-measured there anyway and a row re-measured now goes stale at the next fix. The
# C# lane put all 33 of its rows back in its queue before the rule was written down. Adam's
# rule is the general form: it does not matter which version we test as long as we record
# it, and that covers our own analyzer as much as a repository's commit. So the digest is
# recorded beside every answer, below, and decides nothing.
#
# A LIMIT OF OURS IS STILL NOT AN ANSWER. runone.py prints WE STOPPED IT when one of our
# budgets ran out, which is a sentence about this harness and not about the repository, so
# such a row has produced no reading and the slots go to rows like it.
if [ -n "\$verdict" ] && [ "\$verdict" != "WE STOPPED IT" ]; then
  echo "\$name already answered '\$verdict' from $which pass; not re-measuring" >&2
  exit 0
fi

# AND A BUDGET OF OURS CANNOT BE BEATEN BY THE SAME BUDGET. A row that read WE STOPPED IT
# here was killed by THIS pass's own suite timeout, so running it again in this pass spends
# the same minutes to reach the same sentence: keep.sh would retry
# abhigyanpatwari/GitNexus on every pass forever, which it recorded at 20:34 on 2026-11-12
# after the repair pass's 600 seconds ran out. The row still owes a reading, and the pass
# that can give it one is the measurement pass at 3600 seconds, so the name goes on a list
# for that pass rather than back into this one's queue. The measurement pass keeps the
# exception, because its budget is the largest this harness has.
#
# THE TWO BUDGETS ARE COMPARED, not assumed equal. This guard was written when this pass
# always had 600 seconds, and it is now given the published hour, so a row stopped by the
# smaller one is owed a run HERE rather than deferred for ever. Each run records the bound it
# had; a log with no record predates the recording, and an unknown earlier budget cannot be
# shown to be at least this one, so that row runs once more and carries its bound afterwards.
recorded=\$(grep -o 'OUR SUITE BOUND: [0-9]*' "\$log" 2>/dev/null | tail -1 | tr -dc '0-9')
if [ "\$verdict" = "WE STOPPED IT" ] && [ "$owed" = "yes" ] \\
     && [ -n "\$recorded" ] && [ "\$recorded" -ge "\${PANEL_SUITE_TIMEOUT:-0}" ]; then
  owed_list="\$HOME/tslane/owed_measurement.txt"
  grep -qxF "\$name" "\$owed_list" 2>/dev/null || echo "\$name" >> "\$owed_list"
  echo "\$name was stopped by this pass's own budget; owed the measurement pass, not another repair run" >&2
  exit 0
fi

# AND NOW IT SAYS SO ITSELF, before the measurement starts rather than after an interpreter
# appears. The pool used to decide whether its own child had started by watching this lane's
# whole count rise, which it cannot do while uv run is resolving an environment: on
# 2026-11-13 it waited 120 seconds for socketio/socket.io under a load of 523, declared
# itself blind, and stopped the pass for 77 minutes while that measurement ran on and
# finished. This file is the answer to "did my measurement start", it is written by the
# process that starts it, and it is what the cap counts. The trap removes it on every exit,
# including the suite timeout; running.sh removes one whose process is gone.
mkdir -p "\$HOME/tslane/running"
printf '%s %s\n' "\$\$" "\$name" > "\$mark.partial.\$\$"
mv "\$mark.partial.\$\$" "\$mark"
trap 'rm -f "\$mark"' EXIT

# WRITTEN ASIDE AND MOVED INTO PLACE, so an interrupted run cannot destroy the answer the
# last one produced. A shell redirection truncates the log the instant the run starts, and
# KeygraphHQ/shannon lost its recorded verdict twice on 2026-11-12 to a run that was started
# and then killed. The guard above stops a queue from overwriting an answer; it cannot stop
# a kill, and only an atomic write can. A move within one directory is atomic on this
# filesystem, so a reader sees either the old answer or the new one.
partial="\$log.partial"
timeout $budget uv run python $runner TypeScript "\$name" > "\$partial" 2>&1
status=\$?
# Only a run that produced a verdict replaces the answer. A run killed before it printed one
# leaves the previous log where it was, which is the whole point of writing aside.
if grep -q 'VERDICT: ' "\$partial"; then
  mv "\$partial" "\$log"
  instrument > "\$stamp"
else
  echo "\$name produced no verdict; the previous answer is left where it was" >&2
  mv "\$partial" "\$log.incomplete"
fi
echo "\$status \$name" >> "\$HOME/tslane/$donefile"
RUNNER
  bash -n "$draft"
  # AND THE COMMAND LINE IS CHECKED, not only the syntax. `bash -n` parses a script whose
  # runner line has been mangled by this generator's own quoting and says nothing: an
  # intermediate version of this file shipped `.py` as a command, three repositories were
  # taken off the queue and produced no verdict, and the logs read "command not found" where
  # a reader was looking for a measurement. A generator whose output is never run is a
  # generator that can emit anything.
  expected="timeout $budget uv run python $runner TypeScript"
  if ! grep -qF "$expected" "$draft"; then
    echo "REFUSING $out/$base.sh: its runner line is not '$expected'" >&2
    grep -n 'timeout .* uv run' "$draft" >&2 || true
    rm -f "$draft"
    exit 1
  fi
  chmod +x "$draft"
  mv "$draft" "$out/$base.sh"
  echo "wrote, parsed and checked the runner line of $out/$base.sh"
done
