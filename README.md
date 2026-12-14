# deletion-canary

A small, reproducible test of what stays on disk after you delete a record in **Mem0 2.2.1**, **Qdrant 1.20.3** and **LanceDB 0.42.1**.

## How it works

1. **Plant** three records in each tool: a canary to delete (`DEL`), a record to keep (`KEEP`), and a marker that is never written (`NONE`).
2. **Delete** `DEL` with the tool's own delete call, then restart the tool.
3. **Scan** every file in the tool's data folder for the canary's text and vector bytes.
4. **Purge** with the tool's documented clean-up call, then scan again.

A run counts only if `KEEP` is found and `NONE` never is. All data is made up.

## Results (measured 2026-12-08)

| Tool | What a normal delete left on disk | What removed it |
|---|---|---|
| Qdrant 1.20.3 | Text and vector in segment files and the WAL. Reads and search no longer returned the record. | `default_segment_number=1` removed the segment copies. The documented vacuum skips segments under 100 points. The WAL copy stayed until about 150 MB of later writes. |
| Mem0 2.2.1 | Text in its SQLite `history` and `messages` tables. `history()` still returns it. Same after `delete_all(user_id)`. | Only `reset()`, which wipes every user. |
| LanceDB 0.42.1 | The row in its data file and in older table versions. | `optimize(cleanup_older_than=timedelta(0))`. On an already-compacted table, also `materialize_deletions_threshold=0.0`. |

Raw output is in `results/`, and `results/summary.json` is the table the scripts print. The repeat-run comparison is in `results/pass1_vs_pass2_comparison.txt`. Pass-1 raw files are not included, so `common/compare_passes.py` needs a second run to compare against.

## Run it

You need only Docker. Nothing is installed on your machine.

```bash
./run_all.sh     # builds 3 pinned, hash-checked images, pulls qdrant/qdrant:v1.20.3, runs all tests
./cleanup.sh     # removes only what this test created (names start with dcanary-)
```

- Test containers have no internet access (`--network none`, or an internal Docker network) and get no host environment variables.
- Test databases are written to `data/`. Delete that folder by hand when you're done.

## What this does not show

- One machine and one setup per tool. Other versions and settings may differ.
- A stand-in model (`common/stub_llm.py`), not a real LLM. A real model may create more copies.
- Hosted services (Mem0 Platform, Qdrant Cloud and others) were not tested.
- Free disk blocks, backups, snapshots and logs were not scanned.
- Qdrant's counts after the purge varied between runs. The WAL copy did not.
- These behaviours are mostly as the tools were designed. Qdrant and LanceDB document that a delete first only marks data as deleted.

## Related reports

- Mem0 issues #8076, #7452 and #6512 report the history and message retention, with independent reproductions.

## License

MIT, see LICENSE.
