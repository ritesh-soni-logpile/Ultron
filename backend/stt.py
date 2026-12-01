"""
stt.py - Local offline Speech-to-Text using bundled faster-whisper + native sounddevice capture.
"""

from __future__ import annotations

import io
import threading
import time
from typing import Any

import numpy as np

from backend import config

SAMPLE_RATE = 16000
_whisper_cache = None
_whisper_lock = threading.Lock()


def is_stt_ready() -> bool:
    return (config.WHISPER_MODEL_DIR / "model.bin").is_file()


def _get_whisper():
    global _whisper_cache
    if not is_stt_ready():
        return None
    with _whisper_lock:
        if _whisper_cache is None:
            from faster_whisper import WhisperModel

            _whisper_cache = WhisperModel(
                str(config.WHISPER_MODEL_DIR),
                device="cpu",
                compute_type="int8",
                local_files_only=True,
            )
        return _whisper_cache


def transcribe_audio(audio_bytes: bytes) -> str:
    """Transcribe encoded audio bytes (WAV/WebM/Opus) to plain text."""
    model = _get_whisper()
    if model is None or not audio_bytes:
        return ""
    segments, _ = model.transcribe(io.BytesIO(audio_bytes), beam_size=1)
    return " ".join(seg.text.strip() for seg in segments if seg.text).strip()


def transcribe_samples(samples: np.ndarray) -> str:
    """Transcribe a 16 kHz mono float32 numpy array to plain text."""
    model = _get_whisper()
    if model is None or samples.size < SAMPLE_RATE * 0.2:
        return ""
    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
    segments, _ = model.transcribe(audio, beam_size=1)
    return " ".join(seg.text.strip() for seg in segments if seg.text).strip()


class _NativeRecorder:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stream = None
        self._chunks: list[np.ndarray] = []
        self._recording = False
        self._transcribing = False
        self._mode = "auto"
        self._level = 0.0
        self._seq = 0
        self._last_text = ""
        self._last_error = ""
        self._heard_speech = False
        self._last_speech_at = 0.0
        self._started_at = 0.0

    def _callback(self, indata, _frames, _time_info, _status) -> None:
        mono = indata[:, 0].copy()
        rms = float(np.sqrt(np.mean(mono * mono)))
        now = time.monotonic()
        auto_finish = False

        with self._lock:
            if not self._recording:
                return
            self._chunks.append(mono)
            self._level = min(1.0, max(0.0, (rms - 0.006) * 14.0))
            if rms > 0.015:
                self._heard_speech = True
                self._last_speech_at = now
            elif self._mode == "auto":
                if self._heard_speech and (now - self._last_speech_at) >= 1.35:
                    auto_finish = True
                elif (now - self._started_at) >= 20.0:
                    auto_finish = True

        if auto_finish:
            threading.Thread(target=self.stop, daemon=True).start()

    def start(self, mode: str = "auto") -> dict[str, Any]:
        self.stop(transcribe=False)
        try:
            import sounddevice as sd
        except Exception as exc:
            return {"ok": False, "error": f"Audio driver unavailable: {exc}"}

        with self._lock:
            self._chunks = []
            self._recording = True
            self._transcribing = False
            self._mode = mode if mode in ("auto", "ptt", "always_on") else "auto"
            if self._mode == "always_on":
                self._mode = "auto"
            self._level = 0.0
            self._last_error = ""
            self._heard_speech = False
            now = time.monotonic()
            self._started_at = now
            self._last_speech_at = now

        try:
            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=1024,
                callback=self._callback,
            )
            stream.start()
            with self._lock:
                self._stream = stream
            return {"ok": True}
        except Exception as exc:
            with self._lock:
                self._recording = False
                self._stream = None
                self._last_error = f"Microphone could not be opened: {exc}"
            return {"ok": False, "error": self._last_error}

    def stop(self, transcribe: bool = True) -> dict[str, Any]:
        with self._lock:
            stream = self._stream
            self._stream = None
            was_recording = self._recording
            self._recording = False
            self._level = 0.0
            chunks = list(self._chunks) if transcribe else []
            self._chunks = []
            if transcribe and chunks:
                self._transcribing = True

        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

        if not transcribe or not was_recording or not chunks:
            with self._lock:
                self._transcribing = False
            return {"ok": True, "text": ""}

        try:
            audio = np.concatenate(chunks)
            text = transcribe_samples(audio)
            with self._lock:
                self._transcribing = False
                self._last_text = text
                self._seq += 1
            return {"ok": True, "text": text, "seq": self._seq}
        except Exception as exc:
            with self._lock:
                self._transcribing = False
                self._last_error = str(exc)
                self._seq += 1
            return {"ok": False, "error": str(exc)}

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "recording": self._recording,
                "transcribing": self._transcribing,
                "level": round(self._level, 3),
                "seq": self._seq,
                "text": self._last_text,
                "error": self._last_error,
            }


_recorder = _NativeRecorder()


def start_recording(mode: str = "auto") -> dict[str, Any]:
    if not is_stt_ready():
        return {"ok": False, "error": "Offline Whisper model is missing."}
    return _recorder.start(mode=mode)


def stop_recording() -> dict[str, Any]:
    return _recorder.stop(transcribe=True)


def get_recording_status() -> dict[str, Any]:
    return _recorder.status()


def test_mic(duration: float = 1.0) -> dict[str, Any]:
    """Record a short sample to verify OS microphone permissions and signal level."""
    try:
        import sounddevice as sd

        frames = int(SAMPLE_RATE * max(0.3, min(2.0, duration)))
        audio = sd.rec(frames, samplerate=SAMPLE_RATE, channels=1, dtype="float32")
        sd.wait()
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if peak < 0.004:
            return {
                "ok": False,
                "peak": round(peak, 4),
                "message": "Microphone opened, but no audio signal was detected. Check OS mic privacy or input device.",
            }
        return {
            "ok": True,
            "peak": round(peak, 4),
            "message": "Microphone signal detected.",
        }
    except Exception as exc:
        return {"ok": False, "peak": 0.0, "message": f"Microphone test failed: {exc}"}
