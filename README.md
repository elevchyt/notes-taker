# NotesTaker

A **local-only** AI meeting note taker for **Windows, macOS, and Linux**. It
captures your mic **and** the other participants (system-audio loopback),
transcribes with [whisper.cpp](https://github.com/ggml-org/whisper.cpp), and
writes a Markdown summary with a local LLM via
[llama.cpp](https://github.com/ggml-org/llama.cpp). Everything runs on your
machine — audio, transcripts, and summaries never leave it.

It runs as a desktop app (React + shadcn/ui in a native window, backed by a local
FastAPI server): one big Start/Stop button, a live transcript, a session browser,
and in-app model downloads with progress bars.

![NotesTaker demo](assets/demo.gif)

## Features

- 🎙️ Captures **mic + system audio** mixed into one recording.
- 📝 Verbatim, timestamped transcription, per session.
- 🧠 **Local summarization** (Summary / Key Points / Decisions / Action Items /
  Open Questions) — offline by default.
- 🌍 Language-aware: English-only models for speed, multilingual for Greek & others.
- 🔌 Optional offload of summarization to **Claude Code**, **OpenCode**, or **Ollama**.
- 🔊 Optionally keep & replay recordings (compact **OGG**).
- 🔗 One-click share a summary to **Pastebin**.

## Install

Grab the latest build from the [releases page](https://github.com/elevchyt/notes-taker/releases):

- **Windows 10/11 (x64):** download **`NotesTakerSetup.exe`** and run it — a
  per-user install (no admin) with Start Menu / Desktop shortcuts and an uninstaller.
- **macOS (Apple Silicon / Intel):** install [Homebrew](https://brew.sh) if you
  don't have it, then download **`notes-taker-macos.tar.gz`** and:
  ```bash
  tar -xzf notes-taker-macos.tar.gz && cd notes-taker && bash install_macos.sh
  ```
  This installs the engine binaries via Homebrew (`whisper-cpp` + `llama.cpp`).
  Launch by double-clicking **`NotesTaker.command`** (needs **Python 3.9+**).
- **Linux (Mint / Ubuntu, x64):** download **`notes-taker-linux.tar.gz`**, then:
  ```bash
  tar -xzf notes-taker-linux.tar.gz && cd notes-taker && bash install.sh
  ```

On first launch, open the **Setup** tab and click **“⬇ Download Dependencies”** to
fetch the engine + the default models (~3–6 GB total). Downloads are resumable.
Needs **Python 3.9+** only when building from source.

> **macOS system audio:** macOS has no built-in system-audio loopback, so to
> capture the *other* participants install a virtual audio device
> (`brew install --cask blackhole-2ch`), route output to it via a Multi-Output
> Device, and pick it under **Settings**. Without it, NotesTaker records the mic only.

> Building from source? `build_installer.ps1` (Windows installer),
> `build_exe.ps1` (single `NotesTaker.exe`), `build_macos_package.sh` (macOS
> tarball), or `build_linux_package.sh` (Linux tarball).

## Usage

Launch from the **NotesTaker** shortcut, or from a terminal:

- **Desktop app:** `notes-taker.cmd` (Windows) / `./notes-taker` (macOS & Linux)
- **CLI:** `notes-taker.cmd start` · `status` · `stop` · `sessions` · `summarize latest`

Press **Start** to record and **Stop** to finish — the transcript is finalized and
summarized automatically. Pick the language, Whisper model, and summarizer backend
in **Settings**.

Sessions are stored under `data/sessions/<timestamp>/` (transcript, summary, metadata,
and optionally the recording) and are git-ignored.

## Privacy

Everything is local. Audio, transcripts, and summaries never leave your machine
**unless** you choose the `claude`, `opencode`, or `ollama` summarizer backends,
which send the transcript text to those tools.

## License

[GNU General Public License v3.0 or later](LICENSE) (GPL-3.0-or-later).

Copyright (C) 2026 Lefteris Hytiroglou.
