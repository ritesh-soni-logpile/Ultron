#!/usr/bin/env bash
set -euo pipefail

VERSION="${1:-1.0.0}"
VERSION="${VERSION#v}"
if [[ ! "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+([.-][A-Za-z0-9.-]+)?$ ]]; then
  echo "Version must look like 1.0.0 or 1.0.0-beta.1." >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
WORK_ROOT="$PROJECT_ROOT/release-work-linux"
VENV_DIR="$WORK_ROOT/venv"
BUILD_PYTHON="$VENV_DIR/bin/python"
MODELS_PATH="$WORK_ROOT/package/models"
DIST_PATH="$WORK_ROOT/dist"
APP_DIST="$DIST_PATH/ULTRON"
LICENSE_PATH="$APP_DIST/licenses"
OUTPUT_DIR="$PROJECT_ROOT/release-output"

mkdir -p "$WORK_ROOT" "$MODELS_PATH" "$OUTPUT_DIR"

if [[ ! -x "$BUILD_PYTHON" ]]; then
  python3 -m venv "$VENV_DIR"
fi

"$BUILD_PYTHON" -m pip install --disable-pip-version-check \
  -r "$PROJECT_ROOT/requirements-release.txt" \
  -r "$SCRIPT_DIR/requirements-build.txt"

"$BUILD_PYTHON" "$SCRIPT_DIR/download_models.py" "$MODELS_PATH"

rm -rf "$DIST_PATH"
"$BUILD_PYTHON" -m PyInstaller --noconfirm --clean --onedir \
  --name ULTRON \
  --workpath "$WORK_ROOT/pyinstaller-work" \
  --distpath "$DIST_PATH" \
  --specpath "$WORK_ROOT" \
  --collect-all kokoro_onnx \
  --collect-all onnxruntime \
  --collect-all espeakng_loader \
  --collect-all faster_whisper \
  --collect-all ctranslate2 \
  --collect-all av \
  --collect-all sounddevice \
  --collect-all webview \
  --collect-all google.genai \
  --collect-all googleapiclient \
  --collect-all yfinance \
  --hidden-import google.auth.transport.requests \
  --hidden-import google_auth_oauthlib.flow \
  --add-data "$PROJECT_ROOT/frontend:frontend" \
  --add-data "$PROJECT_ROOT/skills:skills" \
  --add-data "$MODELS_PATH:models" \
  "$PROJECT_ROOT/ultron_launcher.py"

cp "$PROJECT_ROOT/LICENSE" "$APP_DIST/LICENSE"
cp "$PROJECT_ROOT/THIRD_PARTY_NOTICES.md" "$APP_DIST/THIRD_PARTY_NOTICES.md"
mkdir -p "$LICENSE_PATH"
cp -r "$PROJECT_ROOT/LICENSES/"* "$LICENSE_PATH/"
"$BUILD_PYTHON" "$SCRIPT_DIR/generate_licenses.py" "$LICENSE_PATH"

# 1. Portable tar.gz with user-space install.sh
TAR_STAGE="$WORK_ROOT/tar-stage/ultron-$VERSION"
rm -rf "$WORK_ROOT/tar-stage"
mkdir -p "$TAR_STAGE"
cp -a "$APP_DIST" "$TAR_STAGE/ULTRON"

cat > "$TAR_STAGE/install.sh" << 'EOF'
#!/usr/bin/env bash
set -euo pipefail
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="${HOME}/.local/opt/ultron"
BIN_DIR="${HOME}/.local/bin"
APP_DIR="${HOME}/.local/share/applications"

mkdir -p "$INSTALL_DIR" "$BIN_DIR" "$APP_DIR"
rm -rf "$INSTALL_DIR/ULTRON"
cp -a "$SRC_DIR/ULTRON" "$INSTALL_DIR/ULTRON"
ln -sf "$INSTALL_DIR/ULTRON/ULTRON" "$BIN_DIR/ultron"

cat > "$APP_DIR/ultron.desktop" << DESKTOP
[Desktop Entry]
Name=ULTRON
Comment=Local AI voice assistant with 3D HUD and BYO API key
Exec=${BIN_DIR}/ultron
Terminal=false
Type=Application
Categories=Utility;AudioVideo;
DESKTOP

echo "Installed ULTRON to $INSTALL_DIR/ULTRON"
echo "Run 'ultron' (ensure ~/.local/bin is in PATH) or launch ULTRON from your app menu."
EOF
chmod +x "$TAR_STAGE/install.sh"

TAR_FILE="$OUTPUT_DIR/ULTRON-linux-x86_64-$VERSION.tar.gz"
tar -C "$WORK_ROOT/tar-stage" -czf "$TAR_FILE" "ultron-$VERSION"
echo "Created $TAR_FILE"

# 2. Debian / Ubuntu .deb package (when dpkg-deb is available)
if command -v dpkg-deb >/dev/null 2>&1; then
  DEB_VER="${VERSION//-/\~}"
  DEB_ROOT="$WORK_ROOT/deb-stage/ultron_${DEB_VER}_amd64"
  rm -rf "$WORK_ROOT/deb-stage"
  mkdir -p "$DEB_ROOT/DEBIAN" "$DEB_ROOT/opt/ultron" "$DEB_ROOT/usr/bin" "$DEB_ROOT/usr/share/applications"

  cp -a "$APP_DIST/"* "$DEB_ROOT/opt/ultron/"
  cat > "$DEB_ROOT/usr/bin/ultron" << 'EOF'
#!/usr/bin/env bash
exec /opt/ultron/ULTRON "$@"
EOF
  chmod +x "$DEB_ROOT/usr/bin/ultron"

  cat > "$DEB_ROOT/usr/share/applications/ultron.desktop" << 'EOF'
[Desktop Entry]
Name=ULTRON
Comment=Local AI voice assistant with 3D HUD and BYO API key
Exec=/usr/bin/ultron
Terminal=false
Type=Application
Categories=Utility;AudioVideo;
EOF

  cat > "$DEB_ROOT/DEBIAN/control" << EOF
Package: ultron
Version: $DEB_VER
Section: utils
Priority: optional
Architecture: amd64
Depends: python3-gi, gir1.2-webkit2-4.1 | gir1.2-webkit2-4.0, libportaudio2
Maintainer: ULTRON contributors
Description: Local AI voice assistant with 3D HUD, Kokoro TTS, Whisper STT, and BYO API key
EOF

  DEB_FILE="$OUTPUT_DIR/ultron_${VERSION}_amd64.deb"
  dpkg-deb --build "$DEB_ROOT" "$DEB_FILE"
  echo "Created $DEB_FILE"
fi
