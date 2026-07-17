#!/usr/bin/env sh
# Run the portfolio walkthrough with only Python's standard library.
set -eu

REPO_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DEMO_TMP=$(mktemp -d "${TMPDIR:-/tmp}/smp-demo.XXXXXX")
trap 'rm -rf "$DEMO_TMP"' EXIT HUP INT TERM

cd "$REPO_ROOT"
DATABASE_URL="sqlite:///$DEMO_TMP/pipeline.db" \
SMP_CONFIG="$DEMO_TMP/no-config.json" \
SMP_SEEDS_DIR="$REPO_ROOT/demo/sample_data" \
python3 -m pipeline.demo
