#!/usr/bin/env bash
set -euo pipefail

REPO="${ULTRON_REPO:-ritesh-soni-logpile/Ultron}"
VERSION="${1:-1.0.2}"
ARCHIVE="ULTRON-linux-x86_64-${VERSION}.tar.gz"
URL="https://github.com/${REPO}/releases/download/v${VERSION}/${ARCHIVE}"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "Downloading ULTRON ${VERSION}..."
curl -fsSL "$URL" -o "$TMP_DIR/$ARCHIVE"
tar -xzf "$TMP_DIR/$ARCHIVE" -C "$TMP_DIR"
bash "$TMP_DIR/ultron-${VERSION}/install.sh"
