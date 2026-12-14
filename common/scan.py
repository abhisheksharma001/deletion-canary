"""Byte scanner. Reads every file under one or more roots and counts canary patterns.

Usage: python scan.py --root DIR [--root DIR2] --spec spec.json --stage NAME --out out.json

spec.json: {"canaries": {"DEL": {"texts": ["..."], "vector": [floats]|null}, "KEEP": {...}, "NONE": {...}}}

For each canary it searches (as raw bytes, in every file, including WAL / journal / -shm / lock files):
  text:   UTF-8, UTF-16LE, UTF-16BE, base64 (3 alignments)
  vector: float32/float64 little and big endian, pickle-style float64, JSON text of the numbers
It also opens every SQLite file (on a COPY, so the scan never changes the data) and lists tables/columns/rows
still holding a pattern, plus the free-list pages (deleted-but-not-erased pages) and which raw hits sit in them.
"""
import argparse
import json
import mmap
import os
import shutil
import sqlite3
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canary as C  # noqa: E402

MAX_OFFSETS = 12


def build_patterns(spec):
    pats = {}  # (canary, kind, encoding) -> bytes
    for cname, c in spec["canaries"].items():
        for t in c.get("texts", []):
            for enc, b in C.text_patterns(t).items():
                pats.setdefault((cname, "text", enc), set()).add(b)
        if c.get("vector"):
            for enc, b in C.vector_patterns(c["vector"]).items():
                pats.setdefault((cname, "vector", enc), set()).add(b)
    return {k: sorted(v) for k, v in pats.items()}


def find_all(mm, pat):
    offs, i = [], 0
    while True:
        j = mm.find(pat, i)
        if j < 0:
            return offs
        offs.append(j)
        i = j + len(pat)


def freelist_pages(path):
    """Page numbers on the SQLite free list (pages whose rows were deleted but not erased)."""
    try:
        with open(path, "rb") as f:
            h = f.read(100)
            if len(h) < 100 or not h.startswith(b"SQLite format 3\x00"):
                return None, set()
            psize = struct.unpack(">H", h[16:18])[0]
            psize = 65536 if psize == 1 else psize
            trunk = struct.unpack(">I", h[32:36])[0]
            pages, seen = set(), set()
            while trunk and trunk not in seen:
                seen.add(trunk)
                pages.add(trunk)
                f.seek((trunk - 1) * psize)
                t = f.read(psize)
                if len(t) < 8:
                    break
                nxt, cnt = struct.unpack(">II", t[:8])
                for k in range(min(cnt, (psize - 8) // 4)):
                    pages.add(struct.unpack(">I", t[8 + 4 * k: 12 + 4 * k])[0])
                trunk = nxt
            return psize, pages
    except Exception:
        return None, set()


def is_sqlite(path):
    try:
        with open(path, "rb") as f:
            return f.read(16) == b"SQLite format 3\x00"
    except Exception:
        return False


def scan_sqlite(path, pats, rel, tmpbase):
    res = {"file": rel, "tables": {}, "rows_with_hits": [], "errors": []}
    d = tempfile.mkdtemp(dir=tmpbase)
    try:
        base = os.path.basename(path)
        for suf in ("", "-wal", "-shm", "-journal"):
            if os.path.exists(path + suf):
                shutil.copy2(path + suf, os.path.join(d, base + suf))
        con = sqlite3.connect(os.path.join(d, base))
        try:
            res["page_count"] = con.execute("PRAGMA page_count").fetchone()[0]
            res["freelist_count"] = con.execute("PRAGMA freelist_count").fetchone()[0]
            res["journal_mode"] = con.execute("PRAGMA journal_mode").fetchone()[0]
            tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            flat = [(k, p) for k, lst in pats.items() for p in lst]
            for t in tables:
                cols = [r[1] for r in con.execute(f'PRAGMA table_info("{t}")')]
                nrows = con.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
                res["tables"][t] = nrows
                hits2 = {}
                for rid, *row in con.execute(f'SELECT rowid, * FROM "{t}"'):
                    for ci, v in enumerate(row):
                        if isinstance(v, str):
                            b = v.encode("utf-8", "surrogatepass")
                        elif isinstance(v, (bytes, bytearray)):
                            b = bytes(v)
                        else:
                            continue
                        for (cn, kind, enc), p in flat:
                            if p in b:
                                hits2.setdefault((cn, kind, cols[ci]), set()).add(rid)
                for (cn, kind, col), rids in hits2.items():
                    res["rows_with_hits"].append({"table": t, "column": col, "canary": cn, "kind": kind, "rows": len(rids)})
        finally:
            con.close()
    except Exception as e:  # keep scanning other files
        res["errors"].append(repr(e))
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", action="append", required=True)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--stage", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    spec = json.load(open(a.spec))
    pats = build_patterns(spec)
    out = {"stage": a.stage, "roots": a.root, "hits": [], "files": [], "sqlite": [], "errors": [],
           "pattern_names": sorted({f"{c}/{k}/{e}" for (c, k, e) in pats})}
    totals = {c: {"text": 0, "vector": 0} for c in spec["canaries"]}
    tmpbase = tempfile.mkdtemp()
    nbytes = 0
    for root in a.root:
        for dp, dn, fn in os.walk(root, followlinks=False):
            dn.sort()
            for name in sorted(fn):
                path = os.path.join(dp, name)
                if os.path.islink(path) or not os.path.isfile(path):
                    continue
                rel = os.path.relpath(path, root)
                rel = f"{os.path.basename(root.rstrip('/'))}/{rel}"
                size = os.path.getsize(path)
                out["files"].append({"file": rel, "size": size})
                nbytes += size
                if size == 0:
                    continue
                sq = is_sqlite(path)
                psize, free = freelist_pages(path) if sq else (None, set())
                try:
                    with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                        for (cn, kind, enc), plist in pats.items():
                            offs = []
                            for p in plist:
                                offs += find_all(mm, p)
                            if offs:
                                h = {"canary": cn, "kind": kind, "encoding": enc, "file": rel,
                                     "count": len(offs), "first_offsets": offs[:MAX_OFFSETS]}
                                if sq and psize:
                                    h["in_sqlite_free_pages"] = sum(1 for o in offs if (o // psize + 1) in free)
                                out["hits"].append(h)
                except Exception as e:
                    out["errors"].append({"file": rel, "error": repr(e)})
                if sq:
                    r = scan_sqlite(path, pats, rel, tmpbase)
                    r["freelist_pages_listed"] = len(free)
                    out["sqlite"].append(r)
    shutil.rmtree(tmpbase, ignore_errors=True)
    # Totals per canary/kind: count a spot once by taking the max over encodings per file, then summing files.
    per = {}
    for h in out["hits"]:
        per.setdefault((h["canary"], h["kind"], h["file"]), []).append(h["count"])
    for (cn, kind, f), cs in per.items():
        totals[cn][kind] += max(cs)
    out["totals"] = totals
    out["files_scanned"] = len(out["files"])
    out["bytes_scanned"] = nbytes
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps({"stage": a.stage, "files": out["files_scanned"], "bytes": nbytes, "totals": totals}))


if __name__ == "__main__":
    main()
