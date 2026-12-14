#!/usr/bin/env bash
# ONE COMMAND to re-run the whole experiment:   ./run_all.sh
# Needs only Docker. Builds 4 images (3 pinned, hash-checked Python images, and Fieldjay built from a pinned commit), pulls the pinned Qdrant image,
# runs the scanner self-test, runs the Qdrant, Mem0, LanceDB and Fieldjay matrices, then writes results/summary.json and prints a table.
# Nothing is installed on the host. Test runs have no internet (--network none / --internal network) and get no host env vars.
# Only the image builds need the internet (the Fieldjay build also clones from GitHub and downloads Rust crates).
# To run one tool only:   ./run_all.sh fieldjay   (or qdrant | mem0 | lancedb). The summary still covers every results/ folder that exists.
set -euo pipefail
cd "$(dirname "$0")"; EXP="$PWD"
ONLY="${1:-all}"
case "$ONLY" in all|qdrant|mem0|lancedb|fieldjay) ;; *) echo "usage: ./run_all.sh [qdrant|mem0|lancedb|fieldjay]" >&2; exit 2;; esac
want(){ [ "$ONLY" = all ] || [ "$ONLY" = "$1" ]; }
docker network inspect dcanary-net >/dev/null 2>&1 || docker network create --internal dcanary-net >/dev/null
docker image inspect dcanary-qdrantclient:1 >/dev/null 2>&1 || docker build -q -t dcanary-qdrantclient:1 qdrant
if want mem0; then docker image inspect dcanary-mem0:1         >/dev/null 2>&1 || docker build -q -t dcanary-mem0:1 mem0; fi
if want lancedb; then docker image inspect dcanary-lancedb:1      >/dev/null 2>&1 || docker build -q -t dcanary-lancedb:1 lancedb; fi
if want fieldjay; then docker image inspect dcanary-fieldjay:1     >/dev/null 2>&1 || docker build -q -t dcanary-fieldjay:1 fieldjay; fi
if want qdrant; then docker image inspect qdrant/qdrant:v1.20.3  >/dev/null 2>&1 || docker pull -q qdrant/qdrant:v1.20.3; fi
echo "== scanner self-test"
docker run --rm --network none -e PYTHONDONTWRITEBYTECODE=1 -v "$EXP":/work:ro dcanary-qdrantclient:1 python -I /work/common/selftest_scan.py | tail -1
if want qdrant; then ./qdrant/run_matrix.sh; fi
if want mem0; then ./mem0/run_matrix.sh; fi
if want lancedb; then ./lancedb/run_matrix.sh; fi
if want fieldjay; then ./fieldjay/run_matrix.sh; fi
docker run --rm -e PYTHONDONTWRITEBYTECODE=1 -v "$EXP":/work dcanary-qdrantclient:1 python -I /work/common/summarize.py /work/results
