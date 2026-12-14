"""Turn a pip --report resolution into a fully pinned requirements file with sha256 hashes."""
import json, sys
rep = json.load(open(sys.argv[1]))
lines = []
for d in rep["install"]:
    m = d["metadata"]; h = d["download_info"]["archive_info"]["hashes"]["sha256"]
    lines.append(f'{m["name"]}=={m["version"]} --hash=sha256:{h}')
open(sys.argv[2], "w").write("\n".join(sorted(lines)) + "\n")
print(len(lines), "pinned")
