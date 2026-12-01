"""Load, match, and save modular Markdown skills for ULTRON."""

import re
from pathlib import Path
from typing import Any
from backend import config


def _parse_skill(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    meta = {"name": path.stem, "triggers": [], "description": ""}
    body = text

    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            header, body = parts[1], parts[2].strip()
            for line in header.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    k, v = k.strip().lower(), v.strip()
                    if k == "triggers":
                        meta["triggers"] = [t.strip().lower() for t in v.split(",") if t.strip()]
                    elif k in ("name", "description"):
                        meta[k] = v

    return {
        "id": path.stem,
        "name": meta["name"],
        "triggers": meta["triggers"],
        "description": meta["description"],
        "body": body,
    }


def _safe_skill_id(skill_id: str) -> str:
    return re.sub(r"[^a-z0-9_-]", "_", skill_id.strip().lower())


def list_skills() -> list[dict[str, Any]]:
    """Return metadata for all installed .md skills."""
    skills = []
    for path in sorted(config.SKILLS_DIR.glob("*.md")):
        parsed = _parse_skill(path)
        skills.append({
            "id": parsed["id"],
            "name": parsed["name"],
            "triggers": parsed["triggers"],
            "description": parsed["description"],
        })
    return skills


def get_skill(skill_id: str) -> dict[str, Any] | None:
    safe_id = _safe_skill_id(skill_id)
    if not safe_id:
        return None
    path = config.SKILLS_DIR / f"{safe_id}.md"
    if not path.is_file():
        return None
    return _parse_skill(path)


def match_skills(user_text: str, explicit_id: str | None = None) -> list[dict[str, Any]]:
    """Find skills matching explicit_id or trigger keywords in user_text."""
    low = user_text.lower()
    matched = []
    for path in sorted(config.SKILLS_DIR.glob("*.md")):
        parsed = _parse_skill(path)
        if explicit_id and parsed["id"] == explicit_id:
            matched.append(parsed)
            continue
        if any(re.search(rf"\b{re.escape(t)}\b", low) for t in parsed["triggers"]):
            matched.append(parsed)
    return matched[:2]


def save_skill(skill_id: str, name: str, triggers: str, description: str, body: str) -> dict[str, Any]:
    """Create or update a Markdown skill in the active user skill folder."""
    safe_id = _safe_skill_id(skill_id) or "custom_skill"
    content = (
        f"---\n"
        f"name: {name.strip() or safe_id}\n"
        f"triggers: {triggers.strip()}\n"
        f"description: {description.strip()}\n"
        f"---\n\n"
        f"{body.strip()}\n"
    )
    config.SKILLS_DIR.mkdir(parents=True, exist_ok=True)
    (config.SKILLS_DIR / f"{safe_id}.md").write_text(content, encoding="utf-8")
    return {"id": safe_id, "name": name.strip() or safe_id}


def delete_skill(skill_id: str) -> bool:
    safe_id = _safe_skill_id(skill_id)
    if not safe_id:
        return False
    path = config.SKILLS_DIR / f"{safe_id}.md"
    if not path.is_file():
        return False
    path.unlink()
    return True
