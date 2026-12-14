"""Compare pass 1 (exploration, before the CBOR pattern was added) and pass 2 (canonical). Text counts are directly comparable."""
import json, sys, glob, os
a = {r["run"]: r for r in json.load(open("/work/results_pass1/summary.json"))}
b = {r["run"]: r for r in json.load(open("/work/results/summary.json"))}
print("TEXT copies of DEL canary per stage, pass1 -> pass2")
for run in sorted(b):
    row = []
    for st, v in b[run]["stages"].items():
        p1 = a.get(run, {}).get("stages", {}).get(st, {}).get("DEL_text", "n/a")
        row.append(f'{st.split("_")[0]}:{p1}->{v["DEL_text"]}')
    print(f"  {run:26}", "  ".join(row))
print("\nTOOL OWN-READER CHECKS (pass 2)")
for run in sorted(b):
    r = b[run]
    for tag in ("after_restart", "after_purge", "after_purge2", "after_purge3", "after_reset"):
        if tag in r["api_checks"]:
            d = r["api_checks"][tag]
            if "stats" in d:
                d = dict(d); s = d.pop("stats"); d["stats"] = {k: s[k] for k in ("num_rows", "num_deleted_rows")} | {"fragments": s["fragment_stats"]["num_fragments"], "frag_lengths": (s["fragment_stats"]["lengths"]["min"], s["fragment_stats"]["lengths"]["max"])}
            if "history_rows_for_DEL_memory" in d: d = dict(d); d["history_rows_for_DEL_memory"] = [(x["event"], x["old_has_DEL"], x["new_has_DEL"]) for x in d["history_rows_for_DEL_memory"]]
            print(f"  {run:26} {tag:14}", json.dumps(d)[:420])
print("\nQDRANT collection info (segments, points) per verify tag")
for run in sorted(b):
    if run.startswith("qdrant"):
        out = []
        for tag in ("before_delete", "after_restart", "after_purge"):
            j = json.load(open(f"/work/results/{run}/verify_{tag}.json"))["info"]
            out.append(f'{tag}: seg={j["segments_count"]} pts={j["points_count"]} thr={j["optimizers_config"]["deleted_threshold"]}/{j["optimizers_config"]["vacuum_min_vector_number"]}')
        pj = json.load(open(f"/work/results/{run}/purge.json"))
        print(f"  {run:22}", " | ".join(out), "| waited", pj.get("waited_s"), "s")
