#!/usr/bin/env bash
# Mem0 delete test.  usage: mem0/run.sh SIZE(small|large) VARIANT(one|user) [TAIL]
# One container, --network none (nothing can leave it), no host env vars, only the experiment folder mounted.
set -euo pipefail
EXP="$(cd "$(dirname "$0")/.." && pwd)"
docker run --rm --network none -v "$EXP":/work dcanary-mem0:1 bash /work/mem0/run_in_container.sh "$@"
