import json, sys
for p in sys.argv[1:]:
    d = json.load(open(p)); print("==", p.split("/")[-1], d["totals"], "files", d["files_scanned"])
    for h in d["hits"]:
        if h["canary"] in ("DEL",) or h["file"].endswith("x"):
            print("  ", h["canary"], h["kind"], h["encoding"], h["file"], "x", h["count"], h["first_offsets"][:3])
    if "-v" in sys.argv: pass
    for s in d["sqlite"]: print("   sqlite", s["file"], s.get("tables"), s.get("freelist_count"), s["rows_with_hits"])
