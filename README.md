# Note Taker

A **local-only** AI meeting note taker for Windows. It captures your meeting
audio (your microphone **and** the other participants via system-audio
loopback), transcribes it with [whisper.cpp](https://github.com/ggml-org/whisper.cpp),
and writes a clean Markdown summary with a **local LLM** via
[llama.cpp](https://github.com/ggml-org/llama.cpp). Everything runs on your
machine and every transcript and summary is stored inside the install folder.

> Toggle it on and off from a **system-tray icon** — red = idle, green =
> recording. Click to start, click to stop; the summary is generated
> automatically when you stop.

## Features

- 🎙️ **Captures mic + system audio** (WASAPI loopback) mixed into one recording,
  so you get both your voice and everyone else's.
- 📝 **Full transcription** stored verbatim, timestamped, per session.
- 🧠 **Local summarization** (Summary / Key Points / Decisions / Action Items /
  Open Questions) — 100% offline by default.
- 🌍 **Language options** — English-only models for speed, multilingual models
  for **Greek** and others, selectable from the tray or config.
- 🔌 **Optional offload** — send summarization to **Claude Code** or **OpenCode**
  (or **Ollama**) instead of the bundled local LLM.
- 📦 **Self-installing** — one command downloads whisper.cpp, llama.cpp, and the
  model files; nothing leaves your computer.
- 🔘 **On/off toggle** via the tray, or `start` / `stop` from the CLI.

## Requirements

- Windows 10/11 (x64). The audio loopback path is built for Windows; the rest is
  cross-platform.
- **Python 3.9+** on PATH (`py` launcher recommended).
- ~3–6 GB of disk for the binaries + default models.

## Install

From a terminal in this folder:

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
```

or directly with Python:

```powershell
py -3 install.py
```

This will:

1. create a virtual environment in `.venv/`,
2. install the Python deps,
3. download the whisper.cpp and llama.cpp Windows binaries into `data/bin/`,
4. download the default whisper model (`small.en`) and the local summarization
   LLM (`qwen2.5-3b-instruct`) into `data/models/`,
5. write a default `config.json`.

Useful flags:

```powershell
py -3 install.py --whisper-model small        # multilingual (Greek-capable)
py -3 install.py --llm-model qwen2.5-1.5b-instruct   # smaller/faster summarizer
py -3 install.py --skip-llm                   # no local LLM; use Claude/OpenCode
```

Verify the install:

```powershell
note-taker.cmd doctor
```

## Usage

### Tray (default)

```powershell
note-taker.cmd
```

A tray icon appears. **Click it** (or use the menu) to start/stop. The menu also
lets you switch **Language**, **Whisper model**, and **Summarizer** backend, and
open the transcripts folder. When you stop, the transcript is finalized and a
summary is generated automatically.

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
         └─ audio/              # raw chunks (only if storage.keep_audio = true)
```

Transcripts and summaries live in the install folder and are **git-ignored** so
private meeting content is never committed.

## Languages / models

Pick a model with the tray menu or:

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

Set `summarizer.backend` in `config.json` or from the tray menu:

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
