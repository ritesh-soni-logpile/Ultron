#!/usr/bin/env bash
set -euo pipefail

VERSION="${1:-1.0.3}"
VERSION="${VERSION#v}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements-release.txt
.venv/bin/python release/download_models.py

mkdir -p release-output

.venv/bin/python -m PyInstaller \
  --noconfirm --clean --windowed \
  --name "ULTRON" \
  --add-data "frontend:frontend" \
  --add-data "skills:skills" \
  --collect-all "kokoro_onnx" \
  --collect-all "faster_whisper" \
  --collect-all "espeakng_loader" \
  ultron_launcher.py

cd dist
zip -r "../release-output/ULTRON-macos-${VERSION}.zip" ULTRON.app
echo "Built release-output/ULTRON-macos-${VERSION}.zip"
