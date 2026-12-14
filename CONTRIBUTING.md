# Contributing

Two kinds of contribution help most:

1. **Results that differ from the README.** Open a "My results differ" issue with your tool version, settings, OS/CPU and the `results/` folder from your run.
2. **A new tool.** Check the open `add-tool` issues first (a 👍 on one tells us what to test next), then follow the steps below.

## How to add a tool

Copy the layout of an existing tool folder. `fieldjay/` is the smallest; `mem0/` shows a Python library.

| File | What it does |
|---|---|
| `<tool>/Dockerfile` | Builds the tool at an exact version. Python packages: pin `name==version` with `--hash` for every file PyPI publishes for that version, so it builds on ARM and x86-64. Other images: pin by digest. |
| `<tool>/driver.py` | One process per phase: `setup` plants filler rows, `DEL` and `KEEP` (never `NONE`; markers are in `common/canary.py`) and writes `spec.json`; `verify` asks the tool's own read/search calls whether `DEL` is still returned; `delete` uses the tool's own delete call; `purge` (if the tool documents one) runs its clean-up. |
| `<tool>/run_in_container.sh` | Runs the phases in order and calls `common/scan.py` after each stage (`stage0_before_delete`, `stage1_after_delete`, `stage2_after_...`). Restart the tool between delete and the stage-1 scan. |
| `<tool>/run.sh`, `<tool>/run_matrix.sh` | Start the container with `--network none` (or the internal `dcanary-net`), no host environment variables, only this folder mounted. |

Then wire it in:

- `run_all.sh`: build the image and run the matrix (follow the `want <tool>` pattern).
- `cleanup.sh`: add the image name.
- `common/summarize.py`: add the exact version string to `VERSIONS`.
- `common/check_claims.py`: add a check only for what your README row claims.
- `README.md`: one results row, with the date measured, and every limit under "What this does not show".

A run counts only if `NONE` is never found and `KEEP` is found before the delete. Commit the `results/` folders your run produced.

## Rules

- Made-up data only. No real personal data, keys or logs.
- Every claim names an exact version and points to a raw result file.
- Report what you measured, not what the tool should do. If a vendor documents the behaviour, say so.
