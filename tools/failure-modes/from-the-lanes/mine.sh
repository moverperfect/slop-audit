#!/bin/bash
# How many of this lane's measurements are running. One line of arithmetic over running.sh,
# which is the one place that answers what is running.
#
# THE PATTERN AND THE COMMAND MUST NOT BE ABLE TO DRIFT APART. The Java lane's pool held a
# cap of two by counting with a pattern that stopped matching the command it started, so the
# count never rose and the loop started 41 measurements at once for three hours on
# 2026-11-12, taking the box to load 125. The trigger was ordinary: its runner came to be
# invoked by absolute path. This lane's own pattern had the same hole, requiring
# `runone.py` to follow a space, which `/home/debian/runone.py` does not.
#
# Five callers read the count or the names - pool.sh, launch.sh, sweep.sh, sweepfast.sh and
# status.sh - and status.sh carried a fifth copy of the regex that differed from the other
# four. A cap enforced from five copies of a pattern is five chances to drift, so the pattern
# now lives once, in running.sh, beside the file each wrapper writes about itself.
set -u
"$HOME/tslane/running.sh" | grep -c . || true
