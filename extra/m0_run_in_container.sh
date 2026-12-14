#!/usr/bin/env bash
# Review-only. Same steps as mem0/run_in_container.sh (small, one, tail 0) but SQLite secure_delete OFF.
set -euo pipefail
RUN=m0_small_one_nosecure; W=/work; D=/tmp/$RUN; R=$W/extra/results/$RUN
export MEM0_DIR=$D/mem0home MEM0_TELEMETRY=False PYTHONDONTWRITEBYTECODE=1
rm -rf "$D" "$R"; mkdir -p "$D" "$R"
python -I $W/common/stub_llm.py 18080 & STUB=$!; trap 'kill $STUB 2>/dev/null || true' EXIT; sleep 1
d(){ python -I $W/extra/m0_nosecure.py "$@" --size small --variant one --tail 0 --data "$D" --out "$R" > /dev/null 2>&1; }
scan(){ python -I $W/common/scan.py --root "$D" --spec "$R/spec.json" --stage "$1" --out "$R/scan_$1.json"; }
d setup; scan stage0; d delete; d verify --tag after_restart; scan stage1; d reset; scan stage2_after_reset
