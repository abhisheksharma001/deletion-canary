"""Pre-install check: look up every resolved package==version in OSV (api.osv.dev).
Only package names and versions are sent. No test data. Prints any advisory or malware id."""
import json, sys, urllib.request
report = json.load(open(sys.argv[1]))
pkgs = sorted({(d["metadata"]["name"], d["metadata"]["version"]) for d in report["install"]})
q = {"queries": [{"package": {"name": n, "ecosystem": "PyPI"}, "version": v} for n, v in pkgs]}
req = urllib.request.Request("https://api.osv.dev/v1/querybatch", data=json.dumps(q).encode(),
                             headers={"Content-Type": "application/json"})
res = json.load(urllib.request.urlopen(req, timeout=60))
out = {"checked": len(pkgs), "hits": {}, "litellm_present": any(n.lower() == "litellm" for n, _ in pkgs)}
for (n, v), r in zip(pkgs, res["results"]):
    ids = [x["id"] for x in r.get("vulns", [])]
    if ids:
        out["hits"][f"{n}=={v}"] = ids
print(json.dumps(out, indent=1))
