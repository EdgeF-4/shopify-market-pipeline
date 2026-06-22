#!/usr/bin/env sh
# Container entrypoint: prepare the schema, run one offline ingest and transform
# pass over the seed data, then serve the read API and the static dashboard.
set -e

echo "[entrypoint] migrating schema"
python -m pipeline.cli init

echo "[entrypoint] ingesting seed payloads from all sources"
python -m pipeline.cli ingest --all

echo "[entrypoint] transforming staging into the modeled table"
python -m pipeline.cli transform

echo "[entrypoint] serving read API and dashboard on ${SMP_API_HOST:-0.0.0.0}:${SMP_API_PORT:-8099}"
exec python -m pipeline.cli serve
