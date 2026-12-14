# extra/: additional tests behind the "what removed it" column

These scripts come from an independent review that re-ran the experiment on 2026-12-08. They are separate from `run_all.sh` and are not run by it. The main README's "what removed it" column relies on them. Their output from that review is in `extra/results/`.

All commands run from the repo root. First run `./run_all.sh` once, so the Docker images exist (`dcanary-qdrantclient:1`, `dcanary-lancedb:1`, `dcanary-mem0:1`, `qdrant/qdrant:v1.20.3`).

**Verified in this layout on 2026-12-14** (fresh clone, all commands below ran unchanged and matched `extra/results/`). The scripts were written for the review's folder layout; for this repo only the paths were changed (`/work/rerun/...` is now `/work/...`), and in `qx_run.sh` the names `dcrev-*` became `dcanary-*`, so `./cleanup.sh` also covers them. The checked-in results come from the original layout.

## Qdrant: merge route and WAL churn

- `qx_run.sh`: small collection, delete one point, then (a) set `default_segment_number=1` so the optimizer merges the segments, (b) write about 150 MB of unrelated points so the WAL rotates, (c) delete the whole collection. Scans the storage volume after each step.
- `qx_ops.py`: helper that `qx_run.sh` calls for the merge, churn, drop-collection and info steps. Not meant to be run alone.

```bash
./extra/qx_run.sh        # writes extra/results/qx/ ; removes its own container and volume at the end
```

## LanceDB: compacted table and `materialize_deletions_threshold`

Each script builds a 5,000-row table with a `DEL` row and a `KEEP` row, deletes `DEL`, calls `optimize()`, and scans the raw bytes of every file. The folder argument is scratch space inside the container; the script deletes it first. The `nocomp` variant stores the text column uncompressed so the byte scan can read text after compaction.

- `lx_probe.py`: table with many small files; delete, then `optimize(cleanup_older_than=timedelta(0))`. Variants `default` and `nocomp`.
- `lx_precompact.py`: same, but the table is compacted into one file before the delete. Plain `optimize(cleanup_older_than=timedelta(0))`.
- `lx_precompact_thr0.py`: same as `lx_precompact.py`, but the final call also passes `compaction_options={"materialize_deletions_threshold": 0.0}`.

```bash
docker run --rm --network none -v "$PWD":/work dcanary-lancedb:1 python -I /work/extra/lx_probe.py default /tmp/lx_default
docker run --rm --network none -v "$PWD":/work dcanary-lancedb:1 python -I /work/extra/lx_probe.py nocomp /tmp/lx_nocomp
docker run --rm --network none -v "$PWD":/work dcanary-lancedb:1 python -I /work/extra/lx_precompact.py nocomp /tmp/lx_precompact_nocomp
docker run --rm --network none -v "$PWD":/work dcanary-lancedb:1 python -I /work/extra/lx_precompact_thr0.py nocomp /tmp/lx_precompact_thr0_nocomp
```

Each writes one JSON file into `extra/results/` (`lx_default.json`, `lx_nocomp.json`, `lx_precompact_nocomp.json`, `lx_precompact_thr0_nocomp.json`).

## Mem0: SQLite `secure_delete` off

- `m0_nosecure.py`: runs the normal `mem0/driver.py` with `PRAGMA secure_delete=OFF` set on every SQLite connection. The `python:3.12-slim` SQLite zeroes deleted rows; many other builds do not.
- `m0_run_in_container.sh`: the small / one-memory / tail-0 Mem0 run, using that wrapper. Scans before the delete, after the delete and restart, and after `reset()`.

```bash
docker run --rm --network none -v "$PWD":/work dcanary-mem0:1 bash /work/extra/m0_run_in_container.sh
```

Writes `extra/results/m0_small_one_nosecure/`.
