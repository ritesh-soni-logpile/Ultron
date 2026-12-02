# ULTRON

ULTRON is a free, open-source desktop AI voice assistant for Windows and Linux.

You bring your own AI key (free or paid) or run a local model on your PC. Everything else stays on your machine: your voice, your tasks, your notes, and your chat history.

## What ULTRON Does

- **Works with any AI provider:** Google Gemini, NVIDIA Nemotron, OpenRouter free models, Groq, OpenAI, Claude, or local Ollama and LM Studio.
- **Offline voice in and out:** Speaks using local Kokoro voices and listens using local Whisper speech-to-text, with Auto-Silence, Push-to-Talk, and Always-On mic modes.
- **Memory and tasks:** Saves tasks, notes, facts, and searchable chat history in a local SQLite database.
- **Creator tools:** Includes a YouTube Growth Hub (live channel stats, 365-day watch-hour tracking toward 4,000 hrs, recent uploads, subscriber tracker, and video packs), a Social Growth Hub for Instagram, Threads, and Facebook, plus custom `.md` skills.
- **Upload Approval Queue & Reminders:** Receives videos and carousels from ClipPulse, nudges you on schedule so nothing gets forgotten, uploads to YouTube via official Google OAuth after you click Approve, and preps captions/folders in 1 click for Instagram, Threads, and Facebook.
- **Google Calendar sync:** Optional read-only calendar view on the right panel.

## Install

End users don't need Python installed. Everything's bundled inside the download.

### Windows

- **Standard installer (recommended):** Download `ULTRON-Setup-1.0.2.exe` from the [Releases](https://github.com/ritesh-soni-logpile/Ultron/releases) page and run it.
  - *SmartScreen note:* Since this is a free community build without a paid signing certificate, Windows may show "Windows protected your PC". Click **More info**, then **Run anyway**.
- **Portable (no install):** Download `ULTRON-portable-win64-1.0.2.zip`, extract it anywhere, and open `ULTRON.exe`.
- **PowerShell install (skips the SmartScreen popup):**
  ```powershell
  irm https://raw.githubusercontent.com/ritesh-soni-logpile/Ultron/main/release/install.ps1 | iex
  ```

*Windows 10 note:* Windows 11 includes Edge WebView2 by default. If an older Windows 10 PC asks for it, grab it from Microsoft's page: https://developer.microsoft.com/en-us/microsoft-edge/webview2/

### Linux

- **Ubuntu / Debian (`.deb`):**
  ```bash
  sudo apt install ./ultron_1.0.2_amd64.deb
  ultron
  ```
- **Other distros (`.tar.gz` or one-line install):**
  ```bash
  curl -fsSL https://raw.githubusercontent.com/ritesh-soni-logpile/Ultron/main/release/install.sh | bash
  ```
  For the native window on non-Debian distros, install `python3-gi`, `gir1.2-webkit2-4.1` (or `4.0`), and `libportaudio2`. If WebKitGTK isn't installed, ULTRON opens in your default browser instead.

## First-Time Setup

When you open ULTRON for the first time, the Quick Setup panel opens automatically:

1. Pick a free or paid AI provider (or click **USE OLLAMA** if Ollama is running on your PC).
2. Click **Get API Key**, paste your key, and pick a model from the list.
3. Click **TEST & SAVE**, then click **TEST MIC (1S)** to check your microphone.

Your API keys stay masked in the app and are encrypted with Windows DPAPI on Windows (or saved with user-only `0600` permissions on Linux).

## Minimum PC Requirements

- 64-bit Windows 10/11 or 64-bit Linux
- Intel Core i3 (6th Gen) / AMD Ryzen equivalent or newer
- 12 to 16 GB RAM (for the 3D core, local voice output, and local Whisper mic)
- Integrated or dedicated GPU with WebGL support

## Build From Source (Developers)

Requires Python 3.11 and Git:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe .\release\download_models.py
.\start.bat
```

To build packages yourself, run `.\release\build-installer.ps1 -Version 1.0.2` on Windows (requires Inno Setup 6 or 7) or `./release/build-linux.sh 1.0.2` on Linux.

## License

Open-source under GNU GPL v3 or later ([LICENSE](LICENSE)). Third-party notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and `LICENSES/`.
