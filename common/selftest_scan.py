"""Scanner self-test: plant known bytes, check every pattern type is found, and NONE is never found.
Run: python selftest_scan.py   (inside a container; writes to a temp dir)."""
import base64, json, os, sqlite3, subprocess, sys, tempfile, struct, pickle, random

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import canary as C

d = tempfile.mkdtemp()
root = os.path.join(d, "data"); os.makedirs(root)
rnd = random.Random(1)
junk = lambda n: bytes(rnd.getrandbits(8) for _ in range(n))
dv, kv, nv = C.sign_vector("DEL-v"), C.sign_vector("KEEP-v"), C.sign_vector("NONE-v")

# 1) planted raw bytes in one file: DEL as utf8 / utf16le / utf16be / base64 at 3 alignments, KEEP vector as f32le
blob = junk(100) + C.DEL.encode() + junk(7) + C.DEL.encode("utf-16-le") + junk(5) + C.DEL.encode("utf-16-be")
for k in range(3):
    blob += junk(11) + base64.b64encode(junk(k) + C.DEL.encode() + junk(5))
blob += junk(9) + struct.pack("<64f", *kv) + junk(20) + pickle.dumps(dv, protocol=4) + junk(10)
open(os.path.join(root, "planted.bin"), "wb").write(blob)
# 2) sqlite in WAL mode: DEL row inserted, then deleted -> stays in free page / WAL; KEEP row stays
db = os.path.join(root, "t.db")
con = sqlite3.connect(db); con.execute("PRAGMA journal_mode=WAL")
con.execute("CREATE TABLE history(id INTEGER PRIMARY KEY, old_memory TEXT)")
for i in range(300):
    con.execute("INSERT INTO history(old_memory) VALUES (?)", (f"ordinary row {i} " + "x" * 200,))
con.execute("INSERT INTO history(old_memory) VALUES (?)", ("keep " + C.KEEP,))
con.execute("INSERT INTO history(old_memory) VALUES (?)", ("del " + C.DEL,))
con.commit(); con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
con.execute("INSERT INTO history(old_memory) VALUES (?)", ("later row " + C.DEL,))  # stays in WAL
con.commit()
con.execute("DELETE FROM history WHERE old_memory LIKE 'del %'"); con.commit()
con.close()
# keep the wal file as if the process crashed: copy including -wal before closing is not possible; just report what remains
spec = {"canaries": {n: {"texts": [t], "vector": v} for n, t, v in
                     (("DEL", C.DEL, dv), ("KEEP", C.KEEP, kv), ("NONE", C.NONE, nv))}}
json.dump(spec, open(os.path.join(d, "spec.json"), "w"))
subprocess.run([sys.executable, os.path.join(HERE, "scan.py"), "--root", root, "--spec", os.path.join(d, "spec.json"),
                "--stage", "selftest", "--out", os.path.join(d, "out.json")], check=True)
out = json.load(open(os.path.join(d, "out.json")))
enc = {(h["canary"], h["kind"], h["encoding"]): h for h in out["hits"] if h["file"].endswith("planted.bin")}
need = [("DEL", "text", e) for e in ("utf8", "utf16le", "utf16be", "b64_align0", "b64_align1", "b64_align2")] + \
       [("KEEP", "vector", "f32le_full"), ("KEEP", "vector", "f32le_half"), ("DEL", "vector", "f64pickle_full")]
bad = [n for n in need if n not in enc]
nonehits = [h for h in out["hits"] if h["canary"] == "NONE"]
sq = [h for h in out["hits"] if h["file"].endswith("t.db") or h["file"].endswith("t.db-wal")]
print("planted-file patterns missing:", bad)
print("NONE hits (must be empty):", nonehits)
print("sqlite raw hits:", [(h["canary"], h["file"], h["count"], h.get("in_sqlite_free_pages")) for h in sq])
print("sqlite rows with hits:", [(r["table"], r["canary"], r["rows"]) for s in out["sqlite"] for r in s["rows_with_hits"]])
print("sqlite info:", [(s["file"], s.get("page_count"), s.get("freelist_count")) for s in out["sqlite"]])
assert not bad and not nonehits
assert any(h["canary"] == "KEEP" for h in sq), "KEEP not found in sqlite"
print("SELFTEST OK")
