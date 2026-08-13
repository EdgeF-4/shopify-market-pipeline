#!/usr/bin/env sh
# Run the full offline test suite using the Python standard library only.
# No pip install, external network, or database container required.
set -u

fail() {
  printf 'test runner failed: %s\nNext: %s\n' "$1" "$2" >&2
  exit 1
}

cd "$(dirname "$0")/.." 2>/dev/null || fail \
  "the repository root could not be opened" \
  "run this script from a complete readable checkout, then retry"

python_command=${SMP_TEST_PYTHON:-python3}
if ! command -v "$python_command" >/dev/null 2>&1; then
  fail \
    "Python 3 is unavailable as '$python_command'" \
    "install Python 3 or set SMP_TEST_PYTHON to its executable, then rerun sh scripts/run_tests.sh"
fi

if ! "$python_command" -m unittest discover -s tests -t . -v; then
  fail \
    "the offline test suite did not pass" \
    "repair the first reported test failure, then rerun sh scripts/run_tests.sh"
fi
