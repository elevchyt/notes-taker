# NotesTaker

A **local-only** AI meeting note taker for **Windows, macOS, Linux, and
Android**. It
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
  Greek recordings get Greek notes, headings included.
- 📱 **Android app** that records with the screen off and works offline.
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

- **Android 8+ (arm64 phones):** download **`NotesTaker-android.apk`** on the phone and
  open it. Android asks once to allow installs from your browser. See
  [Android](#android) below.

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

## Android

The app runs the same engines as the desktop, on the phone itself: nothing is uploaded.

- **First run:** open **Setup** and download the models, so use Wi-Fi. Phones with
  8 GB of RAM or more get Qwen3.5-4B (3 GB in all); others get Qwen3.5-2B (1.5 GB), whose
  notes are less accurate. Both use Whisper `small`. You can change either in Settings.
- **Language:** pick it on the **Record** screen. Choosing Greek is more reliable than
  auto-detect.
- **Screen off:** recording, transcription and notes carry on with the screen off or the
  app closed, with a notification to stop from. Tap **Allow** when the app asks to keep
  running in the background. Some brands (Xiaomi, Huawei, Oppo, Samsung) have an extra
  battery setting for this under *Settings → Apps → NotesTaker → Battery*.
- **Updates:** the app looks for a new release when it opens, and installs it when you tap
  **Update**. Recordings and models are kept.
- **Microphone only:** Android does not let apps record the other side of a call. To
  capture one, play it on speaker from another device.
- Uninstalling the app deletes its recordings. Use **Share** to get notes out.

To build it: `cd android && ./gradlew assembleRelease` (JDK 21, Android NDK 29, CMake 3.31.6).
Add `-Pabi=x86_64` for an emulator. Releases are built by
[`release.yml`](.github/workflows/release.yml) when a version tag is pushed.

## Usage

Launch from the **NotesTaker** shortcut, or from a terminal:

- **Desktop app:** `notes-taker.cmd` (Windows) / `./notes-taker` (macOS & Linux)
- **CLI:** `notes-taker.cmd start` · `status` · `stop` · `sessions` · `summarize latest`

Press **Start** to record and **Stop** to finish — the transcript is finalized and
summarized automatically. Pick the language, Whisper model, and summarizer backend
in **Settings**.

Sessions are stored under `data/sessions/<timestamp>/` (transcript, summary, metadata,
and optionally the recording) and are git-ignored.

## Built with

**AI engine (local inference):**
- [whisper.cpp](https://github.com/ggml-org/whisper.cpp) — speech-to-text transcription
- [llama.cpp](https://github.com/ggml-org/llama.cpp) — local LLM summarization via the
  OpenAI-compatible `llama-server`, running a GGUF model (default **Qwen3.5-4B**)

**Backend (Python 3.9+):**
- [FastAPI](https://fastapi.tiangolo.com/) + [Uvicorn](https://www.uvicorn.org/) — HTTP API
  and a WebSocket that streams the live transcript
- [soundcard](https://github.com/bastibe/SoundCard) — mic + system-audio (WASAPI loopback) capture
- [NumPy](https://numpy.org/) — chunk mixing, [soxr](https://github.com/dofuuz/python-soxr) —
  16 kHz resampling, [soundfile](https://github.com/bastibe/python-soundfile) — OGG/Vorbis recordings

**Desktop shell:**
- [pywebview](https://pywebview.flowrl.com/) + Edge WebView2 (Windows); a Chromium `--app`
  window or the default browser (macOS & Linux)

**Android app:**
- Kotlin, with whisper.cpp and llama.cpp compiled in through the NDK, showing the same React
  UI in a WebView

**Frontend:**
- [React 19](https://react.dev/) + [TypeScript](https://www.typescriptlang.org/), built with
  [Vite](https://vite.dev/)
- [shadcn/ui](https://ui.shadcn.com/) on [Radix UI](https://www.radix-ui.com/) +
  [Tailwind CSS](https://tailwindcss.com/), [lucide](https://lucide.dev/) icons,
  [react-markdown](https://github.com/remarkjs/react-markdown) for rendered summaries

**Packaging:**
- [PyInstaller](https://pyinstaller.org/) (single-file exe) +
  [Inno Setup](https://jrsoftware.org/isinfo.php) (Windows installer);
  [Homebrew](https://brew.sh/) for the macOS engine binaries

## Privacy

Everything is local. Audio, transcripts, and summaries never leave your machine
**unless** you choose the `claude`, `opencode`, or `ollama` summarizer backends,
which send the transcript text to those tools.

## License

[GNU General Public License v3.0 or later](LICENSE) (GPL-3.0-or-later).

Copyright (C) 2026 Lefteris Hytiroglou.
