#!/usr/bin/env bash
# Build the macOS distribution tarball: dist-macos/notes-taker-macos.tar.gz
#
# This is a source package (Python + the prebuilt React UI). On the target Mac
# the user extracts it and runs ./install_macos.sh, which creates a venv,
# installs the engine binaries via Homebrew, and downloads the models on first
# run. (No native binary is bundled, so this script can be run on any OS.)
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

if [ ! -f "$DIR/notes_taker/webui/dist/index.html" ]; then
  echo "ERROR: notes_taker/webui/dist not built. Run build_frontend.ps1 first." >&2
  exit 1
fi

STAGE="$(mktemp -d)"
PKG="$STAGE/notes-taker"
mkdir -p "$PKG"

# Python package (keep webui/dist only; drop src/node_modules/caches).
cp -r "$DIR/notes_taker" "$PKG/notes_taker"
find "$PKG/notes_taker" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
if [ -d "$PKG/notes_taker/webui" ]; then
  find "$PKG/notes_taker/webui" -mindepth 1 -maxdepth 1 ! -name dist -exec rm -rf {} +
fi

# Top-level files.
cp "$DIR/app.py" "$DIR/requirements.txt" "$DIR/config.example.json" \
   "$DIR/LICENSE" "$DIR/README.md" "$DIR/install_macos.sh" "$PKG/"
mkdir -p "$PKG/assets"
cp "$DIR/assets/notes-taker.png" "$DIR/assets/notes-taker.ico" "$PKG/assets/"
chmod +x "$PKG/install_macos.sh"

mkdir -p "$DIR/dist-macos"
OUT="$DIR/dist-macos/notes-taker-macos.tar.gz"
tar -czf "$OUT" -C "$STAGE" notes-taker
rm -rf "$STAGE"

SIZE="$(du -h "$OUT" | cut -f1)"
echo "=================================================="
echo "Built: dist-macos/notes-taker-macos.tar.gz ($SIZE)"
echo "Install on macOS:  tar -xzf notes-taker-macos.tar.gz && cd notes-taker && bash install_macos.sh"
echo "=================================================="
