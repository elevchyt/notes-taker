#!/usr/bin/env bash
# NotesTaker installer for macOS (Apple Silicon and Intel).
#
#   bash install_macos.sh
#
# Creates a local virtualenv, installs the Python dependencies, prepares the
# config, installs the engine binaries via Homebrew (whisper.cpp + llama.cpp),
# and adds a launcher. The model files are downloaded from inside the app
# (Setup tab) on first run.
#
# Why Homebrew for the binaries? Upstream whisper.cpp ships no runnable macOS
# CLI in its releases (only an xcframework), and the Homebrew builds are
# correctly linked, so this is the robust path on macOS.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

echo "=================================================="
echo " NotesTaker installer (macOS)"
echo "=================================================="

# 1. Find Python 3.9+
PY=""
for c in python3 python3.12 python3.11 python3.10 python3.9; do
  if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  echo "ERROR: Python 3.9+ not found." >&2
  echo "    Install it with Homebrew:  brew install python" >&2
  echo "    or from https://www.python.org/downloads/macos/" >&2
  exit 1
fi

# 2. Virtual environment
VPY="$DIR/.venv/bin/python"
if [ ! -x "$VPY" ]; then
  echo "[1/5] Creating virtual environment (.venv)..."
  "$PY" -m venv "$DIR/.venv"
fi

# 3. Python dependencies
echo "[2/5] Installing Python dependencies..."
"$VPY" -m pip install --upgrade pip >/dev/null
"$VPY" -m pip install -r "$DIR/requirements.txt"

# 4. Engine binaries via Homebrew (best-effort; the app's Setup tab can also do
#    this later). whisper-cpp -> whisper-cli, llama.cpp -> llama-server/llama-cli.
echo "[3/5] Installing engine binaries via Homebrew..."
if command -v brew >/dev/null 2>&1; then
  brew install whisper-cpp llama.cpp || \
    echo "[!] 'brew install' had a problem; you can retry it, or use the app's Setup tab."
else
  echo "[!] Homebrew not found - skipping engine binaries."
  echo "    Install Homebrew from https://brew.sh, then run:"
  echo "        brew install whisper-cpp llama.cpp"
  echo "    (or click 'Download Dependencies' in the app's Setup tab)."
fi

# 5. Prepare config + data folders (no model downloads here) and a launcher.
echo "[4/5] Preparing config and data folders..."
PYTHONPATH="$DIR" "$VPY" -c "from notes_taker import deps; deps.prepare()"

echo "[5/5] Creating launcher..."
cat > "$DIR/notes-taker" <<'LAUNCH'
#!/usr/bin/env bash
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# notes_taker isn't pip-installed into the venv (it's a source tree), so it's only
# importable when DIR is on the path. A Finder/login launch starts in $HOME, so
# set PYTHONPATH explicitly.
export PYTHONPATH="$DIR${PYTHONPATH:+:$PYTHONPATH}"
if [ $# -eq 0 ]; then
  exec "$DIR/.venv/bin/python" -m notes_taker serve --browser
else
  exec "$DIR/.venv/bin/python" -m notes_taker "$@"
fi
LAUNCH
chmod +x "$DIR/notes-taker"

# A double-clickable launcher for Finder (Terminal opens briefly, then the app
# opens in your browser).
cat > "$DIR/NotesTaker.command" <<'CMD'
#!/usr/bin/env bash
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "$DIR/notes-taker"
CMD
chmod +x "$DIR/NotesTaker.command"

echo
echo "=================================================="
echo " NotesTaker is installed."
echo "=================================================="
echo "Launch it by double-clicking 'NotesTaker.command' in this folder,"
echo "or run:  $DIR/notes-taker"
echo
echo "It opens in your browser. On first launch open the SETUP tab and"
echo "click \"Download everything\" to fetch the whisper + LLM models."
echo
echo "System audio (capturing the *other* participants):"
echo "  macOS has no built-in system-audio loopback. To capture the people"
echo "  you're meeting with, install a virtual audio device and route output"
echo "  to it, e.g.:"
echo "      brew install --cask blackhole-2ch"
echo "  then create a Multi-Output Device (Audio MIDI Setup) that includes"
echo "  both your speakers and BlackHole, and select BlackHole as the system"
echo "  device under Settings. Without it, NotesTaker records the mic only."
