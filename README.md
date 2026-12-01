# ULTRON

ULTRON is an open-source (**GPL-3.0-or-later**) standalone AI desktop voice assistant for **Windows and Linux**. It features a 3D neural-matrix HUD, local SQLite memory, on-device Kokoro text-to-speech, offline Whisper speech-to-text, and **Bring-Your-Own (BYO) API key & model** support across free and paid providers.

---

## Key Features

- **Plug & Play BYO AI (Free & Paid):** Works with Google Gemini, NVIDIA NIM (Nemotron), OpenRouter (`:free` models), Groq, OpenAI, Anthropic (Claude), local Ollama / LM Studio, and custom OpenAI-compatible endpoints.
- **Standalone Desktop Window:** Runs in a native window (`pywebview`) with zero browser dependency (falls back to default browser on Linux if WebKitGTK is missing).
- **100% Offline Voice I/O:**
  - **Speech Output:** On-device **Kokoro ONNX** TTS.
  - **Speech Input:** On-device **Whisper (`faster-whisper-tiny`)** with **Auto-Silence**, **Push-to-Talk**, and **Always-On** modes.
- **Persistent Local Memory & Actions:** Chat history with search/export, tasks, meeting summaries, and facts stored locally in SQLite—plus tool calling so ULTRON can manage tasks and facts from chat.
- **Privacy & Key Protection:** API keys are masked in the UI and encrypted with Windows DPAPI (`%LOCALAPPDATA%\ULTRON\.env`) on Windows, or saved with `0600` permissions (`~/.local/share/ultron/.env`) on Linux.

---

## System Requirements & Prerequisites

### Minimum Hardware
- **OS:** Windows 10 / 11 (64-bit) or 64-bit Linux
- **CPU:** Intel Core i3 (6th Gen) / AMD Ryzen equivalent or newer
- **RAM:** 12–16 GB recommended (3D WebGL HUD + local Kokoro TTS + local Whisper STT)
- **Graphics:** Integrated or dedicated GPU with WebGL support

### End-User Prerequisites (for Installers / Portable Builds)
- **No Python required:** Python 3.11 and all AI/voice libraries are already bundled inside the installer and portable packages.
- **Windows:** Requires **Microsoft Edge WebView2 Runtime** (pre-installed on Windows 11 and updated Windows 10). If missing on an older Windows 10 PC, install it from Microsoft's official page: <https://developer.microsoft.com/en-us/microsoft-edge/webview2/>.
- **Linux:**
  - **`.deb` (Ubuntu/Debian):** Dependencies (`python3-gi`, `gir1.2-webkit2-4.1`, `libportaudio2`) are installed automatically by `apt`.
  - **`.tar.gz` (Other Distros):** Install `python3-gi`, WebKitGTK (`gir1.2-webkit2-4.1`), and `libportaudio2` via your distro's package manager for the native window (otherwise ULTRON opens in your default browser).

---

## Install (Plug & Play)

### Windows
1. **Installer (`.exe`):** Download `ULTRON-Setup-*.exe` from **Releases** and run it.
   - *Windows SmartScreen note:* Because the community `.exe` is unsigned, Windows may show *"Windows protected your PC"*. Click **More info → Run anyway**.
2. **Portable (`.zip`, no install):** Download `ULTRON-portable-win64-*.zip`, extract anywhere (even a USB drive), and run `ULTRON.exe`. Data stays inside the extracted folder.
3. **Command-line install (no SmartScreen popup):**
   ```powershell
   irm https://raw.githubusercontent.com/ritesh-soni-logpile/Ultron/main/release/install.ps1 | iex
   ```

### Linux
- **Debian / Ubuntu (`.deb`):**
  ```bash
  sudo apt install ./ultron_*_amd64.deb
  ultron
  ```
- **Universal (`.tar.gz`) or 1-line install:**
  ```bash
  curl -fsSL https://raw.githubusercontent.com/ritesh-soni-logpile/Ultron/main/release/install.sh | bash
  ```

---

## First-Run Setup (Under 1 Minute)

On first launch, ULTRON opens **Quick Setup** automatically:
1. Pick a **Free** or **Paid** provider (or click **USE OLLAMA** if local Ollama is detected).
2. Click **Get API Key →** (if using a cloud provider) and paste your key.
3. Pick a pre-loaded model from the dropdown (or click **LOAD ALL** to fetch live models).
4. Click **TEST & SAVE** and **TEST MIC (1S)** to verify everything works before your first command.

---

## Build From Source (Developers Only)

Only required if you want to modify code or build installers yourself (**requires Python 3.11 and Git**):

```powershell
# Windows development
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe .\release\download_models.py
.\start.bat
```

```powershell
# Build Windows .exe installer + portable .zip (requires Inno Setup 6 or 7)
.\release\build-installer.ps1 -Version 1.0.0
```

```bash
# Build Linux .deb + .tar.gz
chmod +x ./release/build-linux.sh
./release/build-linux.sh 1.0.0
```

Pushing a `v*` tag triggers [`.github/workflows/release.yml`](.github/workflows/release.yml) to build and attach Windows and Linux packages to GitHub Releases.

---

## License

ULTRON source code is licensed under **GNU GPL v3 or later** ([LICENSE](LICENSE)). Third-party model, frontend, and package notices are documented in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and `LICENSES/`.
