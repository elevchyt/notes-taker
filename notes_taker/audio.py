"""Audio capture: microphone + system audio (WASAPI loopback), mixed to a
16 kHz mono WAV per chunk for whisper.cpp.

Strategy: one recorder thread per active source appends mono float32 frames at
the capture rate into a buffer. A mixer thread wakes every ``chunk_seconds``,
atomically swaps the buffers, resamples each source to 16 kHz, mixes them, and
writes one WAV chunk. Per-chunk mixing avoids fragile sample-accurate alignment
between two independent live streams while keeping intra-chunk drift negligible.
"""
from __future__ import annotations

import sys
import threading
import wave
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from .util import get_logger

log = get_logger("notes_taker.audio")

TARGET_RATE = 16000          # whisper.cpp expects 16 kHz mono
CAPTURE_RATE = 48000         # request from devices; WASAPI shared-mode converts

_IS_MAC = sys.platform == "darwin"

# macOS has no built-in system-audio loopback (unlike Windows WASAPI loopback or
# the Linux PulseAudio monitor source). The standard workaround is a virtual
# audio device that routes system output back as a normal input; we capture that
# input. These name fragments identify the common virtual devices.
_MAC_LOOPBACK_HINTS = (
    "blackhole", "loopback", "soundflower", "aggregate", "multi-output",
    "multi output", "vb-cable", "vb-audio", "ishowu",
)


def _is_virtual_loopback(name: str) -> bool:
    low = (name or "").lower()
    return any(h in low for h in _MAC_LOOPBACK_HINTS)


def _require_soundcard():
    try:
        import soundcard  # noqa: F401
        return soundcard
    except Exception as exc:  # pragma: no cover - import-time env issue
        raise RuntimeError(
            "The 'soundcard' package is required for audio capture. Run the "
            "installer (install.py) or `pip install soundcard` in the venv."
        ) from exc


def _resample(mono: np.ndarray, in_rate: int, out_rate: int) -> np.ndarray:
    if mono.size == 0 or in_rate == out_rate:
        return mono.astype(np.float32, copy=False)
    try:
        import soxr
        return soxr.resample(mono, in_rate, out_rate).astype(np.float32, copy=False)
    except Exception:
        # Fallback: linear interpolation (lower quality but dependency-free).
        n_out = int(round(mono.size * out_rate / in_rate))
        if n_out <= 0:
            return np.zeros(0, dtype=np.float32)
        x_old = np.linspace(0.0, 1.0, num=mono.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
        return np.interp(x_new, x_old, mono).astype(np.float32)


def _write_wav(path: Path, mono: np.ndarray, rate: int = TARGET_RATE) -> None:
    clipped = np.clip(mono, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm.tobytes())


def list_devices() -> dict:
    """Return available microphones, speakers, and loopback inputs."""
    sc = _require_soundcard()
    mics = [{"name": m.name, "channels": m.channels} for m in sc.all_microphones()]
    if _IS_MAC:
        # No native loopback on macOS: a virtual audio device (BlackHole, etc.)
        # shows up as a normal input, so surface those as the system-audio
        # capture candidates. ``include_loopback=True`` is unsupported here and
        # would raise, so don't call it.
        loopbacks = [m for m in mics if _is_virtual_loopback(m["name"])]
    else:
        try:
            loopbacks = [{"name": m.name, "channels": m.channels}
                         for m in sc.all_microphones(include_loopback=True)
                         if getattr(m, "isloopback", False)]
        except Exception as exc:
            log.warning("Loopback device enumeration failed: %s", exc)
            loopbacks = []
    speakers = [{"name": s.name} for s in sc.all_speakers()]
    return {
        "default_microphone": sc.default_microphone().name,
        "default_speaker": sc.default_speaker().name,
        "microphones": mics,
        "loopback_inputs": loopbacks,
        "speakers": speakers,
    }


class AudioCapture:
    """Capture and mix mic + system audio into WAV chunks.

    ``on_chunk(path)`` is invoked from the mixer thread for each finished chunk.
    """

    def __init__(self, audio_dir: Path, on_chunk: Callable[[Path], None], *,
                 capture_mic: bool = True, capture_system: bool = True,
                 mic_device: Optional[str] = None, system_device: Optional[str] = None,
                 chunk_seconds: float = 30.0):
        self.audio_dir = Path(audio_dir)
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.on_chunk = on_chunk
        self.capture_mic = capture_mic
        self.capture_system = capture_system
        self.mic_device = mic_device
        self.system_device = system_device
        self.chunk_seconds = max(2.0, float(chunk_seconds))

        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._mic_buf: list[np.ndarray] = []
        self._sys_buf: list[np.ndarray] = []
        self._threads: list[threading.Thread] = []
        self._chunk_index = 0
        self.active_sources: list[str] = []

    # -- device resolution -------------------------------------------------
    def _resolve_mic(self):
        sc = _require_soundcard()
        if self.mic_device:
            return sc.get_microphone(self.mic_device, include_loopback=False)
        return sc.default_microphone()

    def _resolve_loopback(self):
        sc = _require_soundcard()
        if _IS_MAC:
            # macOS captures system audio from a virtual loopback *input*
            # (BlackHole et al.), not a WASAPI/monitor loopback. The user must
            # install one and route output to it. If none is configured/found we
            # raise; start() catches this and records mic-only.
            if self.system_device:
                return sc.get_microphone(self.system_device, include_loopback=False)
            for m in sc.all_microphones():
                if _is_virtual_loopback(m.name):
                    return m
            raise RuntimeError(
                "no system-audio loopback device found. Install BlackHole "
                "(https://existential.audio/blackhole), route system output to "
                "it (e.g. via a Multi-Output Device), and select it under "
                "Settings")
        if self.system_device:
            return sc.get_microphone(self.system_device, include_loopback=True)
        # Loopback "microphone" for the default speaker.
        return sc.get_microphone(str(sc.default_speaker().name), include_loopback=True)

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        _require_soundcard()
        if self.capture_mic:
            try:
                mic = self._resolve_mic()
                t = threading.Thread(target=self._record, args=(mic, self._mic_buf, "mic"),
                                     name="nt-mic", daemon=True)
                self._threads.append(t)
                self.active_sources.append("mic")
            except Exception as exc:
                log.warning("Microphone unavailable, continuing without it: %s", exc)
        if self.capture_system:
            try:
                loop = self._resolve_loopback()
                t = threading.Thread(target=self._record, args=(loop, self._sys_buf, "system"),
                                     name="nt-sys", daemon=True)
                self._threads.append(t)
                self.active_sources.append("system")
            except Exception as exc:
                log.warning("System-audio loopback unavailable, continuing without it: %s", exc)

        if not self._threads:
            raise RuntimeError("No audio sources available (no mic and no loopback).")

        for t in self._threads:
            t.start()
        self._mixer_thread = threading.Thread(target=self._mixer, name="nt-mixer", daemon=True)
        self._mixer_thread.start()
        log.info("Audio capture started (sources: %s)", ", ".join(self.active_sources))

    def _record(self, device, store: list, label: str) -> None:
        blocksize = max(1, CAPTURE_RATE // 10)  # ~100 ms blocks
        try:
            with device.recorder(samplerate=CAPTURE_RATE, channels=None,
                                  blocksize=blocksize) as rec:
                while not self._stop.is_set():
                    data = rec.record(numframes=blocksize)
                    if data is None or len(data) == 0:
                        continue
                    mono = data.mean(axis=1) if data.ndim > 1 else data
                    with self._lock:
                        store.append(np.ascontiguousarray(mono, dtype=np.float32))
        except Exception as exc:
            log.error("Recorder '%s' stopped: %s", label, exc)

    def _drain(self, store: list) -> np.ndarray:
        with self._lock:
            frames = store[:]
            store.clear()
        if not frames:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(frames)

    def _mixer(self) -> None:
        while True:
            stopped = self._stop.wait(self.chunk_seconds)
            try:
                self._flush_chunk()
            except Exception as exc:
                log.error("Failed to write audio chunk: %s", exc)
            if stopped:
                break

    def _flush_chunk(self) -> None:
        mic = _resample(self._drain(self._mic_buf), CAPTURE_RATE, TARGET_RATE)
        sysa = _resample(self._drain(self._sys_buf), CAPTURE_RATE, TARGET_RATE)
        n = max(mic.size, sysa.size)
        if n == 0:
            return
        mix = np.zeros(n, dtype=np.float32)
        if mic.size:
            mix[:mic.size] += mic
        if sysa.size:
            mix[:sysa.size] += sysa
        peak = float(np.max(np.abs(mix))) if mix.size else 0.0
        if peak > 1.0:
            mix /= peak
        self._chunk_index += 1
        path = self.audio_dir / f"chunk_{self._chunk_index:05d}.wav"
        _write_wav(path, mix, TARGET_RATE)
        log.debug("Wrote chunk %s (%.1fs)", path.name, mix.size / TARGET_RATE)
        try:
            self.on_chunk(path)
        except Exception as exc:
            log.error("on_chunk callback failed: %s", exc)

    def stop(self) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout=5)
        if hasattr(self, "_mixer_thread"):
            self._mixer_thread.join(timeout=10)
        log.info("Audio capture stopped")
