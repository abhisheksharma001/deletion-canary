#!/usr/bin/env bash
# ONE COMMAND to re-run the whole experiment:   ./run_all.sh
# Needs only Docker. Builds 3 pinned, hash-checked images, pulls the pinned Qdrant image, runs the scanner self-test,
# runs the Qdrant, Mem0 and LanceDB matrices, then writes results/summary.json and prints a table.
# Nothing is installed on the host. Test runs have no internet (--network none / --internal network) and get no host env vars.
set -euo pipefail
cd "$(dirname "$0")"; EXP="$PWD"
docker network inspect dcanary-net >/dev/null 2>&1 || docker network create --internal dcanary-net >/dev/null
docker image inspect dcanary-qdrantclient:1 >/dev/null 2>&1 || docker build -q -t dcanary-qdrantclient:1 qdrant
docker image inspect dcanary-mem0:1         >/dev/null 2>&1 || docker build -q -t dcanary-mem0:1 mem0
docker image inspect dcanary-lancedb:1      >/dev/null 2>&1 || docker build -q -t dcanary-lancedb:1 lancedb
docker image inspect qdrant/qdrant:v1.20.3  >/dev/null 2>&1 || docker pull -q qdrant/qdrant:v1.20.3
echo "== scanner self-test"
docker run --rm --network none -e PYTHONDONTWRITEBYTECODE=1 -v "$EXP":/work:ro dcanary-qdrantclient:1 python -I /work/common/selftest_scan.py | tail -1
./qdrant/run_matrix.sh
./mem0/run_matrix.sh
./lancedb/run_matrix.sh
docker run --rm -e PYTHONDONTWRITEBYTECODE=1 -v "$EXP":/work dcanary-qdrantclient:1 python -I /work/common/summarize.py /work/results
