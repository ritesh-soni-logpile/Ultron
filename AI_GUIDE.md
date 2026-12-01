# ULTRON Project Guide

ULTRON is a Windows desktop app with a local FastAPI service and a plain
HTML/CSS/JavaScript HUD. Keep changes focused and preserve the existing HUD,
Gemini, local speech, and local persistence paths.

## Project rules

- Do not hardcode a machine-specific checkout path. Resolve source paths through
  `backend.config`.
- Keep the frontend dependency-free and use the locally vendored Three.js file.
- Keep user settings, database records, and custom skills out of the install
  directory in packaged builds. The packaged app stores them under
  `%LOCALAPPDATA%\ULTRON`.
- Never commit `.env`, `data/` contents, API keys, OAuth tokens, or Kokoro model
  files. The release scripts download model files and verify their SHA-256 hashes.
- The public Windows installer uses the dependencies in
  `requirements-release.txt`; optional Piper support remains in the source
  requirements and is not bundled into the installer. The bundled phonemizer
  dependency is GPL-3.0-or-later, which is why the app uses GPL-3.0-or-later.

## Key files

| File | Purpose |
| --- | --- |
| `backend/config.py` | Source and packaged paths, DPAPI-protected Gemini key, settings |
| `backend/main.py` | Local API, Gemini model listing, chat stream, persistence routes |
| `backend/brain.py` | Gemini calls, concise assistant voice, memory and skill context |
| `backend/memory.py` | SQLite chat, tasks, notes, and saved facts |
| `backend/skills_loader.py` | Read, match, and save Markdown skills |
| `backend/tts.py` | Local Kokoro speech and optional source-only Piper fallback |
| `backend/google_apis.py` | Optional YouTube and Google Calendar integrations |
| `frontend/index.html` | HUD structure |
| `frontend/core3d.js` | Three.js core visual and animation states |
| `frontend/app.js` | HUD controls, microphone, Web Audio, Gemini settings and chat |
| `frontend/style.css` | HUD layout and theme |
| `ultron_launcher.py` | Packaged desktop entry point and local browser window |
| `release/download-models.ps1` | Download and verify Kokoro model assets |
| `release/build-installer.ps1` | Build the Windows app and one-file installer |
| `.github/workflows/release.yml` | Build and attach installer when a `v*` tag is pushed |

## Development

Use Python 3.11. Install `requirements.txt`, run `release/download-models.ps1`,
then launch `start.bat`. For a packaged release, use Python 3.11 and Inno Setup 6
with `release/build-installer.ps1 -Version 1.0.0`.

## Data flow

- The local service binds to loopback only.
- Gemini chat and model discovery go directly to Google's API with the user's
  key. The app does not ship a shared API key or relay service.
- Kokoro speech synthesis runs locally. Microphone transcription uses the
  browser's speech-recognition service.
- Development settings are read from the ignored project `.env`. Packaged
  settings and the SQLite database live in the user's local application data.
