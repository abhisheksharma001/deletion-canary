#!/usr/bin/env bash
# Fieldjay delete test.  usage: fieldjay/run.sh SIZE(small|large) VARIANT(one|one_reader)
# One container, --network none (nothing can leave it), no host env vars, only the experiment folder mounted.
set -euo pipefail
EXP="$(cd "$(dirname "$0")/.." && pwd)"
docker run --rm --network none -v "$EXP":/work dcanary-fieldjay:1 bash /work/fieldjay/run_in_container.sh "$@"
