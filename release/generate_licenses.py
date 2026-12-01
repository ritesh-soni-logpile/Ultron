"""Collect license metadata and license files from the release Python environment."""

from __future__ import annotations

import re
import shutil
import sys
from importlib.metadata import distributions
from pathlib import Path


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._") or "package"


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: generate_licenses.py <output-directory>")

    output = Path(sys.argv[1]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    records: list[str] = []

    for dist in sorted(distributions(), key=lambda item: (item.metadata.get("Name") or "").lower()):
        name = dist.metadata.get("Name") or "unknown"
        version = dist.version
        expression = dist.metadata.get("License-Expression")
        raw_license = dist.metadata.get("License") or ""
        first_line = next((line.strip() for line in raw_license.splitlines() if line.strip()), "")
        classifiers = dist.metadata.get_all("Classifier") or []
        classifier = next((item.rsplit("::", 1)[-1].strip() for item in classifiers if item.startswith("License ::")), "")
        license_name = expression or first_line or classifier or "See included license file"
        records.append(f"{name}=={version} | {license_name}")

        prefix = f"{safe_name(name)}-{safe_name(version)}"
        for item in dist.files or []:
            basename = Path(str(item)).name.lower()
            if not basename.startswith(("license", "licence", "copying", "notice")):
                continue
            source = Path(dist.locate_file(item))
            if not source.is_file():
                continue
            target = output / f"{prefix}-{safe_name(source.name)}"
            try:
                shutil.copy2(source, target)
            except OSError:
                continue

    (output / "PYTHON-PACKAGES.txt").write_text(
        "Python package license metadata for this build\n\n"
        + "\n".join(records)
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
