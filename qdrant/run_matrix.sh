#!/usr/bin/env bash
# Qdrant runs: small/one, large/one, small/filter, large/filter, xlarge/bulk
cd "$(dirname "$0")/.."
for spec in "small one" "large one" "small filter" "large filter" "xlarge bulk"; do
  ./qdrant/run.sh $spec > /dev/null 2>&1 || echo "RUN FAILED: $spec"
done
echo "qdrant matrix finished"
