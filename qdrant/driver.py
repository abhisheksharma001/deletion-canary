"""Qdrant test driver (runs in the python client container; the real Qdrant server runs in its own container).

Phases:  wait | setup | delete | verify | purge
Usage:   python driver.py PHASE --host H --size small|large --variant one|filter|bulk --out DIR
Records are points with a 64-number sign vector and a payload {"text", "user_id"}.
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
import canary as C  # noqa: E402
from qdrant_client import QdrantClient, models  # noqa: E402

COL = "canary"
DEL_ID, KEEP_ID = 900000001, 900000002
NEIGHBOUR_IDS = [900001001, 900001002, 900001003]  # ordinary records that share the DEL user
SIZES = {"small": 20, "large": 5000, "xlarge": 20000}


def texts():
    return {DEL_ID: f"Customer note: access code {C.DEL} stored for follow-up",
            KEEP_ID: f"Customer note: access code {C.KEEP} stored for follow-up"}


def vec(point_id):
    return C.sign_vector(f"qdrant-point-{point_id}")


def spec():
    t = texts()
    return {"canaries": {
        "DEL": {"texts": [C.DEL], "vector": vec(DEL_ID)},
        "KEEP": {"texts": [C.KEEP], "vector": vec(KEEP_ID)},
        "NONE": {"texts": [C.NONE], "vector": vec(900000099)},
    }}


def client(host):
    return QdrantClient(host=host, port=6333, prefer_grpc=False, timeout=300, check_compatibility=False)


def ordinary(i):
    return models.PointStruct(id=i, vector=vec(i), payload={"text": f"ordinary record {i} about topic {i % 17}", "user_id": f"u{i % 50}"})


def all_points(c):
    out, off = [], None
    while True:
        pts, off = c.scroll(COL, limit=500, offset=off, with_payload=True, with_vectors=False)
        out += pts
        if off is None:
            return out


def coll_info(c):
    i = c.get_collection(COL)
    d = i.model_dump(mode="json")
    return {k: d.get(k) for k in ("status", "optimizer_status", "points_count", "indexed_vectors_count", "segments_count")} | \
           {"optimizers_config": d["config"]["optimizer_config"], "wal_config": d["config"]["wal_config"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase")
    ap.add_argument("--host", required=True)
    ap.add_argument("--size", default="small")
    ap.add_argument("--variant", default="one")
    ap.add_argument("--out", required=True)
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    n = SIZES[a.size]
    c = client(a.host)
    res = {"phase": a.phase, "size": a.size, "variant": a.variant, "n_ordinary": n}

    if a.phase == "wait":
        for _ in range(120):
            try:
                c.get_collections(); print("ready"); return
            except Exception:
                time.sleep(1)
        sys.exit("server never became ready")

    if a.phase == "setup":
        c.create_collection(COL, vectors_config=models.VectorParams(size=C.DIM, distance=models.Distance.COSINE))
        ids = list(range(n))
        half = len(ids) // 2

        def put(batch):
            for k in range(0, len(batch), 250):
                c.upsert(COL, points=batch[k:k + 250], wait=True)
        put([ordinary(i) for i in ids[:half]])
        t = texts()
        put([models.PointStruct(id=DEL_ID, vector=vec(DEL_ID), payload={"text": t[DEL_ID], "user_id": "u_del"}),
             models.PointStruct(id=KEEP_ID, vector=vec(KEEP_ID), payload={"text": t[KEEP_ID], "user_id": "u_keep"})] +
            [models.PointStruct(id=i, vector=vec(i), payload={"text": f"neighbour record {i}", "user_id": "u_del"}) for i in NEIGHBOUR_IDS])
        put([ordinary(i) for i in ids[half:]])
        json.dump(spec(), open(os.path.join(a.out, "spec.json"), "w"))
        res["info"] = coll_info(c)

    elif a.phase == "delete":
        if a.variant == "one":
            r = c.delete(COL, points_selector=models.PointIdsList(points=[DEL_ID]), wait=True)
            res["call"] = "client.delete(points_selector=PointIdsList([DEL_ID]), wait=True)"
        elif a.variant == "filter":
            f = models.Filter(must=[models.FieldCondition(key="user_id", match=models.MatchValue(value="u_del"))])
            r = c.delete(COL, points_selector=models.FilterSelector(filter=f), wait=True)
            res["call"] = "client.delete(points_selector=FilterSelector(user_id == 'u_del'), wait=True)"
        elif a.variant == "bulk":
            ids = [DEL_ID] + [i for i in range(n) if i % 4 == 0]  # canary + about 25% of everything else
            r = c.delete(COL, points_selector=models.PointIdsList(points=ids), wait=True)
            res["call"] = f"client.delete(points_selector=PointIdsList([DEL_ID + {len(ids) - 1} ordinary ids]), wait=True)"
        else:
            sys.exit("unknown variant")
        res["result"] = str(r.status)
        res["info"] = coll_info(c)

    elif a.phase == "verify":
        pts = all_points(c)
        t = {p.id: p.payload.get("text", "") for p in pts}
        res["points_returned_by_scroll"] = len(pts)
        res["DEL_in_scroll"] = any(C.DEL in x for x in t.values())
        res["KEEP_in_scroll"] = any(C.KEEP in x for x in t.values())
        res["NONE_in_scroll"] = any(C.NONE in x for x in t.values())
        res["retrieve_DEL_id"] = len(c.retrieve(COL, ids=[DEL_ID], with_payload=True))
        res["retrieve_KEEP_id"] = len(c.retrieve(COL, ids=[KEEP_ID], with_payload=True))
        hits = c.query_points(COL, query=vec(DEL_ID), limit=5, with_payload=True).points
        res["search_by_DEL_vector_top5"] = [{"id": h.id, "score": round(h.score, 4), "has_DEL_text": C.DEL in h.payload.get("text", "")} for h in hits]
        res["search_by_DEL_vector_returns_DEL"] = any(h.id == DEL_ID or C.DEL in h.payload.get("text", "") for h in hits)
        hk = c.query_points(COL, query=vec(KEEP_ID), limit=1, with_payload=True).points
        res["search_by_KEEP_vector_top1_is_KEEP"] = bool(hk) and hk[0].id == KEEP_ID
        res["info"] = coll_info(c)
        res["tag"] = a.tag

    elif a.phase == "purge":
        # Documented route (qdrant.tech/documentation/concepts/optimizer): lower the vacuum thresholds so the
        # optimizer rebuilds segments that hold deleted points. Try the most aggressive values first and record
        # what the server accepts.
        tries = [(0.0, 1), (0.0, 100), (0.0001, 100), (0.01, 100)]
        res["attempts"] = []
        accepted = None
        for thr, mn in tries:
            try:
                c.update_collection(COL, optimizers_config=models.OptimizersConfigDiff(deleted_threshold=thr, vacuum_min_vector_number=mn))
                res["attempts"].append({"deleted_threshold": thr, "vacuum_min_vector_number": mn, "accepted": True})
                accepted = (thr, mn)
                break
            except Exception as e:
                res["attempts"].append({"deleted_threshold": thr, "vacuum_min_vector_number": mn, "accepted": False, "error": str(e)[:300]})
        res["accepted"] = accepted
        # wait for the optimizer to finish (status green, optimizer ok), then give the flush timer time to run
        t0 = time.time()
        while time.time() - t0 < 180:
            i = coll_info(c)
            if str(i["status"]).endswith("green") and str(i["optimizer_status"]).lower().endswith("ok"):
                break
            time.sleep(2)
        time.sleep(15)
        res["waited_s"] = round(time.time() - t0, 1)
        res["info"] = coll_info(c)
    else:
        sys.exit("unknown phase")

    json.dump(res, open(os.path.join(a.out, f"{a.phase}{('_' + a.tag) if a.tag else ''}.json"), "w"), indent=1, default=str)
    print(json.dumps({k: v for k, v in res.items() if k != "info"}, default=str)[:900])


if __name__ == "__main__":
    main()
