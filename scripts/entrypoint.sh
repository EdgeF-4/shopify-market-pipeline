#!/usr/bin/env sh
# Container entrypoint: prepare the schema, run one offline ingest and transform
# pass over the seed data, then serve the read API and the static dashboard.
set -u

fail() {
  printf '[entrypoint] failed: %s\nNext: %s\n' "$1" "$2" >&2
  exit 1
}

python_command=${SMP_PYTHON:-python}
if ! command -v "$python_command" >/dev/null 2>&1; then
  fail \
    "Python is unavailable as '$python_command'" \
    "restore the complete runtime image or set SMP_PYTHON to its executable, then restart the container"
fi

echo "[entrypoint] migrating schema"
"$python_command" -m pipeline.cli init || fail \
  "schema migration stopped" \
  "follow the pipeline error above, then restart the container"

echo "[entrypoint] ingesting seed payloads from all sources"
"$python_command" -m pipeline.cli ingest --all || fail \
  "seed ingestion stopped" \
  "follow the pipeline error above, correct the seed or database input, then restart the container"

echo "[entrypoint] transforming staging into the modeled table"
"$python_command" -m pipeline.cli transform || fail \
  "the transform stopped" \
  "follow the pipeline error above, correct the staged data or currency setting, then restart the container"

echo "[entrypoint] serving read API and dashboard on ${SMP_API_HOST:-0.0.0.0}:${SMP_API_PORT:-8099}"
exec "$python_command" -m pipeline.cli serve
