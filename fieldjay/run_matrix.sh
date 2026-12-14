#!/usr/bin/env bash
# Fieldjay runs: size, variant (one = normal delete; one_reader = another connection holds a read open during the delete)
cd "$(dirname "$0")/.."
for spec in "small one" "small one_reader" "large one"; do ./fieldjay/run.sh $spec > /dev/null 2>&1 || echo "RUN FAILED: $spec"; done
echo "fieldjay matrix finished"
