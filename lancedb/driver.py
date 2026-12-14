"""LanceDB test driver (embedded library, on-disk Lance format).  Phases: setup | delete | verify | purge
Usage: python driver.py PHASE --size small|large --variant one|bulk --data DIR --out DIR [--tag T] [--stage 2|3]
Rows: id, text, user_id, vector (64 float32). Written in many small appends, like a real app (each append = one table version).
"""
import argparse
import inspect
import json
import os
import sys
import time
from datetime import timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
import canary as C  # noqa: E402
import lancedb  # noqa: E402

DEL_ID, KEEP_ID = 900000001, 900000002
NEIGHBOURS = [900001001, 900001002, 900001003]
SIZES = {"small": 20, "large": 5000}


def vec(i):
    return C.sign_vector(f"lance-row-{i}")


def row(i, text, user):
    return {"id": i, "text": text, "user_id": user, "vector": vec(i)}


def ordinary(i):
    return row(i, f"ordinary record {i} about topic {i % 17}", f"u{i % 50}")


def spec():
    return {"canaries": {"DEL": {"texts": [C.DEL], "vector": vec(DEL_ID)},
                         "KEEP": {"texts": [C.KEEP], "vector": vec(KEEP_ID)},
                         "NONE": {"texts": [C.NONE], "vector": vec(900000099)}}}


def versions_with(tbl, needle):
    """Tool's own reader: read every retained version and report which ones still return the canary text."""
    out = []
    cur = tbl.version
    for v in tbl.list_versions():
        vn = v["version"]
        tbl.checkout(vn)
        texts = tbl.to_arrow().column("text").to_pylist()
        out.append({"version": vn, "rows": len(texts), "has": any(needle in t for t in texts)})
    tbl.checkout(cur) if False else tbl.checkout_latest()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase"); ap.add_argument("--size", default="small"); ap.add_argument("--variant", default="one")
    ap.add_argument("--data", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--tag", default=""); ap.add_argument("--stage", default="2")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    n = SIZES[a.size]
    db = lancedb.connect(os.path.join(a.data, "db"))
    res = {"phase": a.phase, "size": a.size, "variant": a.variant, "n_ordinary": n, "lancedb": lancedb.__version__}

    if a.phase == "setup":
        step = 250 if n >= 1000 else 10
        ids = list(range(n)); half = len(ids) // 2
        first = ids[:half]
        tbl = db.create_table("canary", data=[ordinary(i) for i in first[:step]])
        for k in range(step, len(first), step):
            tbl.add([ordinary(i) for i in first[k:k + step]])
        tbl.add([row(DEL_ID, f"Customer note: access code {C.DEL} stored for follow-up", "u_del"),
                 row(KEEP_ID, f"Customer note: access code {C.KEEP} stored for follow-up", "u_keep")] +
                [row(i, f"neighbour record {i}", "u_del") for i in NEIGHBOURS])
        rest = ids[half:]
        for k in range(0, len(rest), step):
            tbl.add([ordinary(i) for i in rest[k:k + step]])
        json.dump(spec(), open(os.path.join(a.out, "spec.json"), "w"))
        res["versions"] = len(tbl.list_versions()); res["rows"] = tbl.count_rows()

    elif a.phase == "delete":
        tbl = db.open_table("canary")
        if a.variant == "one":
            res["call"] = f'table.delete("id = {DEL_ID}")'
            tbl.delete(f"id = {DEL_ID}")
        elif a.variant == "bulk":
            ids = [DEL_ID] + [i for i in range(n) if i % 4 == 0]
            res["call"] = f'table.delete("id IN (<canary + {len(ids) - 1} ordinary ids>)")'
            tbl.delete("id IN (" + ",".join(str(i) for i in ids) + ")")
        else:
            sys.exit("unknown variant")
        res["rows_after"] = tbl.count_rows(); res["versions"] = len(tbl.list_versions())

    elif a.phase == "verify":
        tbl = db.open_table("canary")
        arrow = tbl.to_arrow()
        texts = arrow.column("text").to_pylist()
        res["rows_latest"] = len(texts)
        res["DEL_in_latest"] = any(C.DEL in t for t in texts)
        res["KEEP_in_latest"] = any(C.KEEP in t for t in texts)
        res["NONE_in_latest"] = any(C.NONE in t for t in texts)
        top = tbl.search(vec(DEL_ID)).limit(5).to_list()
        res["search_by_DEL_vector_returns_DEL"] = any(C.DEL in r["text"] for r in top)
        res["search_by_KEEP_vector_top1_is_KEEP"] = tbl.search(vec(KEEP_ID)).limit(1).to_list()[0]["id"] == KEEP_ID
        vs = versions_with(tbl, C.DEL)
        res["stats"] = tbl.stats()  # tool's own bookkeeping: rows, soft-deleted rows, fragments (physical row counts)
        res["versions_retained"] = len(vs)
        res["versions_where_DEL_is_readable"] = [v["version"] for v in vs if v["has"]]
        res["tag"] = a.tag

    elif a.phase == "purge":
        tbl = db.open_table("canary")
        sig = str(inspect.signature(tbl.optimize))
        res["optimize_signature"] = sig
        if a.stage == "2":
            res["call"] = "table.optimize(cleanup_older_than=timedelta(0))"
            r = tbl.optimize(cleanup_older_than=timedelta(0))
        else:
            res["call"] = "table.optimize(cleanup_older_than=timedelta(0), delete_unverified=True)"
            r = tbl.optimize(cleanup_older_than=timedelta(0), delete_unverified=True)
        res["optimize_result"] = str(r)
        res["versions_after"] = len(tbl.list_versions()); res["rows_after"] = tbl.count_rows()
    else:
        sys.exit("unknown phase")

    json.dump(res, open(os.path.join(a.out, a.phase + (("_" + a.tag) if a.tag else "") + ".json"), "w"), indent=1, default=str)
    print(json.dumps(res, default=str)[:900])


if __name__ == "__main__":
    main()
