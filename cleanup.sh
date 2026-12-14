#!/usr/bin/env bash
# Removes ONLY what this experiment created (explicit names, no prune).
# The base images python:3.12-slim and rust:1.95-trixie are NOT touched.
set +e
docker ps -a --format '{{.Names}}' | grep '^dcanary-' | xargs -r docker rm -f
docker volume ls -q | grep '^dcanary-vol-' | xargs -r docker volume rm
docker rmi dcanary-mem0:1 dcanary-qdrantclient:1 dcanary-lancedb:1 dcanary-fieldjay:1 qdrant/qdrant:v1.20.3
docker network rm dcanary-net
# Docker's build cache (the pip install and cargo build steps, about 1 GB) is NOT touched; `docker builder prune` clears it, other projects' unused cache too.
# The data/ folder (about 7 MB of test databases that contain the made-up canary text) is left for you to inspect or delete by hand.
