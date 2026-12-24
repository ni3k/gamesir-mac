#!/bin/sh
# One-command installer for macOS (also works on Linux for development/testing
# of the local server; the .app bundle is only created on macOS).
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PREFIX="${GAMESIR_MAC_HOME:-$HOME/.local/share/gamesir-mac}"
VENV="$PREFIX/venv"
BIN_DIR="$HOME/.local/bin"

if [ "${1:-}" = "--uninstall" ]; then
  rm -rf "$PREFIX"
  rm -f "$BIN_DIR/gamesir-mac"
  if [ "$(uname -s)" = "Darwin" ]; then
    rm -rf "$HOME/Applications/GameSir Mac.app"
  fi
  echo "GameSir Mac removed."
  exit 0
fi

PYTHON_BIN="${PYTHON:-python3}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "python3 not found. On macOS install Python 3.10+ (brew install python or python.org)." >&2
  exit 1
fi
if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "GameSir Mac needs Python 3.10 or newer (found $("$PYTHON_BIN" --version 2>&1))." >&2
  echo "Install a newer Python, e.g. 'brew install python', or set PYTHON=/path/to/python3." >&2
  exit 1
fi

echo "Creating private Python environment in $VENV …"
mkdir -p "$PREFIX" "$BIN_DIR"
"$PYTHON_BIN" -m venv "$VENV"
"$VENV/bin/python" -m pip install --quiet --upgrade pip
echo "Installing GameSir Mac + USB/Bluetooth libraries …"
"$VENV/bin/python" -m pip install --quiet "$ROOT[hardware]"

cat > "$BIN_DIR/gamesir-mac" <<LAUNCH
#!/bin/sh
exec "$VENV/bin/python" -m gamesir_mac.cli "\$@"
LAUNCH
chmod +x "$BIN_DIR/gamesir-mac"

if [ "$(uname -s)" = "Darwin" ]; then
  mkdir -p "$HOME/Applications"
  sh "$ROOT/scripts/make_app.sh" "$HOME/Applications/GameSir Mac.app" "$VENV/bin/python"
  echo
  echo "Installed! Look for “GameSir Mac” in ~/Applications (or Spotlight)."
  echo "Command line: $BIN_DIR/gamesir-mac  (add ~/.local/bin to PATH if needed)"
else
  echo
  echo "Installed. Run: $BIN_DIR/gamesir-mac"
fi
echo "Try it without hardware: gamesir-mac --demo"
echo "Diagnostics: gamesir-mac --doctor"
