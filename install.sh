#!/usr/bin/env bash
# NotesTaker installer for Linux (target: Linux Mint / Ubuntu and derivatives).
#
#   bash install.sh
#
# Creates a local virtualenv, installs the Python dependencies, prepares the
# config, and adds a launcher + application-menu entry. The engine binaries and
# models are downloaded from inside the app (Setup tab) on first run.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

echo "=================================================="
echo " NotesTaker installer (Linux)"
echo "=================================================="

# 1. Find Python 3.9+
PY=""
for c in python3 python3.12 python3.11 python3.10 python3.9; do
  if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  echo "ERROR: Python 3.9+ not found. Install it with:" >&2
  echo "    sudo apt install python3 python3-venv python3-pip" >&2
  exit 1
fi

# 2. Virtual environment
VPY="$DIR/.venv/bin/python"
if [ ! -x "$VPY" ]; then
  echo "[1/4] Creating virtual environment (.venv)..."
  if ! "$PY" -m venv "$DIR/.venv"; then
    echo "ERROR: could not create the venv. Install:  sudo apt install python3-venv" >&2
    exit 1
  fi
fi

# 3. Python dependencies
echo "[2/4] Installing Python dependencies..."
"$VPY" -m pip install --upgrade pip >/dev/null
"$VPY" -m pip install -r "$DIR/requirements.txt"

# 4. Prepare config + data folders (no downloads here)
echo "[3/4] Preparing config and data folders..."
PYTHONPATH="$DIR" "$VPY" -c "from notes_taker import deps; deps.prepare()"

# 5. Launcher script + application menu entry
echo "[4/4] Creating launcher and menu entry..."
cat > "$DIR/notes-taker" <<'LAUNCH'
#!/usr/bin/env bash
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# notes_taker isn't pip-installed into the venv (it's a source tree), so it's only
# importable when DIR is on the path. From a terminal cwd happens to be DIR, but
# a .desktop / menu launch starts in $HOME, so set PYTHONPATH explicitly.
export PYTHONPATH="$DIR${PYTHONPATH:+:$PYTHONPATH}"
if [ $# -eq 0 ]; then
  exec "$DIR/.venv/bin/python" -m notes_taker serve --browser
else
  exec "$DIR/.venv/bin/python" -m notes_taker "$@"
fi
LAUNCH
chmod +x "$DIR/notes-taker"

APPS="$HOME/.local/share/applications"
mkdir -p "$APPS"
cat > "$APPS/notes-taker.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=NotesTaker
Comment=Local AI meeting note taker
Exec=$DIR/notes-taker
Icon=$DIR/assets/notes-taker.png
Terminal=false
Categories=AudioVideo;Utility;
EOF

echo
echo "=================================================="
echo " NotesTaker is installed."
echo "=================================================="
echo "Launch it from your application menu (search 'NotesTaker'),"
echo "or run:  $DIR/notes-taker"
echo
echo "It opens in your browser. On first launch open the SETUP tab"
echo "and click \"Download everything\" to fetch the engine + models."
echo
echo "Audio note: system-audio capture uses the PulseAudio monitor source."
echo "If recording finds no audio, ensure PulseAudio/PipeWire is running."
