#!/usr/bin/env bash
# Qdrant delete test.  usage: qdrant/run.sh SIZE(small|large) VARIANT(one|filter|bulk)
# Real Qdrant server (official image, pinned) + python client container, on an isolated no-internet docker network.
set -euo pipefail
EXP="$(cd "$(dirname "$0")/.." && pwd)"
SIZE=$1; VAR=$2
RUN=qdrant_${SIZE}_${VAR}
SRV=dcanary-$RUN; VOL=dcanary-vol-$RUN; NET=dcanary-net
IMG_SRV=qdrant/qdrant:v1.20.3; IMG_CLI=dcanary-qdrantclient:1
OUT=$EXP/results/$RUN; LOG=$EXP/logs/$RUN.log
rm -rf "$OUT"; mkdir -p "$OUT" "$EXP/logs"; : > "$LOG"
say(){ echo "[$(date +%H:%M:%S)] $*" | tee -a "$LOG"; }
cli(){ docker run --rm --network $NET -v "$EXP":/work $IMG_CLI python -I /work/qdrant/driver.py "$@" --host $SRV --size $SIZE --variant $VAR --out /work/results/$RUN 2>&1 | tee -a "$LOG"; }
start(){ docker start $SRV >/dev/null; cli wait >/dev/null; }
stop(){ docker stop -t 120 $SRV >/dev/null; g=$(docker logs --tail 6 $SRV 2>&1 | grep -c "graceful shutdown" || true)
  say "server stopped; exit code $(docker inspect -f '{{.State.ExitCode}}' $SRV) (143 = ended by SIGTERM); graceful-shutdown log line present: $g"; }
scan(){ docker run --rm --network none -v $VOL:/scan/qdrant-storage:ro -v "$EXP":/work $IMG_CLI python -I /work/common/scan.py \
          --root /scan/qdrant-storage --spec /work/results/$RUN/spec.json --stage "$1" --out /work/results/$RUN/scan_$1.json 2>&1 | tee -a "$LOG"; }
cleanup(){ docker logs --tail 80 $SRV > "$EXP/logs/${RUN}_server_tail.log" 2>&1 || true; docker rm -f $SRV >/dev/null 2>&1 || true; docker volume rm $VOL >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker volume create $VOL >/dev/null
docker run -d --name $SRV --network $NET -v $VOL:/qdrant/storage -e QDRANT__TELEMETRY_DISABLED=true $IMG_SRV >/dev/null
say "RUN $RUN: server $IMG_SRV started"
cli wait >/dev/null
say "setup"; cli setup
stop; scan stage0_before_delete
start; cli verify --tag before_delete
say "delete ($VAR)"; cli delete
stop; start
say "restart 1 done; verify through the API"; cli verify --tag after_restart
stop; scan stage1_after_delete
start
say "purge (documented: lower vacuum thresholds)"; cli purge
stop; start
cli verify --tag after_purge
stop; scan stage2_after_purge
say "done"
