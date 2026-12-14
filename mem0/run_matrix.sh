#!/usr/bin/env bash
# Mem0 runs: size, delete call, tail (tail 12 = 12 more messages in the same scope, so Mem0 itself evicts the canary message)
cd "$(dirname "$0")/.."
for spec in "small one 0" "small user 0" "small one 12" "large one 0" "large user 0"; do
  ./mem0/run.sh $spec > /dev/null 2>&1 || echo "RUN FAILED: $spec"
done
echo "mem0 matrix finished"
