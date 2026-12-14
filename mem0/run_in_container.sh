#!/usr/bin/env bash
# Runs INSIDE the dcanary-mem0 container (no network). usage: run_in_container.sh SIZE VARIANT TAIL
set -euo pipefail
SIZE=$1; VAR=$2; TAIL=${3:-0}
RUN=mem0_${SIZE}_${VAR}_tail${TAIL}
W=/work; D=$W/data/$RUN; R=$W/results/$RUN; LOG=$W/logs/$RUN.log
export MEM0_DIR=$D/mem0home MEM0_TELEMETRY=False PYTHONDONTWRITEBYTECODE=1
rm -rf "$D" "$R"; mkdir -p "$D" "$R" "$W/logs"; : > "$LOG"
say(){ echo "[$(date +%H:%M:%S)] $*" | tee -a "$LOG"; }
python -I $W/common/stub_llm.py 18080 & STUB=$!
trap 'kill $STUB 2>/dev/null || true' EXIT
sleep 1
d(){ python -I $W/mem0/driver.py "$@" --size $SIZE --variant $VAR --tail $TAIL --data "$D" --out "$R" 2>&1 | tee -a "$LOG"; }
scan(){ python -I $W/common/scan.py --root "$D" --spec "$R/spec.json" --stage "$1" --out "$R/scan_$1.json" 2>&1 | tee -a "$LOG"; }
say "RUN $RUN"
say "setup (adds N ordinary + canaries through Memory.add with the stub model)"; d setup
scan stage0_before_delete
d verify --tag before_delete
say "delete"; d delete
say "restart (new process) and verify through the tool's own readers"; d verify --tag after_restart
scan stage1_after_delete
say "purge: Memory.reset() is the only purge-like call in 2.2.1 (wipes everyone)"; d reset
d verify --tag after_reset
scan stage2_after_reset
say "done"
