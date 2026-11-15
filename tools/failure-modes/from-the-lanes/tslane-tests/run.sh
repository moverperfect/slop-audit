#!/bin/bash
# What this lane's pool and its count have to get right, as a check that can be run in a
# minute. Every case here is a defect this lane survived, written as the thing that would
# have caught it.
#
# Usage: ~/tslane/tests/run.sh          (needs one free slot under the cap; takes ~90s)
set -u
cd ~/tslane || exit 1
pass=0
fail=0
ok()   { pass=$(( pass + 1 )); printf 'PASS  %s\n' "$1"; }
bad()  { fail=$(( fail + 1 )); printf 'FAIL  %s\n' "$1"; }
work=$(mktemp -d /tmp/tslane-tests.XXXXXX)
trap 'rm -rf "$work"' EXIT

# ---------------------------------------------------------------------------------------
# 1. A SHELL WHOSE SCRIPT IS REWRITTEN UNDER IT RUNS THE MIDDLE OF A WORD.
# This is the mechanism behind four lines in pool.log on 2026-11-12 and 2026-11-13:
# "line 69: ,: command not found", "line 68: he", "line 99: y", "line 86: epair". None of
# those is an edit anybody made; each is a running instance resuming at a byte offset into a
# file mkrunners.sh had refilled with different text. The second half shows that moving a
# file into place leaves the running instance alone, which is the fix.
cat > "$work/rewritten.sh" <<'EOF'
#!/bin/bash
sleep 2
echo "the original third line ran"
EOF
chmod +x "$work/rewritten.sh"
"$work/rewritten.sh" > "$work/rewritten.out" 2>&1 &
held=$!
sleep 0.4
cat > "$work/rewritten.sh" <<'EOF'
#!/bin/bash
# a replacement of a different length, so the offset the running shell holds lands inside a
# word of text it never parsed
echo "the replacement ran"
EOF
wait "$held"
if grep -q 'command not found' "$work/rewritten.out"; then
  ok "rewriting a script in place makes the running shell run a fragment ($(grep -o '[^ ]*: command not found' "$work/rewritten.out" | head -1))"
else
  bad "rewriting a script in place was expected to chop the running shell; it printed: $(cat "$work/rewritten.out")"
fi

cat > "$work/moved.sh" <<'EOF'
#!/bin/bash
sleep 2
echo "the original third line ran"
EOF
chmod +x "$work/moved.sh"
"$work/moved.sh" > "$work/moved.out" 2>&1 &
held=$!
sleep 0.4
cat > "$work/moved.new" <<'EOF'
#!/bin/bash
# a replacement of a different length again, moved into place rather than written over
echo "the replacement ran"
EOF
mv "$work/moved.new" "$work/moved.sh"
wait "$held"
if grep -qx 'the original third line ran' "$work/moved.out"; then
  ok "moving a replacement into place leaves the running shell on the version it started"
else
  bad "a move into place still disturbed the running shell: $(cat "$work/moved.out")"
fi

# ---------------------------------------------------------------------------------------
# 2. AND THE GENERATOR MOVES. The check above is about shells; this one is about mkrunners.sh,
# which is the program that rewrote the runner four times while instances of it were running.
# A generation must replace the file, which shows as a new inode, not refill the old one.
before=$(stat -c %i sweepfast.sh)
./mkrunners.sh ~/tslane > /dev/null
after=$(stat -c %i sweepfast.sh)
if [ "$before" != "$after" ]; then
  ok "mkrunners.sh replaced sweepfast.sh (inode $before -> $after) rather than rewriting it"
else
  bad "mkrunners.sh refilled sweepfast.sh in place (inode $after both times); a running instance would be chopped"
fi

# ---------------------------------------------------------------------------------------
# 3. THE COUNT SEES A MEASUREMENT THAT HAS NO INTERPRETER YET. uv resolves an environment
# before any python exists, and on 2026-11-13 that window was three minutes under a load of
# 523. A count that can only see pythons reads zero through it, which is what made the pool
# declare itself blind and stop for 77 minutes.
# `sleep 20; true` and not `sleep 20`, because bash execs a lone simple command and the
# process would then be `sleep`, whose command line no longer names the repository.
bash -c 'sleep 20; true' tests/pretend-repo > /dev/null 2>&1 &
pretend=$!
mkdir -p running
printf '%s %s\n' "$pretend" "tests/pretend-repo" > "running/tests__pretend-repo.pid"
counted=$(./mine.sh)
named=$(./running.sh | awk '$2 == "tests/pretend-repo"' | wc -l)
if [ "$counted" -ge 1 ] && [ "$named" -eq 1 ]; then
  ok "running.sh and mine.sh count a measurement that has written its mark and started no python (count $counted)"
else
  bad "a marked measurement with no python was not counted: mine.sh said $counted, running.sh named it $named times"
fi

# 4. AND IT FORGETS ONE WHOSE PROCESS IS GONE. A wrapper killed by SIGKILL never runs its
# trap, and pids are reused, so a mark is only as good as the process it names.
kill "$pretend" 2>/dev/null
wait "$pretend" 2>/dev/null
sleep 0.2
left=$(./running.sh | awk '$2 == "tests/pretend-repo"' | wc -l)
if [ "$left" -eq 0 ] && [ ! -e "running/tests__pretend-repo.pid" ]; then
  ok "running.sh dropped the mark of a dead run and removed the file"
else
  bad "a dead run is still counted ($left lines) or its file is still there"
fi

# ---------------------------------------------------------------------------------------
# 5. THE POOL SEES THE CHILD IT STARTED, EVEN WHEN THE CHILD IS SLOW AND ANOTHER
# MEASUREMENT ENDS IN THE SAME WINDOW. The old pool compared this lane's whole count before
# and after the start, so a slow uv and a repository finishing in the window both read as
# "I cannot see my work". This runner writes its mark after eight seconds and never starts a
# python at all; a pool that watches its own child reports the start, and one that watches
# the count halts.
cat > "$work/fake-slow.sh" <<'EOF'
#!/bin/bash
set -u
name="$1"
safe="${name//\//__}"
mark="$HOME/tslane/running/$safe.pid"
mkdir -p "$HOME/tslane/running"
sleep 8
printf '%s %s\n' "$$" "$name" > "$mark.partial.$$"
mv "$mark.partial.$$" "$mark"
trap 'rm -f "$mark"' EXIT
sleep 4
EOF
cp "$work/fake-slow.sh" ~/tslane/fake-slow.sh
chmod +x ~/tslane/fake-slow.sh
echo "tests/slow-child" > "$work/slow.list"
POOL_LOG="$work/slow.log" timeout 120 ./pool.sh "$work/slow.list" fake-slow.sh
status=$?
rm -f ~/tslane/fake-slow.sh
if [ "$status" -eq 0 ] \
   && grep -q 'starting tests/slow-child' "$work/slow.log" \
   && ! grep -q 'did not start a measurement' "$work/slow.log" \
   && ! grep -q 'HALTED' "$work/slow.log"; then
  ok "the pool counted a slow start as started and finished its list (exit $status)"
else
  bad "the pool misread a slow start (exit $status): $(tr '\n' '|' < "$work/slow.log")"
fi

# 6. AND A CHILD THAT NEVER STARTS A MEASUREMENT IS A GUARD REFUSAL, WHICH IS ORDINARY.
cat > ~/tslane/fake-refuse.sh <<'EOF'
#!/bin/bash
echo "$1 refused by a test guard" >&2
exit 0
EOF
chmod +x ~/tslane/fake-refuse.sh
echo "tests/refused" > "$work/refuse.list"
POOL_LOG="$work/refuse.log" timeout 60 ./pool.sh "$work/refuse.list" fake-refuse.sh
status=$?
rm -f ~/tslane/fake-refuse.sh
if [ "$status" -eq 0 ] && grep -q 'tests/refused did not start a measurement (refused by a guard)' "$work/refuse.log"; then
  ok "the pool reported a guard refusal and carried on"
else
  bad "a guard refusal was not reported (exit $status): $(tr '\n' '|' < "$work/refuse.log")"
fi

# 7. AND A RUN THAT DIES IN MILLISECONDS IS THE HOST REFUSING. A full /mnt/bigdisk killed 48
# of the Python lane's runs in seconds on 2026-11-12, each death reading as a repository
# finished. The pool stops on the first one.
cat > ~/tslane/fake-dies.sh <<'EOF'
#!/bin/bash
safe="${1//\//__}"
printf 'Traceback (most recent call last):\nFileNotFoundError\n' \
  > "$HOME/tslane/fastlogs/$safe.log.incomplete"
exit 1
EOF
chmod +x ~/tslane/fake-dies.sh
printf 'tests/dies-fast\ntests/never-reached\n' > "$work/dies.list"
POOL_LOG="$work/dies.log" timeout 60 ./pool.sh "$work/dies.list" fake-dies.sh
status=$?
rm -f ~/tslane/fake-dies.sh ~/tslane/fastlogs/tests__dies-fast.log.incomplete
if [ "$status" -eq 1 ] \
   && grep -q 'HALTED: tests/dies-fast ran and produced no verdict' "$work/dies.log" \
   && ! grep -q 'starting tests/never-reached' "$work/dies.log"; then
  ok "the pool halted on a run that died in milliseconds and did not spend the next entry"
else
  bad "the pool did not halt on a run that died at once (exit $status): $(tr '\n' '|' < "$work/dies.log")"
fi

# ---------------------------------------------------------------------------------------
# 8. THE GENERATOR REFUSES A TEMPLATE IT WOULD EXECUTE. The runner template is a heredoc with
# an unquoted delimiter, so a backtick in it is a command: a sentence quoting uv run with
# backticks ran uv, printed "uv: command not found", and left the comment reading "see ".
cp mkrunners.sh "$work/mkrunners-with-a-backtick.sh"
python3 - "$work/mkrunners-with-a-backtick.sh" <<'PY'
import sys, pathlib
p = pathlib.Path(sys.argv[1]); s = p.read_text()
marker = "# Run one repository through $runner and record its verdict. \\$1 = owner/repo"
assert marker in s, "the template's first comment moved; this test needs updating"
p.write_text(s.replace(marker, marker + "\n# see `uv run`", 1))
PY
chmod +x "$work/mkrunners-with-a-backtick.sh"
if "$work/mkrunners-with-a-backtick.sh" "$work" > "$work/gen.out" 2>&1; then
  bad "the generator accepted a template holding a backtick, which it would have run"
else
  ok "the generator refused a template holding a backtick ($(head -1 "$work/gen.out"))"
fi

printf '\n%s passed, %s failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
