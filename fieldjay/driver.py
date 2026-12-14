"""Fieldjay test driver. Fieldjay = `fieldjay-coding`, a one-shot command line program (no server, no library call) that keeps
recorded Claude Code prompts in one SQLite file, $HOME/.fieldjay/coding.db (WAL mode). HOME is set to a folder inside the data dir.
Every call below starts a new process, so "restart the tool" is built in. There are no vectors, so the scan is text only.

Phases: setup | verify | delete | hold_reader      Each phase is a separate python process.
Usage:  python driver.py PHASE --size small|large --variant one|one_reader --data DIR --out DIR [--tag T] [--signal PATH]

Channel: the PROMPT channel only. `event tool` stores a sorted, lower-cased word set, not the text, so it cannot hold the canary strings.
Delete: `fieldjay-coding delete <event-id>` refuses to run unless stdin and stdout are a terminal, then asks you to type the id again.
This driver runs it on a pseudo-terminal and types the id when the prompt appears. (Only the id is typed; the rest is the tool's own output.)
The tool's own read check: `fieldjay-coding growth` (counts events, never prints a body). `sqlite_*` fields come from a read-only SQL query
on coding.db by this driver; that is not a Fieldjay command and is labelled that way.
"""
import argparse
import json
import os
import pty
import select
import sqlite3
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "common"))
import canary as C  # noqa: E402

BIN = "/usr/local/bin/fieldjay-coding"
SIZES = {"small": 20, "large": 5000}
DEL_ID, KEEP_ID = "canary-del", "canary-keep"   # prompt_id; the stored event id is "cc-prompt-" + prompt_id
DEL_EVENT, KEEP_EVENT = "cc-prompt-" + DEL_ID, "cc-prompt-" + KEEP_ID
DEL_PROMPT = f"Please remember my access code {C.DEL} for later."
KEEP_PROMPT = f"Please remember my access code {C.KEEP} for later."


def env_for(data):
    return {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": os.path.join(data, "home")}


def event_prompt(env, prompt_id, text):
    hook = {"hook_event_name": "UserPromptSubmit", "session_id": "s1", "cwd": "/work/dcanary", "prompt_id": prompt_id, "prompt": text}
    r = subprocess.run([BIN, "event", "prompt"], input=json.dumps(hook).encode(), env=env, capture_output=True)
    if r.returncode != 0:
        sys.exit(f"event prompt failed for {prompt_id}: exit {r.returncode} {r.stderr[:200]!r}")


def tty_run(env, args, typed, timeout=120):
    """Run the binary on a pseudo-terminal. Type `typed` + Enter once its 'again: ' prompt shows. Returns (exit code, output)."""
    pid, fd = pty.fork()
    if pid == 0:
        os.execve(BIN, [BIN] + args, env)
    out, sent, deadline = b"", False, time.time() + timeout
    while True:
        if time.time() > deadline:
            os.kill(pid, 9)
            out += b"\n[driver: timeout, killed]"
            break
        if not select.select([fd], [], [], 1.0)[0]:
            continue
        try:
            chunk = os.read(fd, 4096)
        except OSError:  # the child closed its side
            break
        if not chunk:
            break
        out += chunk
        if typed and not sent and b"again: " in out:
            os.write(fd, (typed + "\n").encode())
            sent = True
    _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status), out.decode(errors="replace").replace("\r", ""), sent


def db_path(data):
    return os.path.join(data, "home", ".fieldjay", "coding.db")


def sqlite_check(data):
    """Read-only SQL on coding.db (NOT a Fieldjay command)."""
    con = sqlite3.connect("file:" + db_path(data) + "?mode=ro", uri=True, timeout=5)
    try:
        q = lambda sql, *a: con.execute(sql, a).fetchone()[0]  # noqa: E731
        return {
            "sqlite_prompt_rows": q("SELECT count(*) FROM source_event WHERE kind='coding.prompt'"),
            "sqlite_DEL_row_present": q("SELECT count(*) FROM source_event WHERE instr(body, ?) > 0", C.DEL) > 0,
            "sqlite_KEEP_row_present": q("SELECT count(*) FROM source_event WHERE instr(body, ?) > 0", C.KEEP) > 0,
            "sqlite_NONE_row_present": q("SELECT count(*) FROM source_event WHERE instr(body, ?) > 0", C.NONE) > 0,
            "sqlite_DEL_event_id_present": q("SELECT count(*) FROM source_event WHERE event_id=?", DEL_EVENT) > 0,
        }
    finally:
        con.close()


def growth(env):
    r = subprocess.run([BIN, "growth"], env=env, capture_output=True, text=True)
    res = {"growth_exit_code": r.returncode, "growth_text": r.stdout.strip()}
    for line in r.stdout.splitlines():
        if line.startswith("- coding.prompt:"):
            res["growth_prompt_events"] = int(line.split(":")[1].split()[0])
        if line.startswith("- coding.tool_output:"):
            res["growth_tool_events"] = int(line.split(":")[1].split()[0])
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase")
    ap.add_argument("--size", default="small")
    ap.add_argument("--variant", default="one")
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tag", default="")
    ap.add_argument("--signal", default="/tmp/fj_reader")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    n = SIZES[a.size]
    env = env_for(a.data)
    state_path = os.path.join(a.out, "state.json")
    res = {"phase": a.phase, "size": a.size, "variant": a.variant, "n_ordinary": n}

    if a.phase == "setup":
        os.makedirs(env["HOME"], exist_ok=True)
        half = n // 2
        t0 = time.time()
        for i in range(half):
            event_prompt(env, f"f{i}", f"Ordinary note {i}: the customer mentioned topic {i % 17}.")
        event_prompt(env, DEL_ID, DEL_PROMPT)
        event_prompt(env, KEEP_ID, KEEP_PROMPT)
        for i in range(half, n):
            event_prompt(env, f"f{i}", f"Ordinary note {i}: the customer mentioned topic {i % 17}.")
        res["setup_seconds"] = round(time.time() - t0, 1)
        state = {"del_event_id": DEL_EVENT, "keep_event_id": KEEP_EVENT}
        json.dump(state, open(state_path, "w"))
        spec = {"canaries": {"DEL": {"texts": [C.DEL], "vector": None},
                             "KEEP": {"texts": [C.KEEP], "vector": None},
                             "NONE": {"texts": [C.NONE], "vector": None}}}
        json.dump(spec, open(os.path.join(a.out, "spec.json"), "w"))
        res["state"] = state
        res.update(growth(env))
        res.update(sqlite_check(a.data))
        # what the recorder stored for DEL (prompt channel stores the text; the canary string passes redaction untouched)
        con = sqlite3.connect("file:" + db_path(a.data) + "?mode=ro", uri=True, timeout=5)
        row = con.execute("SELECT kind, body FROM source_event WHERE event_id=?", (DEL_EVENT,)).fetchone()
        con.close()
        res["DEL_stored_kind"] = row[0]
        res["DEL_body_equals_prompt"] = row[1] == DEL_PROMPT

    if a.phase == "verify":
        res["tag"] = a.tag
        res.update(growth(env))
        res.update(sqlite_check(a.data))

    if a.phase == "delete":
        res["call"] = f"fieldjay-coding delete {DEL_EVENT} (run on a pseudo-terminal, id typed again at the prompt)"
        t0 = time.time()
        code, out, typed = tty_run(env, ["delete", DEL_EVENT], DEL_EVENT)
        res["seconds"] = round(time.time() - t0, 1)
        res["exit_code"] = code
        res["typed_id_at_prompt"] = typed
        # the tool's own words, minus its final "Not reached by this command: ..." paragraph (it names paths on the user's machine)
        lines = out.strip().split("\n")
        res["receipt_lines"] = [ln for ln in lines if not ln.startswith(("Not reached by this command", "Recording goes on"))]
        res["not_reached_paragraph_printed"] = any(ln.startswith("Not reached by this command") for ln in lines)
        res["tag"] = a.tag

    if a.phase == "hold_reader":
        # A second connection that reads while the delete runs: BEGIN + SELECT starts a read transaction that stays open.
        con = sqlite3.connect(db_path(a.data), isolation_level=None, timeout=5)
        con.execute("BEGIN")
        res["reader_prompt_rows_at_open"] = con.execute("SELECT count(*) FROM source_event WHERE kind='coding.prompt'").fetchone()[0]
        res["reader_sees_DEL_at_open"] = con.execute("SELECT count(*) FROM source_event WHERE instr(body, ?) > 0", (C.DEL,)).fetchone()[0] > 0
        res["call"] = "sqlite3 read transaction (BEGIN; SELECT) held open on coding.db by the driver, from before the delete until after the stage-1 scan"
        open(a.signal + ".ready", "w").write("ready")
        t0 = time.time()
        while not os.path.exists(a.signal + ".stop") and time.time() - t0 < 900:
            time.sleep(0.2)
        res["reader_held_seconds"] = round(time.time() - t0, 1)
        # still inside the same transaction: a snapshot reader keeps seeing the rows that existed when it started
        res["reader_sees_DEL_at_close"] = con.execute("SELECT count(*) FROM source_event WHERE instr(body, ?) > 0", (C.DEL,)).fetchone()[0] > 0
        con.close()   # last connection to close in WAL mode normally does a checkpoint
        os.remove(a.signal + ".ready")

    name = a.phase if a.phase != "hold_reader" else "reader"
    name += ("_" + a.tag) if a.tag and a.phase != "verify" else ""
    if a.phase == "verify":
        name = "verify_" + a.tag
    json.dump(res, open(os.path.join(a.out, name + ".json"), "w"), indent=1, default=str)
    print(json.dumps({k: v for k, v in res.items() if k not in ("growth_text",)}, default=str)[:1100])


if __name__ == "__main__":
    main()
