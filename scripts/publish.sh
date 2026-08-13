#!/usr/bin/env sh
# Local release preflight only. Publication is an owner-reviewed operation.
# This script never reads credentials, creates a repository, or pushes.
set -u

fail() {
  printf 'release preflight failed: %s\nNext: %s\n' "$1" "$2" >&2
  exit 1
}

cd "$(dirname "$0")/.." 2>/dev/null || fail \
  "the repository root could not be opened" \
  "run this script from a complete checkout and confirm its parent directory is readable"

if ! branch=$(git branch --show-current 2>/dev/null); then
  fail \
    "the current Git branch could not be read" \
    "install Git, run git status in this checkout, fix that error, and rerun the preflight"
fi

case "$branch" in
  main|master|"")
    fail \
      "the current checkout is a default branch or detached commit" \
      "switch to a reviewed non-default branch, then rerun the preflight"
    ;;
esac

if ! git diff --check >/dev/null 2>&1; then
  fail \
    "Git found whitespace errors in the candidate diff" \
    "run git diff --check, repair every reported line, and rerun the preflight"
fi

test_runner=${PREFLIGHT_TEST_RUNNER:-scripts/run_tests.sh}
if ! test_output=$(sh "$test_runner" 2>&1); then
  fail \
    "the offline test suite did not pass" \
    "run sh $test_runner directly, repair the reported failure, and rerun the preflight"
fi
printf '%s\n' "$test_output"

echo "release preflight passed on branch: $branch"
echo "no remote operation was performed"
