#!/bin/bash
# LIST what the panel has left behind. It kills nothing, and that is the design.
#
# The first version of this killed what it found, on three conditions: parent is init, work is
# inside the panel's work root, older than thirty minutes. A dry run on 2026-11-12 showed why
# that was wrong. The lanes detach their own measurements with nohup ON PURPOSE, so a live
# measurement also has init as its parent: the run this would have killed first was the
# unbounded TTS measurement the Python lane was waiting on, 2.4 hours in, and ghidra's suite was
# legitimately allowed six. Age cannot separate them either. Only the lane that started a run
# knows whether it is wanted, so this reports and a person or a lane decides.
#
# What it is for is the real residue, which was substantial the day it was written: twenty
# Radarr test processes seventeen hours old from a measurement long finished, a Gradle daemon at
# ten and a half hours, torch shared-memory managers from an abandoned box, and `tail -f`
# watchers on logs nobody was reading. The driver sweeps its own groups on the way out, however
# it leaves, but it cannot sweep when it is the thing that was killed, and the lanes kill
# drivers all day by design.
set -u
ROOT=/mnt/bigdisk/tmp
echo "Processes whose parent is gone and whose work is inside $ROOT."
echo "Nothing here is killed. A lane's own detached measurement looks exactly like residue,"
echo "so check with the lane before stopping anything, and kill by pid rather than by pattern."
echo
ps -eo pid=,ppid=,etimes=,args= | awk '$2 == 1 {print $1, $3, substr($0, index($0, $4))}' |
    while read -r pid etimes args; do
        cwd=$(readlink "/proc/$pid/cwd" 2>/dev/null || echo "")
        case "$args$cwd" in
            *"$ROOT"*) printf '%8s  %6sh  %s\n' "$pid" "$((etimes / 3600))" "${args:0:95}" ;;
        esac
    done | sort -k2 -rn
