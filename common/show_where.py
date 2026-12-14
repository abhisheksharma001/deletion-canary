import json, sys
for r in json.load(open(sys.argv[1])):
    if len(sys.argv) > 2 and not any(r["run"].startswith(p) for p in sys.argv[2:]): continue
    print("###", r["run"], "| purge_info:", json.dumps(r.get("purge_info"))[:300] if r.get("purge_info") else "")
    for st, s in r["stages"].items():
        print("  ", st, f'DEL text={s["DEL_text"]} vec={s["DEL_vector"]} | KEEP text={s["KEEP_text"]} vec={s["KEEP_vector"]} | NONE {s["NONE_text"]}/{s["NONE_vector"]} | files={s["files"]} bytes={s["bytes"]}')
        for w in s["DEL_where"]: print("        ", w["kind"], w["where"][-95:], "files", w["files"], "x", w["count"])
        for q in s["DEL_sqlite_rows"]: print("         sqlite:", q)
