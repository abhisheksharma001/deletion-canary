import json, re, collections, sys
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
base = sys.argv[1]
for run, stage in (("qdrant_large_one", "scan_stage1_after_delete"), ("mem0_large_one_tail0", "scan_stage1_after_delete"), ("lancedb_large_one", "scan_stage1_after_delete")):
    d = json.load(open(f"{base}/{run}/{stage}.json"))
    g = collections.defaultdict(lambda: [0, 0])
    for f in d["files"]:
        p = UUID.sub("<id>", f["file"]); p = re.sub(r"(open|closed)-\d+", r"\1-N", p); p = re.sub(r"[0-9a-f]{20,}\.lance", "<hash>.lance", p); p = re.sub(r"/\d{5,}[^/]*$", "/<n>", p)
        g[p][0] += 1; g[p][1] += f["size"]
    print("##", run, "files", len(d["files"]))
    for p, (n, s) in sorted(g.items(), key=lambda x: -x[1][1])[:9]:
        print(f"   {n:4d} files {s/1e6:9.2f} MB  {p[-95:]}")
