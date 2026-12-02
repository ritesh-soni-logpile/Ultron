"""Central paths and settings for source runs and packaged Windows installs."""

import base64
import ctypes
import os
import shutil
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from dotenv import load_dotenv
from ctypes import wintypes

IS_FROZEN = bool(getattr(sys, "frozen", False))
BASE_DIR = (
    Path(sys.executable).resolve().parent
    if IS_FROZEN
    else Path(__file__).resolve().parent.parent
)
RESOURCE_DIR = (
    BASE_DIR / "_internal"
    if IS_FROZEN and (BASE_DIR / "_internal").is_dir()
    else BASE_DIR
)
FRONTEND_DIR = RESOURCE_DIR / "frontend"
MODELS_DIR = RESOURCE_DIR / "models"
WHISPER_MODEL_DIR = MODELS_DIR / "whisper"

_DLL_DIR_HANDLES: list[Any] = []
if IS_FROZEN and os.name == "nt" and hasattr(os, "add_dll_directory"):
    # Keep DLL directory handles alive at module level so ctranslate2/onnxruntime resolve.
    for _dll_dir in (RESOURCE_DIR, BASE_DIR):
        if _dll_dir.is_dir():
            _DLL_DIR_HANDLES.append(os.add_dll_directory(str(_dll_dir)))

IS_PORTABLE = bool(
    IS_FROZEN
    and ((BASE_DIR / ".portable").is_file() or os.getenv("ULTRON_PORTABLE", "").strip() == "1")
)

if IS_FROZEN and IS_PORTABLE:
    DATA_DIR = BASE_DIR / "data"
    SKILLS_DIR = BASE_DIR / "skills"
    CACHE_DIR = BASE_DIR / "cache"
    SETTINGS_PATH = BASE_DIR / ".env"
elif IS_FROZEN:
    # Installed files live under Program Files/LocalAppData (Windows) or
    # XDG_DATA_HOME (Linux). Keep all user data in the current user's profile.
    if os.name == "nt":
        LOCAL_APP_DATA = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        DATA_DIR = LOCAL_APP_DATA / "ULTRON"
    else:
        XDG_DATA_HOME = Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local" / "share"))
        DATA_DIR = XDG_DATA_HOME / "ultron"
    SKILLS_DIR = DATA_DIR / "skills"
    CACHE_DIR = DATA_DIR / "cache"
    SETTINGS_PATH = DATA_DIR / ".env"
else:
    DATA_DIR = BASE_DIR / "data"
    SKILLS_DIR = BASE_DIR / "skills"
    CACHE_DIR = BASE_DIR / ".cache"
    SETTINGS_PATH = BASE_DIR / ".env"

DATA_DIR.mkdir(parents=True, exist_ok=True)
SKILLS_DIR.mkdir(parents=True, exist_ok=True)
if not IS_FROZEN:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)

if IS_FROZEN and not any(SKILLS_DIR.glob("*.md")):
    bundled_skills = RESOURCE_DIR / "skills"
    if bundled_skills.is_dir():
        for skill_file in bundled_skills.glob("*.md"):
            shutil.copy2(skill_file, SKILLS_DIR / skill_file.name)

# In a packaged install settings are kept next to the user's local data, never in
# the installer directory. Development builds continue to use the project .env.
load_dotenv(SETTINGS_PATH)


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi_transform(value: bytes, *, protect: bool) -> bytes:
    """Encrypt or decrypt bytes for the current Windows user with DPAPI."""
    if os.name != "nt":
        return value

    source_buffer = ctypes.create_string_buffer(value)
    source = _DataBlob(
        len(value), ctypes.cast(source_buffer, ctypes.POINTER(ctypes.c_ubyte))
    )
    result = _DataBlob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    flags = 0x1  # CRYPTPROTECT_UI_FORBIDDEN
    blob_pointer = ctypes.POINTER(_DataBlob)
    crypt32.CryptProtectData.argtypes = [
        blob_pointer, wintypes.LPCWSTR, blob_pointer, wintypes.LPVOID,
        wintypes.LPVOID, wintypes.DWORD, blob_pointer
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [
        blob_pointer, ctypes.POINTER(wintypes.LPWSTR), blob_pointer,
        wintypes.LPVOID, wintypes.LPVOID, wintypes.DWORD, blob_pointer
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    if protect:
        ok = crypt32.CryptProtectData(
            ctypes.byref(source), "ULTRON Gemini API key", None, None, None,
            flags, ctypes.byref(result)
        )
    else:
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(source), None, None, None, None, flags, ctypes.byref(result)
        )
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.pbData, result.cbData)
    finally:
        kernel32.LocalFree(result.pbData)


def _load_secret(dpapi_env: str, plain_env: str) -> str:
    encrypted = os.getenv(dpapi_env, "").strip()
    if encrypted and os.name == "nt":
        try:
            protected = base64.b64decode(encrypted, validate=True)
            return _dpapi_transform(protected, protect=False).decode("utf-8").strip()
        except Exception:
            return ""
    return os.getenv(plain_env, "").strip()


PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "gemini": {
        "label": "Google Gemini (Free & Paid)",
        "base_url": "",
        "default_model": "gemini-3.5-flash-lite",
        "recommended_models": [
            "gemini-3.5-flash-lite",
            "gemini-3.8-flash",
            "gemini-2.5-flash",
            "gemini-2.5-pro",
        ],
        "requires_key": True,
    },
    "nvidia": {
        "label": "NVIDIA NIM / Nemotron (Free & Paid)",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "default_model": "nvidia/llama-3.3-nemotron-super-49b-v1.5",
        "recommended_models": [
            "nvidia/llama-3.3-nemotron-super-49b-v1.5",
            "nvidia/llama-3.1-nemotron-70b-instruct",
            "meta/llama-3.3-70b-instruct",
        ],
        "requires_key": True,
    },
    "openrouter": {
        "label": "OpenRouter (Free & Paid)",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "nvidia/llama-3.1-nemotron-70b-instruct:free",
        "recommended_models": [
            "nvidia/llama-3.1-nemotron-70b-instruct:free",
            "meta-llama/llama-3.3-70b-instruct:free",
            "google/gemma-3-27b-it:free",
        ],
        "requires_key": True,
    },
    "groq": {
        "label": "Groq (Free & Paid)",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
        "recommended_models": [
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
        ],
        "requires_key": True,
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "recommended_models": [
            "gpt-4o-mini",
            "gpt-4.1-mini",
            "gpt-4o",
        ],
        "requires_key": True,
    },
    "anthropic": {
        "label": "Anthropic (Claude)",
        "base_url": "https://api.anthropic.com/v1",
        "default_model": "claude-3-5-haiku-latest",
        "recommended_models": [
            "claude-3-5-haiku-latest",
            "claude-3-7-sonnet-latest",
        ],
        "requires_key": True,
    },
    "ollama": {
        "label": "Ollama (Local / Free)",
        "base_url": "http://localhost:11434/v1",
        "default_model": "llama3.2",
        "recommended_models": [
            "llama3.2",
            "qwen2.5:7b",
            "mistral",
        ],
        "requires_key": False,
    },
    "custom": {
        "label": "Custom OpenAI-Compatible (LM Studio, etc.)",
        "base_url": "http://localhost:1234/v1",
        "default_model": "",
        "recommended_models": [],
        "requires_key": False,
    },
}

DB_PATH = DATA_DIR / "ultron_memory.db"

GEMINI_API_KEY = _load_secret("GEMINI_API_KEY_DPAPI", "GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
if LLM_PROVIDER not in PROVIDER_PRESETS:
    LLM_PROVIDER = "gemini"
LLM_API_KEY = _load_secret("LLM_API_KEY_DPAPI", "LLM_API_KEY") or (
    GEMINI_API_KEY if LLM_PROVIDER == "gemini" else ""
)
LLM_BASE_URL = os.getenv(
    "LLM_BASE_URL", str(PROVIDER_PRESETS[LLM_PROVIDER]["base_url"])
).strip()
LLM_MODEL = os.getenv(
    "LLM_MODEL",
    GEMINI_MODEL if LLM_PROVIDER == "gemini" else str(PROVIDER_PRESETS[LLM_PROVIDER]["default_model"]),
).strip()


def get_active_api_key(provider: str | None = None) -> str:
    prov = (provider or LLM_PROVIDER).strip().lower()
    if prov == "gemini":
        return GEMINI_API_KEY or (LLM_API_KEY if LLM_PROVIDER == "gemini" else "")
    if prov == LLM_PROVIDER:
        return LLM_API_KEY
    return ""


def is_llm_ready() -> bool:
    preset = PROVIDER_PRESETS.get(LLM_PROVIDER, {})
    if not preset.get("requires_key", True):
        return bool(LLM_MODEL and (LLM_BASE_URL or preset.get("base_url")))
    return bool(get_active_api_key(LLM_PROVIDER))

PIPER_MODEL_PATH = os.getenv("PIPER_MODEL_PATH", "").strip()

KOKORO_MODEL_PATH = os.getenv(
    "KOKORO_MODEL_PATH", str(MODELS_DIR / "kokoro-v1.0.onnx")
).strip()
KOKORO_VOICES_PATH = os.getenv(
    "KOKORO_VOICES_PATH", str(MODELS_DIR / "voices-v1.0.bin")
).strip()
KOKORO_VOICE = os.getenv("KOKORO_VOICE", "bm_george").strip()
KOKORO_SPEED = float(os.getenv("KOKORO_SPEED", "0.95"))
MIC_MODE = os.getenv("MIC_MODE", "auto").strip().lower()
if MIC_MODE not in ("auto", "ptt", "always_on"):
    MIC_MODE = "auto"

DEFAULT_SYMBOLS = "^NSEI,^BSESN,RELIANCE.NS,TCS.NS,HDFCBANK.NS,INFY.NS"
STOCK_SYMBOLS = [
    s.strip()
    for s in os.getenv("STOCK_SYMBOLS", DEFAULT_SYMBOLS).split(",")
    if s.strip()
]

YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "").strip()
YOUTUBE_CHANNEL_ID = os.getenv("YOUTUBE_CHANNEL_ID", "").strip()
META_ACCESS_TOKEN = _load_secret("META_ACCESS_TOKEN_DPAPI", "META_ACCESS_TOKEN")
IG_USER_ID = os.getenv("IG_USER_ID", "").strip()
GOOGLE_CLIENT_SECRET_PATH = os.getenv("GOOGLE_CLIENT_SECRET_PATH", "").strip()
GOOGLE_TOKEN_PATH = DATA_DIR / "google_token.json"

HOST = os.getenv("HOST", "127.0.0.1").strip()
PORT = int(os.getenv("PORT", "8123"))


def _encrypt_env_secret(
    remaining: dict[str, str],
    clear_set: set[str],
    plain_key: str,
    dpapi_key: str,
) -> str | None:
    secret = remaining.pop(plain_key, None)
    if secret:
        clear_set.discard(plain_key)
        clear_set.discard(dpapi_key)
        if os.name == "nt":
            encrypted = _dpapi_transform(secret.encode("utf-8"), protect=True)
            remaining[dpapi_key] = base64.b64encode(encrypted).decode("ascii")
        else:
            remaining[plain_key] = secret
    if plain_key in clear_set:
        clear_set.add(dpapi_key)
    return secret


def save_settings(
    updates: dict[str, str], clear_keys: list[str] | None = None
) -> None:
    """Update .env keys in-place and refresh module globals."""
    global GEMINI_API_KEY, GEMINI_MODEL, KOKORO_VOICE, KOKORO_SPEED, MIC_MODE
    global LLM_PROVIDER, LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
    global STOCK_SYMBOLS, YOUTUBE_API_KEY, YOUTUBE_CHANNEL_ID
    global META_ACCESS_TOKEN, IG_USER_ID
    global GOOGLE_CLIENT_SECRET_PATH

    clear_set = set(clear_keys or [])
    optional_text_keys = {
        "YOUTUBE_CHANNEL_ID",
        "IG_USER_ID",
        "GOOGLE_CLIENT_SECRET_PATH",
        "STOCK_SYMBOLS",
        "LLM_BASE_URL",
    }
    for key in list(updates.keys()):
        val = updates[key]
        if key in optional_text_keys and val is not None and val.strip() == "":
            clear_set.add(key)

    env_path = SETTINGS_PATH
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    remaining = {k: v.strip() for k, v in updates.items() if v is not None and v.strip() != ""}

    if remaining.get("LLM_BASE_URL"):
        parsed_url = urlparse(remaining["LLM_BASE_URL"])
        if parsed_url.scheme.lower() not in ("http", "https") or not parsed_url.netloc:
            raise ValueError("LLM_BASE_URL must start with http:// or https://")

    if remaining.get("LLM_PROVIDER"):
        prov = remaining["LLM_PROVIDER"].lower()
        remaining["LLM_PROVIDER"] = prov if prov in PROVIDER_PRESETS else "gemini"

    api_key = _encrypt_env_secret(remaining, clear_set, "GEMINI_API_KEY", "GEMINI_API_KEY_DPAPI")
    llm_key = _encrypt_env_secret(remaining, clear_set, "LLM_API_KEY", "LLM_API_KEY_DPAPI")
    meta_token = _encrypt_env_secret(remaining, clear_set, "META_ACCESS_TOKEN", "META_ACCESS_TOKEN_DPAPI")

    new_lines = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in clear_set and key not in remaining:
                continue
            if key == "GEMINI_API_KEY" and os.name == "nt" and api_key:
                continue
            if key == "LLM_API_KEY" and os.name == "nt" and llm_key:
                continue
            if key == "META_ACCESS_TOKEN" and os.name == "nt" and meta_token:
                continue
            if key in remaining:
                new_lines.append(f"{key}={remaining.pop(key)}")
                continue
        new_lines.append(line)

    for key, val in remaining.items():
        new_lines.append(f"{key}={val}")

    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    if os.name != "nt":
        try:
            os.chmod(env_path, 0o600)
        except OSError:
            pass

    if "GEMINI_API_KEY" in clear_set:
        GEMINI_API_KEY = ""
    elif api_key:
        GEMINI_API_KEY = api_key

    if updates.get("GEMINI_MODEL"):
        GEMINI_MODEL = updates["GEMINI_MODEL"].strip()

    if updates.get("LLM_PROVIDER"):
        prov = updates["LLM_PROVIDER"].strip().lower()
        if prov in PROVIDER_PRESETS:
            LLM_PROVIDER = prov

    if "LLM_API_KEY" in clear_set:
        LLM_API_KEY = ""
    elif llm_key:
        LLM_API_KEY = llm_key
    elif LLM_PROVIDER == "gemini" and api_key:
        LLM_API_KEY = api_key

    if "LLM_BASE_URL" in clear_set:
        LLM_BASE_URL = ""
    elif updates.get("LLM_BASE_URL"):
        LLM_BASE_URL = updates["LLM_BASE_URL"].strip()

    if updates.get("LLM_MODEL"):
        LLM_MODEL = updates["LLM_MODEL"].strip()
        if LLM_PROVIDER == "gemini":
            GEMINI_MODEL = LLM_MODEL
    elif updates.get("GEMINI_MODEL") and LLM_PROVIDER == "gemini":
        LLM_MODEL = GEMINI_MODEL

    if updates.get("KOKORO_VOICE"):
        KOKORO_VOICE = updates["KOKORO_VOICE"].strip()
    if updates.get("KOKORO_SPEED"):
        try:
            KOKORO_SPEED = max(0.5, min(2.0, float(updates["KOKORO_SPEED"])))
        except ValueError:
            pass
    if updates.get("MIC_MODE"):
        mode = updates["MIC_MODE"].strip().lower()
        if mode in ("auto", "ptt", "always_on"):
            MIC_MODE = mode

    if "STOCK_SYMBOLS" in clear_set:
        STOCK_SYMBOLS = [s.strip() for s in DEFAULT_SYMBOLS.split(",") if s.strip()]
    elif updates.get("STOCK_SYMBOLS"):
        STOCK_SYMBOLS = [s.strip() for s in updates["STOCK_SYMBOLS"].split(",") if s.strip()]

    if "YOUTUBE_API_KEY" in clear_set:
        YOUTUBE_API_KEY = ""
    elif updates.get("YOUTUBE_API_KEY"):
        YOUTUBE_API_KEY = updates["YOUTUBE_API_KEY"].strip()

    if "YOUTUBE_CHANNEL_ID" in clear_set:
        YOUTUBE_CHANNEL_ID = ""
    elif updates.get("YOUTUBE_CHANNEL_ID"):
        YOUTUBE_CHANNEL_ID = updates["YOUTUBE_CHANNEL_ID"].strip()

    if "META_ACCESS_TOKEN" in clear_set:
        META_ACCESS_TOKEN = ""
    elif meta_token:
        META_ACCESS_TOKEN = meta_token

    if "IG_USER_ID" in clear_set:
        IG_USER_ID = ""
    elif updates.get("IG_USER_ID"):
        IG_USER_ID = updates["IG_USER_ID"].strip()

    if "GOOGLE_CLIENT_SECRET_PATH" in clear_set:
        GOOGLE_CLIENT_SECRET_PATH = ""
    elif updates.get("GOOGLE_CLIENT_SECRET_PATH"):
        GOOGLE_CLIENT_SECRET_PATH = updates["GOOGLE_CLIENT_SECRET_PATH"].strip()
