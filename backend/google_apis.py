"""
google_apis.py - Optional YouTube Data API & Google Calendar API helpers.
"""

from datetime import datetime, timedelta, timezone
import os
from typing import Any
from pathlib import Path
from backend import config

CALENDAR_SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]
YOUTUBE_OAUTH_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


def youtube_oauth_token_path() -> Path:
    unified = config.DATA_DIR / "youtube_oauth_token.json"
    legacy = config.DATA_DIR / "youtube_upload_token.json"
    return unified if unified.is_file() or not legacy.is_file() else legacy


def get_youtube_watch_hours() -> dict[str, Any]:
    """Fetch last-365-day YouTube watch hours using YouTube Analytics API OAuth."""
    tok = youtube_oauth_token_path()
    if not tok.is_file():
        return {"watch_hours_authorized": False, "watch_hours": 0.0, "watch_goal": 4000, "watch_pct": 0.0}
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds = Credentials.from_authorized_user_file(str(tok), YOUTUBE_OAUTH_SCOPES)
        if not creds.has_scopes(["https://www.googleapis.com/auth/yt-analytics.readonly"]):
            return {"watch_hours_authorized": False, "watch_hours": 0.0, "watch_goal": 4000, "watch_pct": 0.0}

        yta = build("youtubeAnalytics", "v2", credentials=creds)
        end_d = datetime.now(timezone.utc).date()
        start_d = end_d - timedelta(days=365)
        rep = (
            yta.reports()
            .query(
                ids="channel==MINE",
                startDate=start_d.isoformat(),
                endDate=end_d.isoformat(),
                metrics="estimatedMinutesWatched",
            )
            .execute()
        )
        rows = rep.get("rows") or []
        minutes = float(rows[0][0]) if rows and rows[0] else 0.0
        hours = round(minutes / 60.0, 1)
        return {
            "watch_hours_authorized": True,
            "watch_hours": hours,
            "watch_goal": 4000,
            "watch_pct": round(min(100.0, (hours / 4000.0) * 100.0), 1),
        }
    except Exception as exc:
        return {"watch_hours_authorized": False, "watch_hours": 0.0, "watch_goal": 4000, "watch_pct": 0.0, "watch_error": str(exc)}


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
            .list(part="snippet,statistics,contentDetails", id=config.YOUTUBE_CHANNEL_ID)
            .execute()
        )
        items = resp.get("items", [])
        if not items:
            return {"configured": True, "error": "Channel not found"}

        ch = items[0]
        stats = ch.get("statistics", {})
        subs = int(stats.get("subscriberCount", 0) or 0)
        views = int(stats.get("viewCount", 0) or 0)
        videos_count = int(stats.get("videoCount", 0) or 0)

        recent_videos: list[dict[str, Any]] = []
        uploads_id = (
            ch.get("contentDetails", {})
            .get("relatedPlaylists", {})
            .get("uploads", "")
        )
        if uploads_id:
            pl_resp = (
                youtube.playlistItems()
                .list(part="contentDetails", playlistId=uploads_id, maxResults=12)
                .execute()
            )
            video_ids = [
                it.get("contentDetails", {}).get("videoId")
                for it in pl_resp.get("items", [])
                if it.get("contentDetails", {}).get("videoId")
            ]
            if video_ids:
                v_resp = (
                    youtube.videos()
                    .list(part="snippet,statistics,contentDetails", id=",".join(video_ids))
                    .execute()
                )
                for v in v_resp.get("items", []):
                    vs = v.get("statistics", {})
                    sn = v.get("snippet", {})
                    recent_videos.append({
                        "id": v.get("id", ""),
                        "title": sn.get("title", "(Untitled)"),
                        "published_at": (sn.get("publishedAt") or "")[:10],
                        "views": int(vs.get("viewCount", 0) or 0),
                        "likes": int(vs.get("likeCount", 0) or 0),
                        "comments": int(vs.get("commentCount", 0) or 0),
                        "duration": v.get("contentDetails", {}).get("duration", ""),
                    })

        wh = get_youtube_watch_hours()
        return {
            "configured": True,
            "title": ch["snippet"]["title"],
            "subscribers": str(subs),
            "views": str(views),
            "videos": str(videos_count),
            "sub_goal": 1000,
            "sub_pct": round(min(100.0, (subs / 1000.0) * 100), 1),
            "recent_videos": recent_videos,
            **wh,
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
