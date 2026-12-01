"""
tts.py - Local Text-to-Speech using Kokoro ONNX (primary) or Piper TTS (fallback).
If neither model is present, the frontend falls back to Browser Speech.
"""

import io
import re
import wave
from pathlib import Path
import numpy as np
from backend import config

_kokoro_cache = None
_piper_cache = None
_loaded_piper_path = ""


def _clean_for_speech(text: str) -> str:
    """Strip markdown clutter so local TTS speaks naturally."""
    cleaned = re.sub(r"```[\s\S]*?```", " ", text)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"^\s{0,3}#{1,6}\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*[-*+]\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"\*([^*]+)\*", r"\1", cleaned)
    cleaned = re.sub(r"__([^_]+)__", r"\1", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def is_kokoro_ready() -> bool:
    return Path(config.KOKORO_MODEL_PATH).is_file() and Path(config.KOKORO_VOICES_PATH).is_file()


def is_piper_ready() -> bool:
    # Kept compatible with frontend/app.js so local TTS plays automatically
    if is_kokoro_ready():
        return True
    return bool(config.PIPER_MODEL_PATH) and Path(config.PIPER_MODEL_PATH).is_file()


def _configure_frozen_espeak() -> None:
    if not config.IS_FROZEN:
        return
    try:
        import espeakng_loader
        from phonemizer.backend.espeak.wrapper import EspeakWrapper

        pkg_dir = config.RESOURCE_DIR / "espeakng_loader"
        lib_path = espeakng_loader.get_library_path()
        data_path = espeakng_loader.get_data_path()
        if not Path(lib_path).exists() and pkg_dir.is_dir():
            lib_name = Path(lib_path).name
            candidate_lib = pkg_dir / lib_name
            if candidate_lib.is_file():
                lib_path = str(candidate_lib)
        if not Path(data_path).exists() and (pkg_dir / "espeak-ng-data").is_dir():
            data_path = str(pkg_dir / "espeak-ng-data")
        if Path(lib_path).exists():
            EspeakWrapper.set_library(lib_path)
        if Path(data_path).exists():
            EspeakWrapper.set_data_path(data_path)
    except Exception:
        pass


def _get_kokoro():
    global _kokoro_cache
    if not is_kokoro_ready():
        return None
    if _kokoro_cache is None:
        _configure_frozen_espeak()
        from kokoro_onnx import Kokoro

        _kokoro_cache = Kokoro(config.KOKORO_MODEL_PATH, config.KOKORO_VOICES_PATH)
    return _kokoro_cache


def _get_piper():
    global _piper_cache, _loaded_piper_path
    if not config.PIPER_MODEL_PATH or not Path(config.PIPER_MODEL_PATH).is_file():
        return None
    if _piper_cache is not None and _loaded_piper_path == config.PIPER_MODEL_PATH:
        return _piper_cache

    from piper.voice import PiperVoice

    _piper_cache = PiperVoice.load(config.PIPER_MODEL_PATH)
    _loaded_piper_path = config.PIPER_MODEL_PATH
    return _piper_cache


def _float_to_wav_bytes(samples: np.ndarray, sample_rate: int) -> bytes:
    pcm = np.clip(samples, -1.0, 1.0)
    pcm16 = (pcm * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm16.tobytes())
    return buf.getvalue()


def synthesize_wav(text: str) -> bytes | None:
    """Synthesize text to WAV bytes using Kokoro ONNX (or Piper fallback)."""
    clean = _clean_for_speech(text)
    if not clean:
        return None

    kokoro = _get_kokoro()
    if kokoro is not None:
        voice = config.KOKORO_VOICE or "bm_george"
        lang = "en-gb" if voice.startswith("b") else "en-us"
        samples, sample_rate = kokoro.create(
            clean, voice=voice, speed=config.KOKORO_SPEED, lang=lang
        )
        return _float_to_wav_bytes(samples, sample_rate)

    piper = _get_piper()
    if piper is not None:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav_file:
            piper.synthesize(clean, wav_file)
        return buf.getvalue()

    return None
