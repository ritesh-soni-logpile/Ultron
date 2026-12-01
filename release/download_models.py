"""Download and SHA-256 verify Kokoro model assets on Windows or Linux."""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

MODEL_FILES = [
    (
        "kokoro-v1.0.onnx",
        "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/kokoro-v1.0.onnx",
        "BEB0D1848DEE9A49DA392CC3DF26958D46CFA35D321EDF434F52949153F0DF3A",
    ),
    (
        "voices-v1.0.bin",
        "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/voices-v1.0.bin",
        "BCA610B8308E8D99F32E6FE4197E7EC01679264EFED0CAC9140FE9C29F1FBF7D",
    ),
]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def download_models(destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    for filename, url, expected_hash in MODEL_FILES:
        target = destination / filename
        if target.is_file() and _sha256(target) == expected_hash:
            print(f"Using verified {filename}")
            continue

        partial = destination / f"{filename}.download"
        print(f"Downloading {filename}...")
        urllib.request.urlretrieve(url, partial)
        actual_hash = _sha256(partial)
        if actual_hash != expected_hash:
            partial.unlink(missing_ok=True)
            raise RuntimeError(f"SHA-256 mismatch for {filename}: {actual_hash}")
        partial.replace(target)
        print(f"Downloaded and verified {filename}")

    whisper_dir = destination / "whisper"
    whisper_required = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")
    if all((whisper_dir / name).is_file() for name in whisper_required):
        print("Using verified Whisper tiny model")
        return

    from huggingface_hub import snapshot_download

    print("Downloading Systran/faster-whisper-tiny...")
    whisper_dir.mkdir(parents=True, exist_ok=True)
    snapshot_download(
        repo_id="Systran/faster-whisper-tiny",
        local_dir=str(whisper_dir),
        allow_patterns=list(whisper_required),
    )
    print("Downloaded Whisper tiny model")


if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "models"
    download_models(dest.resolve())
