#!/bin/sh
# Build a self-contained rage core for the macOS app bundle.
# Build-time tool only: the installed app does not need Python or the source tree.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="$ROOT/.build/core-venv"
DIST="$ROOT/.build/core-dist"
PYINSTALLER_VERSION="6.21.0"

if [ ! -x "$VENV/bin/pyinstaller" ]; then
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install --quiet "pyinstaller==$PYINSTALLER_VERSION"
fi

cd "$ROOT"
PYTHONPATH=src "$VENV/bin/pyinstaller" \
  --noconfirm --clean --onedir --name rage \
  --distpath "$DIST" \
  --workpath "$ROOT/.build/core-work" \
  --specpath "$ROOT/.build/core-spec" \
  --paths src \
  --collect-submodules rage \
  --collect-data rage \
  tools/rage_entry.py

echo "built $DIST/rage"
