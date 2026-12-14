#!/usr/bin/env bash
# LanceDB delete test.  usage: lancedb/run.sh SIZE(small|large) VARIANT(one|bulk)
set -euo pipefail
EXP="$(cd "$(dirname "$0")/.." && pwd)"
docker run --rm --network none -v "$EXP":/work dcanary-lancedb:1 bash /work/lancedb/run_in_container.sh "$@"
