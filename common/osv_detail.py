import json, sys, urllib.request
for i in sys.argv[1:]:
    d = json.load(urllib.request.urlopen(f"https://api.osv.dev/v1/vulns/{i}", timeout=60))
    print("=====", i, "|", d.get("published"), "| modified", d.get("modified"), "| aliases", d.get("aliases"))
    print("SUMMARY:", d.get("summary"))
    print("DETAILS:", (d.get("details") or "")[:700].replace("\n", " "))
    for a in d.get("affected", []):
        if a.get("package", {}).get("name", "").lower() == "chromadb":
            print("RANGES:", json.dumps(a.get("ranges")), "| versions listed:", len(a.get("versions", [])))
    print("SEVERITY:", d.get("severity"), "| db_specific:", {k: v for k, v in (d.get("database_specific") or {}).items() if k in ("severity", "cwe_ids", "github_reviewed")})
    print("REFS:", [r["url"] for r in d.get("references", [])][:4])
