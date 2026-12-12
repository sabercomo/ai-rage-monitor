#!/bin/sh
set -e
cd "$(dirname "$0")/.."
export PYTHONPATH=src
exec python3 -m rage serve --db .data/rage.sqlite --port "${RAGE_PORT:-8766}"
