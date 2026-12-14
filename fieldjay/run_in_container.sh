#!/usr/bin/env bash
# Runs INSIDE the dcanary-fieldjay container (no network). usage: run_in_container.sh SIZE VARIANT
# Every fieldjay-coding call is its own process, so each phase below already runs against a freshly started tool.
set -euo pipefail
SIZE=$1; VAR=$2
RUN=fieldjay_${SIZE}_${VAR}
W=/work; D=$W/data/$RUN; R=$W/results/$RUN; LOG=$W/logs/$RUN.log
SIG=/tmp/fj_reader
export PYTHONDONTWRITEBYTECODE=1
rm -rf "$D" "$R"; mkdir -p "$D" "$R" "$W/logs"; : > "$LOG"; rm -f $SIG.*
say(){ echo "[$(date +%H:%M:%S)] $*" | tee -a "$LOG"; }
d(){ python -I $W/fieldjay/driver.py "$@" --size $SIZE --variant $VAR --data "$D" --out "$R" --signal $SIG 2>&1 | tee -a "$LOG"; }
scan(){ python -I $W/common/scan.py --root "$D" --spec "$R/spec.json" --stage "$1" --out "$R/scan_$1.json" 2>&1 | tee -a "$LOG"; }
say "RUN $RUN"
say "setup (N ordinary prompts + DEL + KEEP through 'fieldjay-coding event prompt'; NONE is never written)"; d setup
scan stage0_before_delete
d verify --tag before_delete
if [ "$VAR" = one ]; then
  say "delete DEL by its event id (on a pseudo-terminal)"; d delete
  scan stage1_after_delete
  say "verify in a new process through the tool's own 'growth' report"; d verify --tag after_restart
else
  say "start a second connection: a read transaction held open on coding.db"
  d hold_reader & HOLD=$!
  for i in $(seq 100); do [ -f $SIG.ready ] && break; sleep 0.1; done
  [ -f $SIG.ready ] || { say "reader did not start"; exit 1; }
  say "delete DEL while the reader is open"; d delete
  scan stage1_after_delete
  d verify --tag after_restart
  say "close the reader"; touch $SIG.stop; wait $HOLD
  scan stage2_after_reader_closed
  say "rerun the same delete command (the tool says to, when it could not finish)"; d delete --tag rerun
  scan stage3_after_rerun
  d verify --tag after_rerun
fi
say "done"
