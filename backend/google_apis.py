"""
google_apis.py - Optional YouTube Data API & Google Calendar API helpers.
"""

from datetime import datetime, timezone
import os
from typing import Any
from pathlib import Path
from backend import config

CALENDAR_SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]


def get_youtube_stats() -> dict[str, Any]:
    """Fetch basic YouTube channel stats using YouTube Data API v3."""
    if not config.YOUTUBE_API_KEY or not config.YOUTUBE_CHANNEL_ID:
        return {
            "configured": False,
            "message": "Set YouTube API Key and Channel ID in Settings.",
        }

    try:
        from googleapiclient.discovery import build

        youtube = build("youtube", "v3", developerKey=config.YOUTUBE_API_KEY)
        resp = (
            youtube.channels()
            .list(part="snippet,statistics", id=config.YOUTUBE_CHANNEL_ID)
            .execute()
        )
        items = resp.get("items", [])
        if not items:
            return {"configured": True, "error": "Channel not found"}

        ch = items[0]
        stats = ch.get("statistics", {})
        return {
            "configured": True,
            "title": ch["snippet"]["title"],
            "subscribers": stats.get("subscriberCount", "0"),
            "views": stats.get("viewCount", "0"),
            "videos": stats.get("videoCount", "0"),
        }
    except Exception as exc:
        return {"configured": True, "error": str(exc)}


def authorize_calendar() -> dict[str, Any]:
    """Run local OAuth flow using the configured client secret JSON."""
    secret_path = config.GOOGLE_CLIENT_SECRET_PATH
    if not secret_path or not Path(secret_path).is_file():
        return {
            "ok": False,
            "error": "Set a valid Google Calendar OAuth JSON file path in Settings first.",
        }

    try:
        from google_auth_oauthlib.flow import InstalledAppFlow

        flow = InstalledAppFlow.from_client_secrets_file(secret_path, CALENDAR_SCOPES)
        creds = flow.run_local_server(port=0)
        config.GOOGLE_TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
        config.GOOGLE_TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
        if os.name != "nt":
            try:
                os.chmod(config.GOOGLE_TOKEN_PATH, 0o600)
            except OSError:
                pass
        return {"ok": True, "message": "Google Calendar authorized."}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def get_upcoming_events(max_results: int = 5) -> dict[str, Any]:
    """Fetch upcoming Google Calendar events if OAuth token exists."""
    if not config.GOOGLE_CLIENT_SECRET_PATH or not Path(config.GOOGLE_CLIENT_SECRET_PATH).is_file():
        return {
            "configured": False,
            "message": "Set Google Calendar OAuth JSON path in Settings for Calendar sync.",
        }

    if not config.GOOGLE_TOKEN_PATH.is_file():
        return {
            "configured": False,
            "needs_auth": True,
            "message": "Calendar OAuth not authorized yet. Click Authorize Calendar in Settings.",
        }

    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds = Credentials.from_authorized_user_file(
            str(config.GOOGLE_TOKEN_PATH),
            CALENDAR_SCOPES,
        )
        service = build("calendar", "v3", credentials=creds)
        now = datetime.now(timezone.utc).isoformat()
        events_result = (
            service.events()
            .list(
                calendarId="primary",
                timeMin=now,
                maxResults=max_results,
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )
        events = [
            {
                "summary": e.get("summary", "(No title)"),
                "start": e.get("start", {}).get("dateTime")
                or e.get("start", {}).get("date"),
            }
            for e in events_result.get("items", [])
        ]
        return {"configured": True, "events": events}
    except Exception as exc:
        return {"configured": True, "error": str(exc)}
