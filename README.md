# Note Taker

A **local-only** AI meeting note taker for **Windows and Linux**. It captures your
meeting audio (your microphone **and** the other participants via system-audio
loopback), transcribes it with [whisper.cpp](https://github.com/ggml-org/whisper.cpp),
and writes a clean Markdown summary with a **local LLM** via
[llama.cpp](https://github.com/ggml-org/llama.cpp). Everything runs on your
machine and every transcript and summary is stored inside the install folder.

> Runs as a polished **desktop app** — a **React + shadcn/ui** interface in a
> native window (Edge WebView2 via pywebview), backed by a local FastAPI server.
> One window with a big Start/Stop button, a live transcript that streams in as
> you talk, a session browser, in-app model downloads with **progress bars**, and
> settings. Click Start to record, Stop to finish; the summary is generated
> automatically.

## Features

- 🎙️ **Captures mic + system audio** (WASAPI loopback) mixed into one recording,
  so you get both your voice and everyone else's.
- 📝 **Full transcription** stored verbatim, timestamped, per session.
- 🧠 **Local summarization** (Summary / Key Points / Decisions / Action Items /
  Open Questions) — 100% offline by default.
- 🌍 **Language options** — English-only models for speed, multilingual models
  for **Greek** and others, selectable from the Settings tab.
- 🔌 **Optional offload** — send summarization to **Claude Code** or **OpenCode**
  (or **Ollama**) instead of the bundled local LLM.
- 📦 **Self-installing** — one command downloads whisper.cpp, llama.cpp, and the
  model files; nothing leaves your computer.
- 🔘 **On/off toggle** — a big button in the desktop app (or `start` / `stop`
  from the CLI).
- 🖥️ **Modern UI** — React + Tailwind + shadcn/ui in a native window, with a
  live transcript, session browser, settings, and **download progress bars**.
- 🔊 **Play back recordings** — optionally keep the audio and replay it from the
  Sessions tab; saved as a compact **OGG** file (≈1/15th the size of WAV).
- 🔗 **Share notes** — one-click export a session's summary to **Pastebin** (raw
  link), once you add a free API key.

## Requirements

- **Windows 10/11 (x64)** — native window via Edge WebView2 (preinstalled), or
- **Linux (x64)** — Linux Mint / Ubuntu and derivatives; the UI opens in a
  dedicated **Chrome app window** (or a browser tab). System audio uses the
  PulseAudio/PipeWire monitor source.
- **Python 3.9+** on PATH (only for the source install / building from source).
- ~3–6 GB of disk for the binaries + default models.

## Install (Linux — Mint / Ubuntu)

Download `note-taker-linux.tar.gz` from the
[releases](https://github.com/elevchyt/note-taker/releases), then:

```bash
tar -xzf note-taker-linux.tar.gz
cd note-taker
bash install.sh
```

It creates a virtualenv, installs the deps, and adds a "Note Taker" entry to your
application menu. Launch it from the menu (or `./note-taker`) — it opens in a
**dedicated app window** (Chrome `--app`, falling back to a browser tab). On
first launch, open the **Setup** tab and click **"Download Dependencies"**.
Prebuilt Linux whisper.cpp/llama.cpp binaries are fetched automatically (no
compiling needed).

## Install (Windows)

From a terminal in this folder:

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
```

or directly with Python:

```powershell
py -3 install.py
```

The install step is intentionally small and fast — it only:

1. creates a virtual environment in `.venv/`,
2. installs the Python deps,
3. creates Desktop / Start Menu shortcuts,
4. writes data folders + a default `config.json`.

**The engine binaries and models are downloaded from inside the app**, not
during install. On first launch the app opens on the **Setup** tab — click
**“⬇ Download Dependencies”** to fetch whisper.cpp + llama.cpp and the default
model (`base.en`, ~142 MB) + the local summarizer LLM. Downloads are
**resumable**, so a slow or interrupted transfer continues where it left off,
and you can watch live progress in the app.

Useful flags:

```powershell
py -3 install.py --whisper-model tiny.en    # set the default model to fetch (~75 MB)
py -3 install.py --whisper-model small      # multilingual default (Greek-capable)
py -3 install.py --download-models          # also pre-download now (optional)
py -3 install.py --no-shortcut              # don't create shortcuts
```

> `--whisper-model` / `--llm-model` just set which models the app will download;
> nothing is fetched at install time unless you pass `--download-models`.

> **Model size vs. speed:** `tiny.en` (~75 MB) and `base.en` (~142 MB) download
> fast and transcribe quickly; `small`/`medium` are more accurate but larger and
> slower. Change the model any time from the app's **Settings** tab.

Verify the install:

```powershell
note-taker.cmd doctor
```

### Option B — build a single `.exe` (no Python needed to run)

Prefer one double-clickable file? Build a standalone `NoteTaker.exe`:

```powershell
powershell -ExecutionPolicy Bypass -File build_exe.ps1
```

This produces **`dist\NoteTaker.exe`** — the whole app in one file, with Python
and all libraries bundled in. Move it anywhere and double-click it; no install,
no venv, no Python required on the target machine.

On first launch it opens on the **Setup** tab — click **“⬇ Download
Dependencies”** and it fetches the whisper.cpp + llama.cpp binaries and the models
into a `data/` folder **next to the exe** (transcripts and summaries are stored
there too). The binaries and models are downloaded rather than bundled because
they are hundreds of MB to several GB — far too large to embed in an exe.

Notes:
- Building the exe itself still needs Python + PyInstaller (installed
  automatically into a throwaway `.build-venv` by the script).
- A single-file exe unpacks to a temp dir on each launch, so first start takes a
  couple of seconds.
- Put the exe in a **writable** folder (e.g. your user folder or Desktop), not
  `C:\Program Files`, so it can create its `data/` folder beside itself.

### Option C — build a Windows installer (recommended for releases)

Wrap the exe in a proper installer (`NoteTakerSetup.exe`) using
[Inno Setup](https://jrsoftware.org/isinfo.php):

```powershell
winget install JRSoftware.InnoSetup            # one-time
powershell -ExecutionPolicy Bypass -File build_installer.ps1
```

This builds the exe (if needed) and produces
**`installer\Output\NoteTakerSetup.exe`**. It's a **per-user install (no admin /
UAC)** to `%LOCALAPPDATA%\Programs\Note Taker`, with Start Menu + optional
Desktop shortcuts and an uninstaller. Because the install folder is user-
writable, the app's `data/` (models, transcripts, summaries) lives right beside
the exe. Uninstalling removes the app and the downloaded engine/model caches but
**keeps your transcripts** (`data\sessions`). This is the file to attach to a
GitHub release.

### Build the Linux package

On any machine with Git Bash / WSL / Linux:

```bash
bash build_linux_package.sh        # -> dist-linux/note-taker-linux.tar.gz
```

A source package (Python + the prebuilt React UI). The user extracts it and runs
`bash install.sh`. PyInstaller can't cross-compile a Linux binary from Windows,
so Linux ships as this source+installer tarball rather than a single binary.

## Usage

### Desktop app (default)

Launch it by **double-clicking the "Note Taker" Desktop shortcut** (created by
the installer) or **`Note Taker.vbs`** in this folder. From a terminal:

```powershell
note-taker.cmd          # opens the React desktop app (native window)
```

The app is a React + shadcn UI served by a local FastAPI backend and shown in a
native Edge WebView2 window (via pywebview). It has:

- **Record** — a big **Start/Stop** button, an elapsed timer, and the **live
  transcript** streaming in as each chunk is recognized.
- **Sessions** — browse past meetings; view the transcript and the generated
  **notes**, **play back the recording** (if kept), **share** the notes to
  Pastebin, re-summarize with any backend, or open the folder.
- **Settings** — pick **Language**, **Whisper model**, **Summarizer** backend,
  **Local LLM**, audio sources, and chunk size; download models in-app; set a
  **Pastebin API key** for sharing; and a **Start on login** toggle.
- **Setup** — dependency status and a **“⬇ Download Dependencies”** button that
  fetches the engine + models with a live **progress bar** and activity log.

When you press **Stop**, the transcript is finalized and the summary is
generated automatically, then shown in the Sessions tab.

> Prefer a browser tab? `note-taker.cmd serve --browser` runs the same UI in
> your default browser instead of a native window.

### Command line

```powershell
note-taker.cmd start            # begin recording (headless)
note-taker.cmd status           # is it recording? what was just heard?
note-taker.cmd stop             # stop, then transcribe-finalize + summarize
note-taker.cmd sessions         # list past sessions
note-taker.cmd summarize latest # (re)summarize the most recent session
note-taker.cmd list-devices     # show mics + loopback inputs
```

### Where things are stored

```
note-taker/
├─ config.json                  # your settings
└─ data/
   ├─ bin/                      # whisper.cpp + llama.cpp binaries
   ├─ models/                   # ggml whisper models + gguf LLM
   └─ sessions/
      └─ 20260625-143000/
         ├─ transcript.txt      # full timestamped transcript
         ├─ summary.md          # generated meeting notes
         ├─ metadata.json
         └─ recording.ogg       # the meeting audio (only if storage.keep_audio = true)
```

Transcripts and summaries live in the install folder and are **git-ignored** so
private meeting content is never committed.

## Languages / models

Pick a model in the Settings tab or:

```powershell
note-taker.cmd models list
note-taker.cmd models download small          # multilingual (incl. Greek)
note-taker.cmd models set-whisper small
note-taker.cmd config set language el          # Greek
```

`.en` models are English-only and a little faster; the plain models are
multilingual. If you select a non-English language with an English-only model,
Note Taker automatically falls back to a multilingual model.

## Summarization backends

Set `summarizer.backend` in `config.json` or from the Settings tab:

| backend    | what it does                                                        |
|------------|---------------------------------------------------------------------|
| `local`    | llama.cpp + a local GGUF model (default, fully offline)             |
| `claude`   | offload to the **Claude Code** CLI (`claude -p`)                    |
| `opencode` | offload to the **OpenCode** CLI (`opencode run`)                    |
| `ollama`   | offload to a local **Ollama** model (`ollama run <model>`)          |

```powershell
note-taker.cmd config set summarizer.backend claude
note-taker.cmd summarize latest --backend claude   # one-off override
```

## Sharing notes

Share a session's notes as a Pastebin link. Add a free **Pastebin developer API
key** (from <https://pastebin.com/doc_api>) under **Settings → Sharing**, then
click **Share** on any summarized session — it creates an *unlisted* paste and
copies the **raw** link (`pastebin.com/raw/…`) to your clipboard. Without a key
the Share button warns you and points to Settings. The summary text is the only
thing sent; nothing else leaves your machine.

## Configuration

`note-taker.cmd config show` prints the current config. Key settings:

```jsonc
{
  "language": "en",                  // "en", "el", "auto", or any whisper code
  "whisper_model": "small.en",
  "summarizer": { "backend": "local", "local_model": "qwen2.5-3b-instruct" },
  "audio": {
    "capture_mic": true,
    "capture_system": true,          // system-audio loopback (other participants)
    "mic_device": null,              // null = default; or a name substring
    "system_device": null,
    "chunk_seconds": 30              // transcription granularity
  },
  "storage": { "keep_audio": false },
  "sharing": { "pastebin_api_key": "" },
  "auto_summarize_on_stop": true
}
```

## How it works

```
 mic ─┐                              ┌─ transcript.txt (append, timestamped)
      ├─ mix → 16kHz wav chunks ─→ whisper.cpp ─┤
 sys ─┘   (every chunk_seconds)               └─ on stop → llama.cpp → summary.md
```

Two recorder threads (mic + loopback) feed a mixer that emits one 16 kHz mono
WAV every `chunk_seconds`. Each chunk is transcribed by whisper.cpp and appended
to the transcript. On stop, the full transcript is summarized by the configured
backend.

## Troubleshooting

- **`doctor` shows a binary as NOT INSTALLED** — the prebuilt asset name may have
  changed. Re-run `note-taker.cmd install --binaries-only`, or download a
  Windows x64 zip from the whisper.cpp / llama.cpp releases and unzip it into
  `data/bin/whisper/` or `data/bin/llama/`.
- **No system audio captured** — check `note-taker.cmd list-devices`; ensure the
  meeting is actually playing through the default speaker. Set
  `audio.system_device` to a loopback input name substring if needed.
- **Summarization is slow / heavy** — use a smaller LLM
  (`--llm-model qwen2.5-1.5b-instruct`) or switch `summarizer.backend` to
  `claude`/`opencode`.
- **Logs** — see `data/logs/`. Set `NOTE_TAKER_LOG=DEBUG` for verbose output.

## Privacy

Everything is local. Audio, transcripts, and summaries never leave your machine
**unless** you explicitly choose the `claude` or `opencode` summarizer backends,
which send the transcript to those tools.

## License

MIT — see [LICENSE](LICENSE).
