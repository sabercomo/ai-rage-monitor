#!/bin/sh
set -e
cd "$(dirname "$0")"

swift build -c release
APP="dist/RageMonitor.app"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp Info.plist "$APP/Contents/Info.plist"
cp AppIcon.icns "$APP/Contents/Resources/AppIcon.icns"
cp .build/release/RageMonitor "$APP/Contents/MacOS/RageMonitor"
chmod +x "$APP/Contents/MacOS/RageMonitor"
codesign --force --deep --sign - "$APP" >/dev/null 2>&1 || true
echo "built $APP"
