#!/bin/bash
# One lane of the C# sweep: each repository through install plus L1.19 and L1.20.
export PATH=$HOME/.local/bin:$PATH
LIST=$1
TAG=$2
export CSONE_TAG=$TAG
cd /home/debian || exit 1
while read -r slug; do
  [ -n "$slug" ] || continue
  safe="${slug//\//__}"
  start=$(date +%s)
  uv run python -u csone.py "$slug" > "/home/debian/cslane2/logs/${safe}.log" 2>&1
  code=$?
  grep -h VERDICT "/home/debian/cslane2/logs/${safe}.log" | sed "s|^|$slug |" >> "/home/debian/cslane2/${TAG}.summary"
  echo "$slug exit=$code secs=$(( $(date +%s) - start ))" >> "/home/debian/cslane2/${TAG}.log"
done < "$LIST"
echo "LANE $TAG COMPLETE" >> "/home/debian/cslane2/${TAG}.log"
