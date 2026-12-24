#!/bin/sh
# Build a double-clickable macOS .app bundle for an existing GameSir Mac venv.
# Usage: scripts/make_app.sh ["/path/to/GameSir Mac.app"] ["/path/to/venv/bin/python"]
set -eu
APP_DIR="${1:-$HOME/Applications/GameSir Mac.app}"
VENV_PY="${2:-$HOME/.local/share/gamesir-mac/venv/bin/python}"

if [ ! -x "$VENV_PY" ]; then
  echo "Python venv not found at $VENV_PY" >&2
  echo "Run scripts/install-macos.sh first, or pass the venv python as the second argument." >&2
  exit 1
fi

mkdir -p "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources"

cat > "$APP_DIR/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>GameSir Mac</string>
  <key>CFBundleDisplayName</key><string>GameSir Mac</string>
  <key>CFBundleIdentifier</key><string>ink.gamesir.mac</string>
  <key>CFBundleVersion</key><string>0.1.0</string>
  <key>CFBundleShortVersionString</key><string>0.1.0</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleExecutable</key><string>GameSirMac</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSPrincipalClass</key><string>NSApplication</string>
</dict>
</plist>
PLIST

cat > "$APP_DIR/Contents/MacOS/GameSirMac" <<LAUNCHER
#!/bin/sh
# Launched by Finder. Output goes to ~/Library/Logs/GameSirMac.log so the
# app bundle needs no Terminal window.
LOG="\$HOME/Library/Logs/GameSirMac.log"
mkdir -p "\$HOME/Library/Logs"
exec "$VENV_PY" -m gamesir_mac.cli "\$@" >>"\$LOG" 2>&1
LAUNCHER
chmod +x "$APP_DIR/Contents/MacOS/GameSirMac"
echo "Created $APP_DIR"
