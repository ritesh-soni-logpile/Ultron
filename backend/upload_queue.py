"""Approval queue, ADHD reminders, YouTube OAuth upload, Meta 1-click assist, and stats feedback."""

from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from backend import brain, config, google_apis, social_apis

YOUTUBE_UPLOAD_SCOPES = list(google_apis.YOUTUBE_OAUTH_SCOPES)


def queue_dir() -> Path:
    d = config.DATA_DIR / "clippulse_uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def queue_file() -> Path:
    return queue_dir() / "approval_queue.json"


def youtube_token_path() -> Path:
    return google_apis.youtube_oauth_token_path()


def _load_queue() -> list[dict[str, Any]]:
    qf = queue_file()
    if not qf.exists():
        return []
    try:
        data = json.loads(qf.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_queue(items: list[dict[str, Any]]) -> None:
    queue_file().write_text(json.dumps(items, indent=2), encoding="utf-8")


def list_queue() -> dict[str, Any]:
    items = _load_queue()
    now_iso = datetime.datetime.now().isoformat(timespec="minutes")
    due: list[dict[str, Any]] = []
    for it in items:
        if it.get("status") == "pending_approval":
            sched = (it.get("scheduled_for") or "").strip()
            if not sched or sched <= now_iso:
                due.append(it)
    return {
        "items": items,
        "pending_count": sum(1 for x in items if x.get("status") == "pending_approval"),
        "due_items": due,
        "due_count": len(due),
        "youtube_authorized": youtube_token_path().is_file(),
    }


def update_schedule(item_id: str, scheduled_for: str = "", status: str | None = None) -> dict[str, Any]:
    items = _load_queue()
    for it in items:
        if it.get("id") == item_id:
            if scheduled_for is not None:
                it["scheduled_for"] = scheduled_for.strip()
            if status:
                it["status"] = status
            _save_queue(items)
            return {"ok": True, "item": it}
    return {"ok": False, "error": "Queue item not found."}


def delete_item(item_id: str) -> dict[str, Any]:
    items = _load_queue()
    kept = [x for x in items if x.get("id") != item_id]
    _save_queue(kept)
    return {"ok": True, "removed": len(items) - len(kept)}


def authorize_youtube_upload() -> dict[str, Any]:
    """Run local Google OAuth flow for youtube.upload scope using user's OAuth client JSON."""
    secret_path = config.GOOGLE_CLIENT_SECRET_PATH
    if not secret_path or not Path(secret_path).is_file():
        return {
            "ok": False,
            "error": "Set a valid Google OAuth client JSON file path in Settings first.",
        }
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow

        flow = InstalledAppFlow.from_client_secrets_file(secret_path, YOUTUBE_UPLOAD_SCOPES)
        creds = flow.run_local_server(port=0)
        tok = config.DATA_DIR / "youtube_oauth_token.json"
        tok.parent.mkdir(parents=True, exist_ok=True)
        tok.write_text(creds.to_json(), encoding="utf-8")
        if os.name != "nt":
            os.chmod(tok, 0o600)
        return {"ok": True, "message": "YouTube Upload & Watch-Hours Analytics authorized."}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def upload_to_youtube(item_id: str, privacy: str = "private") -> dict[str, Any]:
    """Upload a queued MP4 to YouTube ONLY after explicit user approval."""
    items = _load_queue()
    target = next((x for x in items if x.get("id") == item_id), None)
    if not target:
        return {"ok": False, "error": "Queue item not found."}

    video_path = next((Path(p) for p in (target.get("media_paths") or []) if str(p).lower().endswith(".mp4") and Path(p).is_file()), None)
    if not video_path:
        return {"ok": False, "error": "No MP4 file attached to this queue item."}

    tok = youtube_token_path()
    if not tok.is_file():
        return {"ok": False, "needs_auth": True, "error": "YouTube Upload OAuth not authorized yet. Click Authorize YouTube Upload first."}

    priv = privacy if privacy in ("private", "unlisted", "public") else "private"
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload

        creds = Credentials.from_authorized_user_file(str(tok), YOUTUBE_UPLOAD_SCOPES)
        youtube = build("youtube", "v3", credentials=creds)

        body: dict[str, Any] = {
            "snippet": {
                "title": (target.get("title") or "Untitled Upload")[:95],
                "description": target.get("yt_description") or target.get("ig_caption") or "",
                "tags": [str(t) for t in (target.get("tags") or [])][:15],
                "categoryId": "20",  # Gaming / Tech creators
            },
            "status": {
                "privacyStatus": priv,
                "selfDeclaredMadeForKids": False,
            },
        }
        sched = (target.get("scheduled_for") or "").strip()
        if sched and priv == "private":
            try:
                dt = datetime.datetime.fromisoformat(sched)
                if dt > datetime.datetime.now():
                    body["status"]["publishAt"] = dt.astimezone().isoformat()
            except Exception:
                pass

        media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
        req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
        resp = req.execute()
        vid = resp.get("id", "")
        studio_url = f"https://studio.youtube.com/video/{vid}/edit" if vid else "https://studio.youtube.com"
        target["status"] = "uploaded_youtube"
        target["upload_result"] = {"youtube_id": vid, "studio_url": studio_url, "privacy": priv}
        _save_queue(items)
        return {"ok": True, "video_id": vid, "studio_url": studio_url, "item": target}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def open_media_folder(path_str: str | None = None) -> dict[str, Any]:
    target = Path(path_str) if path_str else queue_dir()
    folder = target.parent if target.is_file() else target
    folder.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        if target.is_file():
            subprocess.Popen(["explorer", "/select,", str(target)])
        else:
            os.startfile(str(folder))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(folder)])
    else:
        subprocess.Popen(["xdg-open", str(folder)])
    return {"ok": True, "folder": str(folder)}


def prepare_meta_assist(item_id: str, platform: str = "instagram") -> dict[str, Any]:
    """Open media folder and return ready-to-paste copy + portal URL for IG/Threads/FB."""
    items = _load_queue()
    target = next((x for x in items if x.get("id") == item_id), None)
    if not target:
        return {"ok": False, "error": "Queue item not found."}

    first_file = next((p for p in (target.get("media_paths") or []) if Path(p).exists()), "")
    open_media_folder(first_file or None)

    plat = platform.lower()
    if plat == "threads":
        url = "https://www.threads.net"
        text = target.get("ig_caption") or target.get("title") or ""
    elif plat == "facebook":
        url = "https://business.facebook.com/latest/composer"
        text = target.get("ig_caption") or target.get("yt_description") or ""
    else:
        url = "https://business.facebook.com/latest/composer"
        text = target.get("ig_caption") or target.get("yt_description") or ""

    target["status"] = "approved_ready"
    _save_queue(items)
    return {
        "ok": True,
        "platform": plat,
        "portal_url": url,
        "copy_text": text,
        "media_paths": target.get("media_paths") or [],
        "item": target,
    }


def generate_combined_stats_coach() -> dict[str, Any]:
    """Combine YT stats + IG stats + queue history to suggest what to make next to improve stats."""
    if not config.is_llm_ready():
        return {"ok": False, "error": "Configure an AI provider in Settings first."}

    yt = google_apis.get_youtube_stats()
    ig = social_apis.get_instagram_stats()
    q = _load_queue()

    yt_lines = []
    for v in (yt.get("recent_videos") or [])[:8]:
        yt_lines.append(f"- {v.get('title')} | {v.get('views')} views | {v.get('likes')} likes")

    ig_lines = []
    for m in (ig.get("recent_media") or [])[:8]:
        ig_lines.append(f"- {m.get('caption', '')[:60]} | likes={m.get('like_count', 0)} comments={m.get('comments_count', 0)}")

    q_lines = [f"- [{x.get('format_type')}] {x.get('title')} ({x.get('status')})" for x in q[:8]]

    wh_text = f"{yt.get('watch_hours', '?')}/4000 hrs" if yt.get("watch_hours_authorized") else "Watch hours not OAuth-linked"
    prompt = (
        "Analyze these real channel stats and queue items to improve views, retention, and subscriber/follower growth.\n"
        f"YouTube ({yt.get('subscribers', '?')}/1000 subs | {wh_text}):\n" + ("\n".join(yt_lines) or "(not connected or no videos)") + "\n\n"
        f"Instagram ({ig.get('followers', '?')} followers):\n" + ("\n".join(ig_lines) or "(not connected or no posts)") + "\n\n"
        "Recent ClipPulse Queue:\n" + ("\n".join(q_lines) or "(empty)") + "\n\n"
        "Give a crisp 4-part action plan (no em-dashes, no buzzwords, never invent numbers):\n"
        "1. What format/topic is beating baseline\n"
        "2. What to stop or fix in hooks\n"
        "3. Exact 3 next videos/carousels to create in ClipPulse\n"
        "4. Suggested weekly schedule slots."
    )
    try:
        res = brain.generate_with_fallback(prompt)
        return {"ok": True, "result": res}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
