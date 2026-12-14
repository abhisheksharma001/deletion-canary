"""Check that the headline claims in README.md still hold in a results/summary.json (stdlib only).
Usage: python3 common/check_claims.py results/summary.json
Prints one PASS or FAIL line per claim, with the numbers it looked at. Exits 1 if any claim fails, 2 on bad usage.
Each check reads fields that common/summarize.py writes: stages[<stage>]["DEL_text" | "DEL_vector" | "KEEP_text" | "KEEP_vector" | "DEL_where"],
api_checks[<tag>][...], blind_text_stages, valid and invalid_reasons. It does not assert Qdrant segment counts: they vary from run to run (see README).
"""
import json
import sys

EXPECTED = {
    "qdrant": ["qdrant_small_one", "qdrant_large_one", "qdrant_small_filter", "qdrant_large_filter", "qdrant_xlarge_bulk"],
    "mem0": ["mem0_small_one_tail0", "mem0_small_user_tail0", "mem0_small_one_tail12", "mem0_large_one_tail0", "mem0_large_user_tail0"],
    "lancedb": ["lancedb_small_one", "lancedb_large_one", "lancedb_large_bulk"],
    "fieldjay": ["fieldjay_small_one", "fieldjay_large_one", "fieldjay_small_one_reader"],
}
ALL_RUNS = [r for runs in EXPECTED.values() for r in runs]


def stage(run, prefix):
    """The stage row whose name starts with prefix (e.g. 'stage1'); raises KeyError if the run has no such stage."""
    for name, row in run["stages"].items():
        if name.startswith(prefix):
            return name, row
    raise KeyError(f"{run['run']}: no {prefix}* stage")


def short(name):
    return name.split("_", 1)[1]  # drop the tool prefix: mem0_small_one_tail0 -> small_one_tail0


def per_run(runs, test):
    """Run test(run) -> (ok, text) on every run; return (all ok, 'name=text, name=text, ...')."""
    oks, parts = [], []
    for r in runs:
        ok, text = test(r)
        oks.append(ok)
        parts.append(f"{short(r['run'])}={text}" + ("" if ok else " <-- FAIL"))
    return all(oks), ", ".join(parts)


def wal_text(row):
    return sum(w["count"] for w in row["DEL_where"] if w["kind"] == "text" and "/wal/" in w["where"])


def main():
    if len(sys.argv) != 2:
        print("usage: python3 common/check_claims.py results/summary.json", file=sys.stderr)
        return 2
    try:
        by_name = {r["run"]: r for r in json.load(open(sys.argv[1]))}
    except (OSError, ValueError, TypeError, KeyError) as e:
        print(f"FAIL  [summary] cannot read {sys.argv[1]}: {e}")
        return 1
    failed = 0

    def claim(label, fn):
        nonlocal failed
        try:
            ok, text = fn()
        except (KeyError, IndexError, TypeError) as e:  # a missing run, stage or field is a failure, never a pass
            ok, text = False, f"missing run, stage or field: {e}"
        failed += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'}  [{label}] {text}")

    def runs_of(tool, names=None):
        return [by_name[n] for n in (names or EXPECTED[tool])]  # KeyError (-> FAIL) if a run is missing

    # 0. All 16 runs present and valid (valid = scanner controls held: NONE never found, KEEP found, DEL found before the delete)
    def all_valid():
        missing = [n for n in ALL_RUNS if n not in by_name]
        bad = [f"{n}: {'; '.join(r['invalid_reasons']) or 'valid is not true'}" for n, r in by_name.items() if not r["valid"] or r["invalid_reasons"]]
        text = f"{len(ALL_RUNS) - len(missing)}/{len(ALL_RUNS)} expected runs present; {len(by_name) - len(bad)}/{len(by_name)} runs valid"
        extra = [n for n in by_name if n not in ALL_RUNS]
        if missing:
            text += f"; MISSING: {', '.join(missing)}"
        if extra:
            text += f"; UNEXPECTED extra runs: {', '.join(extra)}"
        if bad:
            text += f"; INVALID: {' | '.join(bad)}"
        return not (missing or extra or bad), text
    claim("runs", all_valid)

    # Mem0
    claim("mem0 delete leaves text", lambda: per_run(
        runs_of("mem0"), lambda r: (lambda row: (row["DEL_text"] >= 1, f"DEL_text {row['DEL_text']} (need >=1)"))(stage(r, "stage1")[1])))

    def mem0_history():
        r = by_name["mem0_small_one_tail0"]
        rows = r["api_checks"]["after_restart"]["history_rows_for_DEL_memory"]
        add = [x for x in rows if x["event"] == "ADD" and x["new_has_DEL"]]
        dele = [x for x in rows if x["event"] == "DELETE" and x["old_has_DEL"]]
        return len(rows) == 2 and len(add) == 1 and len(dele) == 1, \
            f"small_one_tail0 history() after restart: {len(rows)} row(s) ({', '.join(x['event'] for x in rows)}); ADD new_memory has DEL: {bool(add)}, DELETE old_memory has DEL: {bool(dele)}"
    claim("mem0 history() keeps text", mem0_history)
    claim("mem0 reset() removes text", lambda: per_run(
        runs_of("mem0"), lambda r: (lambda row: (row["DEL_text"] == 0, f"DEL_text {row['DEL_text']} (need 0)"))(stage(r, "stage2")[1])))

    # LanceDB
    claim("lancedb delete leaves row", lambda: per_run(
        runs_of("lancedb"), lambda r: (lambda row: (row["DEL_text"] >= 1 and row["DEL_vector"] >= 1,
                                                    f"DEL_text {row['DEL_text']}, DEL_vector {row['DEL_vector']} (need >=1 each)"))(stage(r, "stage1")[1])))

    def lance_purged(r):
        name, row = stage(r, "stage2")
        blind = name in r.get("blind_text_stages", [])  # text scan cannot see even the live KEEP row there, so text==0 proves nothing
        ok = row["DEL_vector"] == 0 and row["KEEP_vector"] >= 1 and (blind or row["DEL_text"] == 0)
        return ok, f"DEL_vector {row['DEL_vector']} (KEEP_vector {row['KEEP_vector']}, need >=1), DEL_text {'n/a, text scan blind' if blind else row['DEL_text']}"
    claim("lancedb optimize removes bytes", lambda: per_run(runs_of("lancedb"), lance_purged))

    def lance_reader(r):
        a = r["api_checks"]["after_purge2"]  # tag after_purge2 = right after optimize(cleanup_older_than=timedelta(0))
        ok = a["DEL_in_latest"] is False and a["versions_where_DEL_is_readable"] == [] and a["search_by_DEL_vector_returns_DEL"] is False
        return ok, f"DEL_in_latest {a['DEL_in_latest']}, versions where DEL readable {a['versions_where_DEL_is_readable']}"
    claim("lancedb own reader after optimize", lambda: per_run(runs_of("lancedb"), lance_reader))

    # Qdrant: only the WAL copy is asserted (README: "The WAL copy stayed in every run"); segment counts vary run to run
    def qdrant_wal(r):
        after_delete, after_purge = wal_text(stage(r, "stage1")[1]), wal_text(stage(r, "stage2")[1])
        return after_delete >= 1 and after_purge >= 1, f"WAL DEL text after delete {after_delete}, after purge {after_purge} (need >=1)"
    claim("qdrant WAL keeps text", lambda: per_run(runs_of("qdrant"), qdrant_wal))

    # Fieldjay
    def fj_normal(r):
        row = stage(r, "stage1")[1]
        return row["DEL_text"] == 0 and row["KEEP_text"] >= 1, f"DEL_text {row['DEL_text']} (need 0), KEEP_text {row['KEEP_text']} (need >=1)"
    claim("fieldjay delete removes text", lambda: per_run(runs_of("fieldjay", ["fieldjay_small_one", "fieldjay_large_one"]), fj_normal))

    def fj_reader():
        r = by_name["fieldjay_small_one_reader"]
        held, last = stage(r, "stage1")[1]["DEL_text"], stage(r, "stage3")[1]["DEL_text"]
        return held >= 1 and last == 0, f"small_one_reader: DEL_text {held} while reader held the file (need >=1), {last} after rerun (need 0)"
    claim("fieldjay reader blocks removal", fj_reader)

    print(f"\n{'ALL CLAIMS PASS' if not failed else f'{failed} CLAIM(S) FAILED'}")
    return 1 if failed else 0


sys.exit(main())
