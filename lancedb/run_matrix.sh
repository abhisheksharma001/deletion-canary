#!/usr/bin/env bash
cd "$(dirname "$0")/.."
for spec in "small one" "large one" "large bulk"; do ./lancedb/run.sh $spec > /dev/null 2>&1 || echo "RUN FAILED: $spec"; done
echo "lancedb matrix finished"
