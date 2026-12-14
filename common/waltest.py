"""Throwaway probe: write ONE point with the DEL vector, then dump the WAL bytes around it (to learn how vectors are encoded in the WAL)."""
import sys, os, glob, binascii
sys.path.insert(0, "/work/common"); sys.path.insert(0, "/work/qdrant")
import canary as C
mode = sys.argv[1]
if mode == "write":
    import driver as D
    from qdrant_client import QdrantClient, models
    c = QdrantClient(host=sys.argv[2], port=6333, prefer_grpc=False, check_compatibility=False)
    c.create_collection("probe", vectors_config=models.VectorParams(size=C.DIM, distance=models.Distance.COSINE))
    v = D.vec(D.DEL_ID)
    c.upsert("probe", points=[models.PointStruct(id=D.DEL_ID, vector=v, payload={"text": "x " + C.DEL})], wait=True)
else:
    for f in glob.glob("/scan/**/wal/*", recursive=True):
        b = open(f, "rb").read()
        i = b.find(C.DEL.encode())
        print(f, len(b), "canary at", i)
        if i >= 0:
            lo = max(0, i - 700)
            seg = b[lo:i + 60]
            print(binascii.hexlify(seg[:400]).decode())
            print("...")
            print(binascii.hexlify(seg[-200:]).decode())
            # does it contain 0x3e00 / 0xbe00 / fa 3e / f9 30 patterns?
            for name, pat in (("cbor_f32 fa3e000000", bytes.fromhex("fa3e000000")), ("cbor_f16 f93000", bytes.fromhex("f93000")),
                              ("cbor_f64 fb3fc0", bytes.fromhex("fb3fc0")), ("msgpack_f32 ca3e000000", bytes.fromhex("ca3e000000")),
                              ("f32le 0000003e", bytes.fromhex("0000003e")), ("f32be 3e000000", bytes.fromhex("3e000000")), ("f64be 3fc0000000000000", bytes.fromhex("3fc0000000000000"))):
                print(name, b.count(pat))
