#!/usr/bin/env bash
# Runs INSIDE the dcanary-lancedb container (no network). usage: run_in_container.sh SIZE VARIANT
set -euo pipefail
SIZE=$1; VAR=$2
RUN=lancedb_${SIZE}_${VAR}
W=/work; D=$W/data/$RUN; R=$W/results/$RUN; LOG=$W/logs/$RUN.log
export PYTHONDONTWRITEBYTECODE=1
rm -rf "$D" "$R"; mkdir -p "$D" "$R" "$W/logs"; : > "$LOG"
say(){ echo "[$(date +%H:%M:%S)] $*" | tee -a "$LOG"; }
d(){ python -I $W/lancedb/driver.py "$@" --size $SIZE --variant $VAR --data "$D" --out "$R" 2>&1 | tee -a "$LOG"; }
scan(){ python -I $W/common/scan.py --root "$D" --spec "$R/spec.json" --stage "$1" --out "$R/scan_$1.json" 2>&1 | tee -a "$LOG"; }
say "RUN $RUN"; d setup; scan stage0_before_delete
d verify --tag before_delete
say "delete"; d delete
say "restart (new process) + verify through the tool's own reader, incl. every retained version"; d verify --tag after_restart
scan stage1_after_delete
say "purge step 1 (documented): optimize(cleanup_older_than=timedelta(0))"; d purge --stage 2
d verify --tag after_purge2
scan stage2_after_optimize
say "purge step 2 (documented): same + delete_unverified=True"; d purge --stage 3 --tag s3
d verify --tag after_purge3
scan stage3_after_delete_unverified
say "done"
