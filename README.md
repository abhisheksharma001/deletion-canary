# deletion-canary

[![Re-verify](https://github.com/abhisheksharma001/deletion-canary/actions/workflows/reverify.yml/badge.svg)](https://github.com/abhisheksharma001/deletion-canary/actions/workflows/reverify.yml)

**You called `delete()`. Is the data gone?**

A small, reproducible Docker test of what stays on disk after you delete a record in **Mem0 2.2.1**, **Qdrant 1.20.3**, **LanceDB 0.42.1** and **Fieldjay** (commit `ed75828`).

**Short answer, for these versions and settings:** in Mem0, Qdrant and LanceDB, a normal delete left the deleted text on disk, even though reads and search stopped returning it. In Mem0, the deleted text is still returned by its own `history()` call. Fieldjay's delete removed the text in a normal run, but not while another program had its database open.

```python
# Simplified from mem0/driver.py (Mem0 2.2.1, local Qdrant + SQLite history)
m.delete(memory_id)          # delete the canary record
# ...restart...
m.get(memory_id)             # -> nothing
m.search("...", filters=...) # -> canary not returned
m.history(memory_id)         # -> 2 rows, both still holding the deleted text:
                             #    ADD    (new_memory = deleted text)
                             #    DELETE (old_memory = deleted text)
```

Raw output for that run: `results/mem0_small_one_tail0/verify_after_restart.json`.

The full write-up, tool by tool, is in [POST.md](POST.md).

## Why this exists

This test came out of building Fieldjay, a memory engine for AI agents. Fieldjay's delete is meant to remove the text from disk, not just hide it from search. Before saying that in public, I wanted to know what "delete" does in the tools people already use, and to check it by scanning the files rather than by reading the docs. I couldn't find a test that did that, so I wrote one, then ran it on Fieldjay too.

## How it works

1. **Plant** two records in each tool, plus filler rows: a canary to delete (`DEL`) and a record to keep (`KEEP`). A third marker (`NONE`) is never written.
2. **Delete** `DEL` with the tool's own delete call, then restart the tool.
3. **Scan** every file in the tool's data folder for the canary's text and vector bytes.
4. **Purge** with the tool's documented clean-up call, then scan again.

A run counts only if `NONE` is never found and `KEEP` is found before the delete. After the purge, `KEEP` is expected only where the store still holds it. Where the text scan can't read even `KEEP` (LanceDB after compaction), the run is marked blind and judged by the vector scan and the tool's own row counts. All data is made up.

Fieldjay differs in three ways. It is a command line program, so every command is a new process and there is no separate restart. Its `delete` command compacts the file itself, so there is no separate purge step; the reader test adds a rerun of `delete` instead. It stores no vectors, so only the text scan applies.

## Results (measured 2026-12-08; the Fieldjay row 2026-12-14)

| Tool | What a normal delete left on disk | What removed it |
|---|---|---|
| Qdrant 1.20.3 | Text and vector in segment files and the WAL. Reads and search no longer returned the record. | `default_segment_number=1` removed the segment copies†. The documented vacuum skips segments under 100 points. The WAL copy stayed in every run; in one extra test† it was gone after about 150 MB of unrelated writes. |
| Mem0 2.2.1 | Text in its SQLite `history` and `messages` tables. `history()` still returns it. Same after `delete_all(user_id)`. | Of `delete`, `delete_all` and `reset()`, only `reset()`, which wipes every user. `batch_delete` and the async API were not tested. |
| LanceDB 0.42.1 | The row in its data file and in older table versions. | `optimize(cleanup_older_than=timedelta(0))`. On an already-compacted table†, also pass `compaction_options={"materialize_deletions_threshold": 0.0}` to `optimize()`. |
| Fieldjay, commit `ed75828` (measured 2026-12-14) | Nothing found in a normal run: the prompt text was gone from `coding.db` (the only file left), and the tool's `growth` count dropped by one. Same with 5,000 filler prompts. With another connection holding a read open during the delete, the text stayed in `coding.db` (2 copies); the tool said the file was not compacted and exited 1. | The tool's own `delete <event-id>` command, which compacts the file (`VACUUM`) and empties the write-ahead log. In the reader test, closing the reader and rerunning the same command left no text. |

† These come from the extra review tests in `extra/`, run separately from `run_all.sh`. See `extra/README.md`.

Fieldjay is built by the same author as this test, so weigh its row with that in mind.

Re-verified on 2026-12-14 from a fresh clone of this repo, before Fieldjay was added: `run_all.sh` and every command in `extra/` ran without changes; Mem0 and LanceDB matched exactly, Qdrant varied as described below.

The whole test also re-runs on a GitHub-hosted Linux x86-64 machine (`.github/workflows/reverify.yml`), monthly and on demand. It fails if any headline claim above stops holding; `common/check_claims.py` lists the checks. First green run: 2026-12-14 (UTC), all 16 runs valid and every claim held, with the same numbers on every checked claim as the original ARM (Apple silicon) machine. The extra tests in `extra/` only have to finish there; their numbers are not checked.

Qdrant 1.20.4 was released on 2026-12-15. The Qdrant tests were re-run on it once that day, with the image tag changed and nothing else: every Qdrant claim above held, and all 5 runs were valid. Segment copy counts differed slightly from 1.20.3, also after the delete. The `extra/` tests were not re-run on 1.20.4. The pinned version here stays 1.20.3. Comparison: `results/qdrant_v1203_vs_v1204.txt`.

Raw output is in `results/`, and `results/summary.json` is the table the scripts print. The repeat-run comparison is in `results/pass1_vs_pass2_comparison.txt`. Pass-1 raw files are not included, so `common/compare_passes.py` needs a second run to compare against.

## Run it

You need only Docker. No packages are installed on your machine, but the run builds and pulls about 2 GB of Docker images. Fieldjay's build adds a Rust image (about 0.6 GB to download, 2.2 GB unpacked) and needs the internet to clone its repository from GitHub and download Rust crates; its test runs do not.

```bash
./run_all.sh     # builds 4 images (3 pinned, hash-checked Python images, and Fieldjay from a pinned commit), pulls qdrant/qdrant:v1.20.3, runs all tests
./run_all.sh fieldjay   # one tool only: qdrant, mem0, lancedb or fieldjay
./cleanup.sh     # removes what this test created (see below)
```

- `./cleanup.sh` removes the `dcanary-*` containers, volumes and network, the four `dcanary-*` images, and the `qdrant/qdrant:v1.20.3` image (if you had that image before, it is removed too). It does not touch Docker's build cache, where the pip install and Fieldjay build steps stay (about 1 GB). `docker builder prune` clears that, along with any other unused build cache.
- Test containers have no internet access (`--network none`, or an internal Docker network) and get no host environment variables.
- Test databases are written to `data/`. Delete that folder by hand when you're done.

## What this does not show

- One machine and one setup per tool. Other versions and settings may differ.
- A stand-in model (`common/stub_llm.py`), not a real LLM. A real model may create more copies.
- Hosted services (Mem0 Platform, Qdrant Cloud and others) were not tested.
- Free disk blocks, backups, snapshots and logs were not scanned.
- Qdrant's segment counts vary between runs, mostly after the purge (in one re-run, also the kept record's counts before it). The WAL copy did not vary.
- Qdrant and LanceDB behave as documented. For Mem0, the vendor has not said whether this is intended.
- Fieldjay: only the prompt channel was tested. Its tool-output channel stores a sorted, lower-cased word set instead of the text, so a scan for the upper-case canary text would not see it there.
- Fieldjay: the text of reminders is never deleted by its `delete` command. That was not tested.
- Fieldjay stores no vectors, so only the text scan applies. The tool has no command that prints a prompt: "no longer returned" rests on the `growth` event count and on a read-only SQL query by the test driver.
- Fieldjay's `delete` needs a terminal, so the test runs it on a pseudo-terminal and types the event id when the tool asks for it.
- Fieldjay's `delete` lists what it cannot reach: Claude Code's own session transcripts, the copy already sent to the model provider, and backups. None of that was tested.
- In the Fieldjay reader test, closing the reader was enough for SQLite's own checkpoint on close to clear the text before the rerun, so the rerun's own effect was not separated. A reader that ends its read but stays connected was not tested.
- Fieldjay: run in Docker on one macOS host (a Linux container with the folder bind-mounted from macOS) and on the GitHub-hosted Linux machine, with the same checked counts. Not run natively on macOS.

## Related reports

- Mem0 issues [mem0ai/mem0#8076](https://github.com/mem0ai/mem0/issues/8076) and [mem0ai/mem0#7452](https://github.com/mem0ai/mem0/issues/7452) report the history and message retention and have independent reproductions. [mem0ai/mem0#6512](https://github.com/mem0ai/mem0/issues/6512) is a feature request for a `disable_history` option.

## Found something different? Want another tool tested?

Open a "My results differ" issue with your tool version, settings and the `results/` folder from your run. Results that disagree with this table are the most useful ones.

Next tools are picked by 👍 on the open [`add-tool` issues](https://github.com/abhisheksharma001/deletion-canary/issues?q=is%3Aissue+is%3Aopen+label%3Aadd-tool). To add one yourself, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Who made this

Abhishek Sharma ([GitHub](https://github.com/abhisheksharma001)). I'm building [Fieldjay](https://github.com/abhisheksharma001/memory-kingdom). For questions, corrections or a chat about deleting data from AI agent memory, open an issue here.

The scripts and text were written with help from AI coding agents (Claude). Every result comes from the scripts and raw output in this repo.

## License

MIT, see LICENSE.
