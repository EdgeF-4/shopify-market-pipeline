#!/usr/bin/env sh
# Local release preflight only. Publication is an owner-reviewed operation.
# This script never reads credentials, creates a repository, or pushes.
set -eu

cd "$(dirname "$0")/.."
branch=$(git branch --show-current)

case "$branch" in
  main|master|"")
    echo "refusing release preflight on a default or detached branch; switch to a reviewed non-default branch, then rerun" >&2
    exit 1
    ;;
esac

git diff --check
sh scripts/run_tests.sh

echo "release preflight passed on branch: $branch"
echo "no remote operation was performed"
