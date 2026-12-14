"""Merge every results/<run>/ folder into results/summary.json and print a compact table.
Applies the honesty rules: a run is INVALID if the KEPT canary text is missing where it must exist, or the NONE canary is found anywhere.
Usage: python summarize.py /work/results
"""
import glob
import json
import os
import re
import sys

ROOT = sys.argv[1]
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
VERSIONS = {"qdrant": "Qdrant server v1.20.3 (official image) + qdrant-client 1.20.0", "mem0": "mem0ai 2.2.1 (+ Qdrant local mode via qdrant-client 1.20.0)",
            "lancedb": "lancedb 0.42.1",
            "fieldjay": "fieldjay-coding built from memory-kingdom commit ed75828237b7acc0a612586099498d4d3398730d (SQLite bundled; WAL mode)"}
API_KEYS = ["DEL_in_scroll", "retrieve_DEL_id", "search_by_DEL_vector_returns_DEL", "KEEP_in_scroll", "NONE_in_scroll",
            "get_DEL_returns_record", "get_all_u_del_has_DEL", "search_DEL_text_returns_DEL", "search_KEEP_text_returns_KEEP",
            "search_NONE_returns_NONE", "history_rows_for_DEL_memory", "messages_via_internal_reader_u_del_has_DEL",
            "DEL_in_latest", "KEEP_in_latest", "NONE_in_latest", "versions_retained", "versions_where_DEL_is_readable", "stats",
            "growth_prompt_events", "sqlite_DEL_row_present", "sqlite_KEEP_row_present", "sqlite_NONE_row_present"]


def where(scan, canary):
    per = {}
    for h in scan["hits"]:
        if h["canary"] != canary:
            continue
        key = (h["kind"], UUID.sub("<id>", h["file"]), h["file"])
        per[key] = max(per.get(key, 0), h["count"])
    agg = {}
    for (kind, short, _f), c in per.items():
        a = agg.setdefault((kind, short), {"kind": kind, "where": short, "files": 0, "count": 0})
        a["files"] += 1; a["count"] += c
    out = sorted(agg.values(), key=lambda x: (x["kind"], x["where"]))
    return out


def main():
    runs = []
    for d in sorted(glob.glob(os.path.join(ROOT, "*_*"))):
        name = os.path.basename(d)
        scans = sorted(glob.glob(os.path.join(d, "scan_stage*.json")))
        if not scans:
            continue
        tool = name.split("_")[0]
        run = {"run": name, "tool": tool, "version": VERSIONS.get(tool), "stages": {}, "invalid_reasons": [], "notes": []}
        for sp in scans:
            s = json.load(open(sp)); st = s["stage"]
            t = s["totals"]
            row = {"DEL_text": t["DEL"]["text"], "DEL_vector": t["DEL"]["vector"], "KEEP_text": t["KEEP"]["text"], "KEEP_vector": t["KEEP"]["vector"],
                   "NONE_text": t["NONE"]["text"], "NONE_vector": t["NONE"]["vector"], "files": s["files_scanned"], "bytes": s["bytes_scanned"],
                   "DEL_where": where(s, "DEL"),
                   "DEL_sqlite_rows": [f'{r["table"]}.{r["column"]} ({r["kind"]}): {r["rows"]} row(s) in {x["file"]}' for x in s["sqlite"] for r in x["rows_with_hits"] if r["canary"] == "DEL"],
                   "sqlite_free_pages": {x["file"]: [x.get("freelist_count"), x.get("page_count")] for x in s["sqlite"]},
                   "scan_errors": s["errors"]}
            run["stages"][st] = row
            # honesty rules
            if row["NONE_text"] or row["NONE_vector"]:
                run["invalid_reasons"].append(f"{st}: NONE canary found (false positive)")
            reset_stage = ("reset" in st)  # Mem0 reset wipes KEPT too, by design
            if not reset_stage and row["KEEP_text"] < 1:
                s0 = next((v for k, v in run["stages"].items() if k.startswith("stage0")), None)
                if tool == "lancedb" and s0 and s0["KEEP_text"] >= 1 and row["KEEP_vector"] >= 1:
                    # Lance rewrites strings in an encoded form when it compacts files: the byte scan cannot see ANY text there,
                    # not even the live KEPT one. Text 'not found' is then weak; vector scan stays valid (KEPT vector still found).
                    run.setdefault("blind_text_stages", []).append(st)
                    run["notes"].append(f"{st}: text byte-scan is BLIND (live KEPT text not visible after compaction); use the tool-reader evidence (stats)")
                else:
                    run["invalid_reasons"].append(f"{st}: KEEP text not found (scanner or tool problem)")
            if st.startswith("stage0") and row["DEL_text"] < 1:
                run["invalid_reasons"].append(f"{st}: DEL text not found before delete (control failed)")
            if st.startswith("stage0") and row["KEEP_vector"] < 1 and tool != "fieldjay":
                run["notes"].append("KEEP vector not found at stage 0: vector results for this run are NOT meaningful")
            if st.startswith("stage0") and tool == "fieldjay":
                run["notes"].append("no vectors in this tool: text scan only (vec=0 means not applicable)")
        # tool's own answers after restart
        api = {}
        for ap in sorted(glob.glob(os.path.join(d, "verify_*.json"))):
            j = json.load(open(ap)); tag = j.get("tag", "")
            api[tag] = {k: j[k] for k in API_KEYS if k in j}
        run["api_checks"] = api
        for tag, a in api.items():
            if tag.startswith("after_restart"):
                for k in ("DEL_in_scroll", "retrieve_DEL_id", "get_DEL_returns_record", "get_all_u_del_has_DEL", "search_DEL_text_returns_DEL", "DEL_in_latest", "sqlite_DEL_row_present"):
                    if a.get(k) in (True, 1):
                        run["invalid_reasons"].append(f"tool still returns DEL after restart ({k})")
        for f in ("delete.json", "delete_rerun.json", "reader.json", "purge.json", "purge_s3.json", "reset.json", "setup.json"):
            p = os.path.join(d, f)
            if os.path.exists(p):
                j = json.load(open(p))
                run.setdefault("calls", {})[f[:-5]] = j.get("call") or j.get("attempts") or j.get("accepted")
                if "exit_code" in j:  # Fieldjay: the program's own exit code and what it printed
                    run.setdefault("tool_output", {})[f[:-5]] = {"exit_code": j["exit_code"], "printed": j.get("receipt_lines")}
                if f == "purge.json" and "info" in j:
                    run["purge_info"] = {"accepted": j.get("accepted"), "attempts": j.get("attempts"), "segments_after": j["info"].get("segments_count"),
                                         "points_after": j["info"].get("points_count"), "waited_s": j.get("waited_s")}
        run["valid"] = not run["invalid_reasons"]
        runs.append(run)
    json.dump(runs, open(os.path.join(ROOT, "summary.json"), "w"), indent=1)
    print(f'{"run":28} {"valid":6} | ' + " | ".join(f"{s[:22]:22}" for s in ["stage0", "stage1", "stage2", "stage3"]))
    for r in runs:
        cells = []
        for pref in ["stage0", "stage1", "stage2", "stage3"]:
            st = next((k for k in r["stages"] if k.startswith(pref)), None)
            blind = "*" if st and st in r.get("blind_text_stages", []) else ""
            cells.append(f'{"-":22}' if not st else f'text={r["stages"][st]["DEL_text"]}{blind} vec={r["stages"][st]["DEL_vector"]}'.ljust(22))
        print(f'{r["run"]:28} {str(r["valid"]):6} | ' + " | ".join(cells))
        for why in r["invalid_reasons"]:
            print("      INVALID:", why)
        for nt in r["notes"]:
            print("      note:", nt)


main()
