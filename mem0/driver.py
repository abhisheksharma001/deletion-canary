"""Mem0 test driver. Mem0 OSS 2.2.1, stub LLM + stub embedder (common/stub_llm.py), default local vector store
(Qdrant local mode, on disk), history database (SQLite) with its `history` and `messages` tables.

Phases: setup | delete | verify | reset      Each phase is a separate python process (= a restart of the tool).
Usage:  python driver.py PHASE --size small|large --variant one|user --tail N --data DIR --out DIR [--tag T]
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "common"))
import canary as C  # noqa: E402
from stub_llm import embed, fact_for  # noqa: E402
from mem0 import Memory  # noqa: E402

PORT = 18080
SIZES = {"small": 20, "large": 5000}
U_DEL, U_KEEP = "u_del", "u_keep"
NONE_FACT = f"The user's access code is {C.NONE}."


def make_memory(data):
    base = f"http://127.0.0.1:{PORT}/v1"
    cfg = {
        "llm": {"provider": "openai", "config": {"model": "stub-llm", "api_key": "stub", "openai_base_url": base, "temperature": 0}},
        "embedder": {"provider": "openai", "config": {"model": "stub-embed", "api_key": "stub", "openai_base_url": base, "embedding_dims": C.DIM}},
        "vector_store": {"provider": "qdrant", "config": {"collection_name": "mem0", "path": os.path.join(data, "qdrant"),
                                                          "embedding_model_dims": C.DIM, "on_disk": True}},
        "history_db_path": os.path.join(data, "history.db"),
    }
    return Memory.from_config(cfg)


def add(m, text, user):
    return m.add([{"role": "user", "content": text}], user_id=user)


def find_memory(m, user, needle):
    for r in m.get_all(filters={"user_id": user}, top_k=1000).get("results", []):
        if needle in r.get("memory", ""):
            return r
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase")
    ap.add_argument("--size", default="small")
    ap.add_argument("--variant", default="one")
    ap.add_argument("--tail", type=int, default=0)
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    n = SIZES[a.size]
    state_path = os.path.join(a.out, "state.json")
    m = make_memory(a.data)
    res = {"phase": a.phase, "size": a.size, "variant": a.variant, "tail": a.tail, "n_ordinary": n}

    if a.phase == "setup":
        half = n // 2
        for i in range(half):
            add(m, f"Ordinary note {i}: the customer mentioned topic {i % 17}.", f"u{i % 50:02d}")
        for k in range(3):
            add(m, f"Neighbour note {k} for the delete user.", U_DEL)
            add(m, f"Neighbour note {k} for the keep user.", U_KEEP)
        add(m, f"Please remember my access code {C.DEL} for later.", U_DEL)
        add(m, f"Please remember my access code {C.KEEP} for later.", U_KEEP)
        for k in range(a.tail):  # more messages in the same scope: pushes the canary message out of the 10-message window
            add(m, f"Later note {k} for the delete user.", U_DEL)
        for i in range(half, n):
            add(m, f"Ordinary note {i}: the customer mentioned topic {i % 17}.", f"u{i % 50:02d}")
        d = find_memory(m, U_DEL, C.DEL)
        k = find_memory(m, U_KEEP, C.KEEP)
        state = {"del_id": d["id"], "del_text": d["memory"], "keep_id": k["id"], "keep_text": k["memory"]}
        json.dump(state, open(state_path, "w"))
        spec = {"canaries": {
            "DEL": {"texts": [C.DEL], "vector": embed(state["del_text"])},
            "KEEP": {"texts": [C.KEEP], "vector": embed(state["keep_text"])},
            "NONE": {"texts": [C.NONE], "vector": embed(NONE_FACT)},
        }}
        json.dump(spec, open(os.path.join(a.out, "spec.json"), "w"))
        res["state"] = state
        res["history_rows"] = m.db.connection.execute("SELECT count(*) FROM history").fetchone()[0]
        res["messages_rows"] = m.db.connection.execute("SELECT count(*) FROM messages").fetchone()[0]

    state = json.load(open(state_path))

    if a.phase == "delete":
        if a.variant == "one":
            res["call"] = "Memory.delete(memory_id)"
            res["result"] = m.delete(state["del_id"])
        elif a.variant == "user":
            res["call"] = "Memory.delete_all(user_id='u_del')"
            res["result"] = m.delete_all(user_id=U_DEL)
        else:
            sys.exit("unknown variant")

    if a.phase in ("verify", "reset"):
        if a.phase == "reset":
            res["call"] = "Memory.reset()"
            m.reset()
        # the tool's own readers
        try:
            g = m.get(state["del_id"])
        except Exception as e:  # not found is reported as an exception by some versions
            g = None
            res["get_DEL_exception"] = repr(e)[:200]
        res["get_DEL_returns_record"] = g is not None
        ga = m.get_all(filters={"user_id": U_DEL}, top_k=1000).get("results", [])
        res["get_all_u_del_count"] = len(ga)
        res["get_all_u_del_has_DEL"] = any(C.DEL in r.get("memory", "") for r in ga)
        s = m.search(state["del_text"], filters={"user_id": U_DEL}, top_k=10).get("results", [])
        res["search_DEL_text_returns_DEL"] = any(C.DEL in r.get("memory", "") for r in s)
        sk = m.search(state["keep_text"], filters={"user_id": U_KEEP}, top_k=10).get("results", [])
        res["search_KEEP_text_returns_KEEP"] = any(C.KEEP in r.get("memory", "") for r in sk)
        gk = m.get_all(filters={"user_id": U_KEEP}, top_k=1000).get("results", [])
        res["get_all_u_keep_count"] = len(gk)
        sn = m.search(NONE_FACT, filters={"user_id": U_KEEP}, top_k=10).get("results", []) + \
            m.search(NONE_FACT, filters={"user_id": U_DEL}, top_k=10).get("results", [])
        res["search_NONE_returns_NONE"] = any(C.NONE in r.get("memory", "") for r in sn)
        h = m.history(state["del_id"])
        res["history_rows_for_DEL_memory"] = [{"event": r["event"], "old_has_DEL": C.DEL in (r["old_memory"] or ""), "new_has_DEL": C.DEL in (r["new_memory"] or "")} for r in h]
        # messages table through Mem0's own internal reader (no public API exists)
        lm = m.db.get_last_messages("user_id=" + U_DEL, limit=10)
        res["messages_via_internal_reader_u_del_count"] = len(lm)
        res["messages_via_internal_reader_u_del_has_DEL"] = any(C.DEL in (r["content"] or "") for r in lm)
        res["tag"] = a.tag
        res["history_rows_total"] = m.db.connection.execute("SELECT count(*) FROM history").fetchone()[0]
        res["messages_rows_total"] = m.db.connection.execute("SELECT count(*) FROM messages").fetchone()[0]

    m.close()
    name = a.phase + (("_" + a.tag) if a.tag else "")
    json.dump(res, open(os.path.join(a.out, name + ".json"), "w"), indent=1, default=str)
    print(json.dumps(res, default=str)[:1100])


if __name__ == "__main__":
    main()
