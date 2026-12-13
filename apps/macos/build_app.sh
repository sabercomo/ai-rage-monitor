#!/bin/sh
# Build a self-contained app: the rage core is embedded in Contents/Resources,
# so the app runs on a Mac without Python or this source tree.
set -e
cd "$(dirname "$0")"
ROOT="$(cd ../.. && pwd)"
APP="dist/RageMonitor.app"

"$ROOT/tools/build_core_macos.sh"

swift build -c release
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp Info.plist "$APP/Contents/Info.plist"
cp AppIcon.icns "$APP/Contents/Resources/AppIcon.icns"
cp .build/release/RageMonitor "$APP/Contents/MacOS/RageMonitor"
chmod +x "$APP/Contents/MacOS/RageMonitor"

CORE="$ROOT/.build/core-dist/rage"
cp "$CORE/rage" "$APP/Contents/Resources/rage"
cp -R "$CORE/_internal" "$APP/Contents/Resources/_internal"
chmod +x "$APP/Contents/Resources/rage"

codesign --force --deep --sign - "$APP" >/dev/null 2>&1 || true
echo "built $APP"
