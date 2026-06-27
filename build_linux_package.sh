#!/usr/bin/env bash
# Build the Linux distribution tarball: dist-linux/notes-taker-linux.tar.gz
#
# This is a source package (Python + the prebuilt React UI). On the target Linux
# machine the user extracts it and runs ./install.sh, which creates a venv and
# downloads the engine/models on first run. (PyInstaller can't cross-compile a
# Linux binary from Windows, so we ship source + installer.)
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
   "$DIR/LICENSE" "$DIR/README.md" "$DIR/install.sh" "$PKG/"
mkdir -p "$PKG/assets"
cp "$DIR/assets/notes-taker.png" "$DIR/assets/notes-taker.ico" "$PKG/assets/"
chmod +x "$PKG/install.sh"

mkdir -p "$DIR/dist-linux"
OUT="$DIR/dist-linux/notes-taker-linux.tar.gz"
tar -czf "$OUT" -C "$STAGE" notes-taker
rm -rf "$STAGE"

SIZE="$(du -h "$OUT" | cut -f1)"
echo "=================================================="
echo "Built: dist-linux/notes-taker-linux.tar.gz ($SIZE)"
echo "Install on Linux:  tar -xzf notes-taker-linux.tar.gz && cd notes-taker && bash install.sh"
echo "=================================================="
