"""PRECOMPACT variant: the table is compacted to one file BEFORE the delete. Review-only LanceDB probe: repeat the 'large one' scenario (21 appends, delete DEL row, optimize(cleanup_older_than=0)),
then grep the raw bytes of every file for KEEP / DEL / a plain ordinary string. Variant 'nocomp' sets field metadata
lance-encoding:compression=none on the text column so compacted strings are stored plainly (makes the byte scan able to see text)."""
import glob, json, os, sys, shutil
from datetime import timedelta
sys.path.insert(0, "/work/common")
import canary as C
import lancedb, pyarrow as pa
variant, root = sys.argv[1], sys.argv[2]
shutil.rmtree(root, ignore_errors=True); os.makedirs(root)
meta = {"lance-encoding:compression": "none"} if variant == "nocomp" else None
schema = pa.schema([pa.field("id", pa.int64()), pa.field("text", pa.string(), metadata=meta), pa.field("user_id", pa.string()),
                    pa.field("vector", pa.list_(pa.float32(), 64))])
def vec(i): return C.sign_vector(f"lance-row-{i}")
def row(i, t, u): return {"id": i, "text": t, "user_id": u, "vector": vec(i)}
def ordinary(i): return row(i, f"ordinary record {i} about topic {i % 17}", f"u{i % 50}")
db = lancedb.connect(os.path.join(root, "db"))
ids = list(range(5000)); half = 2500
tbl = db.create_table("canary", data=pa.Table.from_pylist([ordinary(i) for i in ids[:250]], schema=schema))
for k in range(250, half, 250): tbl.add(pa.Table.from_pylist([ordinary(i) for i in ids[k:k+250]], schema=schema))
tbl.add(pa.Table.from_pylist([row(900000001, f"Customer note: access code {C.DEL} stored for follow-up", "u_del"),
                              row(900000002, f"Customer note: access code {C.KEEP} stored for follow-up", "u_keep")], schema=schema))
for k in range(half, 5000, 250): tbl.add(pa.Table.from_pylist([ordinary(i) for i in ids[k:k+250]], schema=schema))
def grep(stage):
    out = {"stage": stage}
    for name, pat in (("DEL", C.DEL.encode()), ("KEEP", C.KEEP.encode()), ("plain_ordinary", b"ordinary record 4999 about"),
                      ("DEL_vec", C.vector_patterns(vec(900000001))["f32le_full"]), ("KEEP_vec", C.vector_patterns(vec(900000002))["f32le_full"])):
        out[name] = sum(open(f, "rb").read().count(pat) for f in glob.glob(root + "/**/*", recursive=True) if os.path.isfile(f))
    out["files"] = len([f for f in glob.glob(root + "/**/*", recursive=True) if os.path.isfile(f)])
    out["field_meta"] = str(tbl.schema.field("text").metadata)
    out["rows"] = tbl.count_rows(); out["DEL_readable_latest"] = any(C.DEL in t for t in tbl.to_arrow().column("text").to_pylist())
    print(json.dumps(out)); return out
tbl.optimize(cleanup_older_than=timedelta(0)); r = [grep("before_delete_after_precompact")]
tbl.delete("id = 900000001"); r.append(grep("after_delete"))
tbl.optimize(cleanup_older_than=timedelta(0), compaction_options={"materialize_deletions_threshold": 0.0}); r.append(grep("after_optimize_cleanup0_threshold0"))
r[-1]["stats"] = tbl.stats()
json.dump(r, open(f"/work/extra/results/lx_precompact_thr0_{variant}.json", "w"), indent=1, default=str)
