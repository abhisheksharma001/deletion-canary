#!/usr/bin/env bash
# Review-only Qdrant extra test: small collection, delete one, then (a) merge optimizer route, (b) WAL rotation by unrelated writes, (c) delete collection.
set -euo pipefail
REV="$(cd "$(dirname "$0")/.." && pwd)"
SRV=dcanary-qx; VOL=dcanary-vol-qx; NET=dcanary-net; IMG_CLI=dcanary-qdrantclient:1
OUT=/work/extra/results/qx; mkdir -p "$REV/extra/results/qx"
cli(){ docker run --rm --network $NET -v "$REV":/work $IMG_CLI python -I /work/qdrant/driver.py "$@" --host $SRV --size small --variant one --out $OUT; }
ops(){ docker run --rm --network $NET -v "$REV":/work $IMG_CLI python -I /work/extra/qx_ops.py "$1" --host $SRV --out $OUT; }
start(){ docker start $SRV >/dev/null; cli wait >/dev/null; }
stop(){ docker stop -t 120 $SRV >/dev/null; echo "stopped exit=$(docker inspect -f '{{.State.ExitCode}}' $SRV)"; }
scan(){ docker run --rm --network none -v $VOL:/scan/qdrant-storage:ro -v "$REV":/work $IMG_CLI sh -c "python -I /work/common/scan.py --root /scan/qdrant-storage --spec $OUT/spec.json --stage $1 --out $OUT/scan_$1.json; ls -la /scan/qdrant-storage/collections/canary/0/wal/ 2>/dev/null; ls /scan/qdrant-storage/collections/canary/0/segments 2>/dev/null | wc -l; du -sh /scan/qdrant-storage"; }
docker network inspect $NET >/dev/null 2>&1 || docker network create --internal $NET >/dev/null
docker volume create $VOL >/dev/null
docker run -d --name $SRV --network $NET -v $VOL:/qdrant/storage -e QDRANT__TELEMETRY_DISABLED=true qdrant/qdrant:v1.20.3 >/dev/null
cli wait >/dev/null; cli setup >/dev/null; cli delete >/dev/null
stop; start; stop; scan T1_after_delete_restart
start; ops merge; stop; start; stop; scan T2_after_merge_route
start; ops churn; stop; start; sleep 10; ops info; stop; scan T3_after_wal_churn
start; ops dropcol; stop; scan T4_after_delete_collection
docker logs --tail 40 $SRV > "$REV/extra/results/qx/server_tail.log" 2>&1
docker rm -f $SRV >/dev/null; docker volume rm $VOL >/dev/null
echo QX DONE
