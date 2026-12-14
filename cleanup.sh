#!/usr/bin/env bash
# Removes ONLY what this experiment created (explicit names; the one prune is filtered to this test's own Fieldjay build steps).
# python:3.12-slim was already on the machine and is NOT touched.
set +e
docker ps -a --format '{{.Names}}' | grep '^dcanary-' | xargs -r docker rm -f
docker volume ls -q | grep '^dcanary-vol-' | xargs -r docker volume rm
docker rmi dcanary-mem0:1 dcanary-qdrantclient:1 dcanary-lancedb:1 dcanary-fieldjay:1 qdrant/qdrant:v1.20.3
docker network rm dcanary-net
# Docker keeps the Fieldjay build steps (git clone, cargo build, copy) in its build cache. This removes only those, matched by their command text.
# The Rust base image layers (about 2 GB) stay in the cache with everything else; `docker builder prune` clears the whole cache, other projects' too.
docker buildx prune -f --filter 'description~=fieldjay-coding|memory-kingdom' >/dev/null
# The data/ folder (about 7 MB of test databases that contain the made-up canary text) is left for you to inspect or delete by hand.
