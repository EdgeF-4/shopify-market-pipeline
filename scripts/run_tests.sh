#!/usr/bin/env sh
# Run the full offline test suite using the Python standard library only.
# No pip install, external network, or database container required.
set -e
cd "$(dirname "$0")/.."
python3 -m unittest discover -s tests -t . -v
