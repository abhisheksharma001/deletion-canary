"""Review-only Qdrant extra ops. Usage: python qx_ops.py OP --host H --out DIR
OPS: merge (lower default_segment_number so the merge optimizer rebuilds tiny segments)
     churn (write ~150 MB of unrelated upserts so the WAL must rotate)
     dropcol (delete the whole collection)  info"""
import argparse, json, os, sys, time
from qdrant_client import QdrantClient, models
ap = argparse.ArgumentParser(); ap.add_argument("op"); ap.add_argument("--host"); ap.add_argument("--out"); a = ap.parse_args()
c = QdrantClient(host=a.host, port=6333, prefer_grpc=False, timeout=600, check_compatibility=False)
COL = "canary"
def info():
    i = c.get_collection(COL).model_dump(mode="json")
    return {k: i.get(k) for k in ("status", "optimizer_status", "points_count", "segments_count")} | {"opt": i["config"]["optimizer_config"], "wal": i["config"]["wal_config"]}
def wait_green():
    t0 = time.time()
    while time.time() - t0 < 300:
        i = info()
        if str(i["status"]).endswith("green") and str(i["optimizer_status"]).lower().endswith("ok"):
            break
        time.sleep(2)
    time.sleep(15)
res = {"op": a.op}
if a.op == "merge":
    res["before"] = info()
    tries = []
    for diff in ({"default_segment_number": 1}, {"default_segment_number": 2}):
        try:
            c.update_collection(COL, optimizers_config=models.OptimizersConfigDiff(**diff)); tries.append([diff, "accepted"]); break
        except Exception as e:
            tries.append([diff, str(e)[:300]])
    res["tries"] = tries; wait_green(); res["after"] = info()
elif a.op == "churn":
    res["before"] = info(); big = "y" * 10000; n = 0
    for r in range(15):
        pts = [models.PointStruct(id=200000 + i, vector=[0.125] * 64, payload={"text": big, "round": r}) for i in range(1000)]
        for k in range(0, 1000, 100):
            c.upsert(COL, points=pts[k:k + 100], wait=True); n += 100
    res["upserts"] = n; time.sleep(20); wait_green(); res["after"] = info()
elif a.op == "dropcol":
    res["deleted"] = c.delete_collection(COL)
elif a.op == "info":
    res["info"] = info()
json.dump(res, open(os.path.join(a.out, f"qx_{a.op}.json"), "w"), indent=1, default=str)
print(json.dumps(res, default=str)[:1500])
