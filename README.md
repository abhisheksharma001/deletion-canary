# deletion-canary

A small, reproducible test of what stays on disk after you delete a record in **Mem0 2.2.1**, **Qdrant 1.20.3** and **LanceDB 0.42.1**.

## How it works

1. **Plant** two records in each tool, plus filler rows: a canary to delete (`DEL`) and a record to keep (`KEEP`). A third marker (`NONE`) is never written.
2. **Delete** `DEL` with the tool's own delete call, then restart the tool.
3. **Scan** every file in the tool's data folder for the canary's text and vector bytes.
4. **Purge** with the tool's documented clean-up call, then scan again.

A run counts only if `NONE` is never found and `KEEP` is found before the delete. After the purge, `KEEP` is expected only where the store still holds it. Where the text scan can't read even `KEEP` (LanceDB after compaction), the run is marked blind and judged by the vector scan and the tool's own row counts. All data is made up.

## Results (measured 2026-12-08)

| Tool | What a normal delete left on disk | What removed it |
|---|---|---|
| Qdrant 1.20.3 | Text and vector in segment files and the WAL. Reads and search no longer returned the record. | `default_segment_number=1` removed the segment copies†. The documented vacuum skips segments under 100 points. The WAL copy stayed in every run; in one extra test† it was gone after about 150 MB of unrelated writes. |
| Mem0 2.2.1 | Text in its SQLite `history` and `messages` tables. `history()` still returns it. Same after `delete_all(user_id)`. | Of `delete`, `delete_all` and `reset()`, only `reset()`, which wipes every user. `batch_delete` and the async API were not tested. |
| LanceDB 0.42.1 | The row in its data file and in older table versions. | `optimize(cleanup_older_than=timedelta(0))`. On an already-compacted table†, also pass `compaction_options={"materialize_deletions_threshold": 0.0}` to `optimize()`. |

† These come from the extra review tests in `extra/`, run separately from `run_all.sh`. See `extra/README.md`.

Re-verified on 2026-12-14 from a fresh clone of this repo: `run_all.sh` and every command in `extra/` ran without changes; Mem0 and LanceDB matched exactly, Qdrant varied as described below.

Raw output is in `results/`, and `results/summary.json` is the table the scripts print. The repeat-run comparison is in `results/pass1_vs_pass2_comparison.txt`. Pass-1 raw files are not included, so `common/compare_passes.py` needs a second run to compare against.

## Run it

You need only Docker. No packages are installed on your machine, but the run builds and pulls about 2 GB of Docker images.

```bash
./run_all.sh     # builds 3 pinned, hash-checked images, pulls qdrant/qdrant:v1.20.3, runs all tests
./cleanup.sh     # removes what this test created (see below)
```

- `./cleanup.sh` removes the `dcanary-*` containers, volumes and network, the three `dcanary-*` images, and the `qdrant/qdrant:v1.20.3` image (if you had that image before, it is removed too).
- Test containers have no internet access (`--network none`, or an internal Docker network) and get no host environment variables.
- Test databases are written to `data/`. Delete that folder by hand when you're done.

## What this does not show

- One machine and one setup per tool. Other versions and settings may differ.
- A stand-in model (`common/stub_llm.py`), not a real LLM. A real model may create more copies.
- Hosted services (Mem0 Platform, Qdrant Cloud and others) were not tested.
- Free disk blocks, backups, snapshots and logs were not scanned.
- Qdrant's segment counts vary between runs, mostly after the purge (in one re-run, also the kept record's counts before it). The WAL copy did not vary.
- Qdrant and LanceDB behave as documented. For Mem0, the vendor has not said whether this is intended.

## Related reports

- Mem0 issues #8076 and #7452 report the history and message retention and have independent reproductions. #6512 is a feature request for a `disable_history` option.

## License

MIT, see LICENSE.
