# "Deleted" is not "gone": what Mem0, Qdrant, LanceDB and Fieldjay keep after you delete a user's data

*Facts checked 2026-12-15. Code and raw results are in this repo; the README has the short version.*

If your AI agent stores customer data in agent memory or a vector database, someone will eventually ask you to delete one person's data. You'll call the tool's delete function, it will return success, and search won't find the record any more.

I wanted to know what was actually left on disk afterwards, so I tested three popular open-source tools, and then my own.

## The test

- **Tools:** Mem0 2.2.1, Qdrant 1.20.3 and LanceDB 0.42.1, all self-hosted in Docker, run on 2026-12-08. Then Fieldjay, the memory tool I'm building, at commit `ed75828`, run on 2026-12-14.
- **Data:** made up. I planted a marker record, deleted it with each tool's normal delete call, restarted, and then scanned every file in the tool's data folder for the marker's text and vector bytes.
- **Controls:** a record I kept (it must be found) and one I never wrote (it must never be found). The never-written marker was never found in any run. The kept record was found in every run, except that after LanceDB compacts a large table its text is stored in an encoded form the scan can't read, even for the kept record; there I relied on the vector scan and LanceDB's own row counts.
- **Repeats:** I ran everything twice. An independent review (an AI agent) re-ran the same script once more: Mem0 and LanceDB matched exactly; Qdrant's counts after the purge varied between runs.
- **Re-runs anywhere:** the whole test also runs on a GitHub-hosted Linux machine, monthly and on demand, and fails if any headline claim stops holding. First green run: 2026-12-14 (UTC), same numbers on every checked claim as my Apple silicon machine.

What's new here isn't the Mem0 finding alone; Mem0 users have already reported it. It's **the same test run on several tools side by side, plus what removed the leftovers in each one, and where nothing short of a full wipe did.**

## Mem0: the delete docs promise erasure, but in self-hosted 2.2.1 the text stays in its history tables

Mem0's delete docs say, as of 2026-12-15:

> "Satisfies user erasure (GDPR/CCPA) without touching the rest of your data."
> — https://docs.mem0.ai/core-concepts/memory-operations/delete

(That page covers both the hosted Platform and the OSS SDK; I tested only self-hosted OSS. Mem0's docs also describe `history()` as an audit trail, so the real tension is an audit-log design next to an erasure promise.)

What I measured in 2.2.1:

- **`delete(memory_id)` copies the old text into Mem0's own `history` table**, marked as deleted. The earlier ADD row keeps a copy too.
- **`history(memory_id)` still returns the deleted text** through the normal API. No disk forensics needed.
- **The raw message stays in the `messages` table** until Mem0's 10-message window pushes it out.
- **`delete_all(user_id)` left the same three rows.**
- **Of the calls I tried (`delete`, `delete_all`, `reset()`), only `reset()` removed them**, and it wipes every user. I did not test `batch_delete` or the async API.

The history write is explicit code (`_delete_memory` stores the old text with `is_deleted=1`), so this isn't a storage accident. The messages left behind by `delete_all` look more like a gap; issue [mem0ai/mem0#7452](https://github.com/mem0ai/mem0/issues/7452) calls it one. Mem0 hasn't said which it is.

I'm not the first to see this. These GitHub issues are open as of 2026-12-15: [mem0ai/mem0#8076](https://github.com/mem0ai/mem0/issues/8076) and [mem0ai/mem0#7452](https://github.com/mem0ai/mem0/issues/7452) (bug reports) and [mem0ai/mem0#6512](https://github.com/mem0ai/mem0/issues/6512) (a feature request for `disable_history`). Others have reproduced it on 2.2.1 in #8076 and #7452. Related pull requests: [mem0ai/mem0#6525](https://github.com/mem0ai/mem0/pull/6525) was closed without a comment on 2026-08-11; [mem0ai/mem0#7455](https://github.com/mem0ai/mem0/pull/7455) was closed automatically by the repo's PR gate; [mem0ai/mem0#8203](https://github.com/mem0ai/mem0/pull/8203) is open. As of 2026-12-15 no Mem0 maintainer has commented on these issues, so I don't know whether they see this as a bug or a design choice.

**If you self-host Mem0:**
- Don't treat `delete` or `delete_all` as erasure of history.
- Watch [mem0ai/mem0#6512](https://github.com/mem0ai/mem0/issues/6512). It asks for a `disable_history` option in the Python SDK (the JS SDK already has `disableHistory`).
- I did not test cleaning `history.db` by hand, so test that yourself before you rely on it.

## Qdrant: deleted points stay until the optimizer runs, and the WAL keeps a copy

- **After delete and restart:** the text and vector were still in segment files and in the write-ahead log (WAL). The WAL is a file where the database first records every change so it can recover from a crash.
- **The vacuum purge has a floor the docs don't mention.** Qdrant's docs say the vacuum optimizer removes marked points once a segment's deleted share passes `deleted_threshold` and it holds at least `vacuum_min_vector_number` points, so lowering both is the obvious lever. The server rejects values below 100 ("must be 100 or larger"), and the optimizer skips segments smaller than that. My 24-point collection was never cleaned.
- **What removed the segment copies:** in an extra test, `default_segment_number=1` merged the segments and removed those copies. It forces a single segment, which can slow search on large collections, so try it on a copy first.
- **The WAL still held a copy in all 5 runs.** That's expected: Qdrant's source describes WAL entries that are "still physically present on disk" but "logically" deleted. In one extra test, the copy was gone after about 150 MB of unrelated writes.
- **Qdrant 1.20.4 came out on 2026-12-15** (one listed fix, for cluster consensus). I re-ran the Qdrant tests on it once the same day: the text and vector stayed in segment files and the WAL after delete and after purge, and the server still rejects vacuum values below 100. The number of segment copies differed slightly from 1.20.3, after the delete as well as after the purge. The extra tests were not re-run on 1.20.4.

## LanceDB: old versions keep the row until you clean them up

- **What stays:** LanceDB keeps older table versions so you can "time travel". After a delete, those versions still returned the row.
- **What works:** `table.optimize(cleanup_older_than=timedelta(0))`. LanceDB warns this breaks any other reader or writer still using an older version of the table, so run it only when nothing else is using it.
- **The catch:** on a table that was already compacted into one file, you also need to pass `compaction_options={"materialize_deletions_threshold": 0.0}` to `optimize()` (the share of deleted rows in a file that triggers a rewrite; default 0.1, i.e. 10%). Without it, the row stayed on disk.
- **LanceDB's docs say so directly:** "Deletion does not imply immediate physical erasure of every stored copy of the data."

## Fieldjay: my own tool, same test

I built this test while building Fieldjay, a memory engine for AI agents (one Rust binary plus SQLite). Its delete is meant to remove the text from disk, so it seemed only fair to run it through the same test. Weigh this section knowing I wrote both.

I built the test scripts and this write-up with help from AI coding agents (Claude). Every number here comes from the scripts and raw results in this repo, which anyone can re-run.

- **Normal run:** after `delete`, the prompt text was gone from its database file, and the same held with 5,000 filler prompts. The command compacts the file (`VACUUM`) and empties SQLite's write-ahead log itself, so there is no separate purge step.
- **Where it failed:** with another connection holding a read open during the delete, the text stayed in the file (2 copies). The tool said so, exited with an error and asked to run the command again. After the reader closed, the text was gone.
- **What it doesn't cover:** reminder text is never deleted by that command; only the prompt channel was tested; and copies outside the tool (your agent's own transcripts, what was already sent to the model provider, backups) were not tested.

## What this does not show

- One machine and one setup per tool. Other versions or settings may behave differently.
- A stand-in model, not a real LLM. A real model may create more copies, such as summaries or entity rows.
- Hosted services (Mem0 Platform, Qdrant Cloud and others) were not tested.
- Free disk space, backups, snapshots and logs were not scanned. In a side test with SQLite's `secure_delete` setting off, deleted text stayed in unused pages inside Mem0's own SQLite files.

## The point

Qdrant's docs say a delete "marks it as deleted", and LanceDB's say deletion "does not imply immediate physical erasure". Qdrant and LanceDB behave as their docs describe. For Mem0, the history is written by explicit code, but its delete page promises erasure, and Mem0 hasn't said which is intended. And even a tool built to erase, like mine, has a case where it can't.

That's the real lesson: **"deleted" in the app and "gone from disk" are different things, and getting from one to the other takes extra steps that differ for each tool.** If you have promised customers, or an auditor, that their data is deleted, it's worth checking which of those two you can actually prove.

## Tell me what you found

If you've had to prove a deletion to a customer, auditor or bank, I'd like to hear how you did it. If your results differ from mine, or you want another tool tested, open an issue in this repo.

Sources (read 2026-12-14, re-checked 2026-12-15): docs.mem0.ai delete page (live fetch); qdrant.tech optimizer docs and docs.lancedb.com delete page; Qdrant v1.20.3 source (`lib/shard/src/wal.rs`, `config_diff.rs`) and Mem0 v2.2.1 source (`mem0/memory/main.py`); GitHub issue and PR states via `gh`; versions via `pip index versions` and `gh release list`.
