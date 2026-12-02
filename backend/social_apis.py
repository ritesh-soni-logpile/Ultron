"""
social_apis.py - Optional Meta Graph API helper for Instagram Creator/Business insights.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from backend import config


def get_instagram_stats() -> dict[str, Any]:
    """Fetch basic Instagram profile & recent media stats when a Meta Graph token is configured."""
    token = config.META_ACCESS_TOKEN
    ig_id = config.IG_USER_ID
    if not token or not ig_id:
        return {
            "configured": False,
            "message": "Optional: add Meta Access Token & IG User ID in Settings for live IG stats.",
        }

    try:
        profile_qs = urllib.parse.urlencode({
            "fields": "username,followers_count,media_count",
            "access_token": token,
        })
        profile_url = f"https://graph.facebook.com/v21.0/{urllib.parse.quote(ig_id)}?{profile_qs}"
        with urllib.request.urlopen(profile_url, timeout=15) as resp:
            profile = json.loads(resp.read().decode("utf-8"))

        media_qs = urllib.parse.urlencode({
            "fields": "caption,like_count,comments_count,media_type,timestamp",
            "limit": "10",
            "access_token": token,
        })
        media_url = f"https://graph.facebook.com/v21.0/{urllib.parse.quote(ig_id)}/media?{media_qs}"
        with urllib.request.urlopen(media_url, timeout=15) as resp:
            media_resp = json.loads(resp.read().decode("utf-8"))

        posts = [
            {
                "caption": (m.get("caption") or "(No caption)")[:80],
                "likes": int(m.get("like_count", 0) or 0),
                "comments": int(m.get("comments_count", 0) or 0),
                "type": m.get("media_type", ""),
                "timestamp": (m.get("timestamp") or "")[:10],
            }
            for m in media_resp.get("data", [])
        ]

        return {
            "configured": True,
            "username": profile.get("username", ""),
            "followers": int(profile.get("followers_count", 0) or 0),
            "media_count": int(profile.get("media_count", 0) or 0),
            "recent_posts": posts,
        }
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return {"configured": True, "error": f"Meta API HTTP {exc.code}: {body[:200]}"}
    except Exception as exc:
        return {"configured": True, "error": str(exc)}
