"""FastAPI entry point for ULTRON's local desktop service."""

from contextlib import asynccontextmanager
import json
import threading
import time
from urllib.parse import urlparse
from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.config import FRONTEND_DIR, HOST, PORT
from backend import config, memory, brain, stocks, tts, stt, google_apis, social_apis, meetings, skills_loader, upload_queue
from pathlib import Path

MAX_STT_UPLOAD_BYTES = 25 * 1024 * 1024
_ALLOWED_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "testserver"}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    memory.init_db()
    yield


app = FastAPI(title="ULTRON Local Assistant", lifespan=lifespan)


def _extract_hostname(value: str) -> str:
    raw = value.strip()
    if not raw or raw.lower() == "null":
        return ""
    if "://" in raw:
        return (urlparse(raw).hostname or "").lower()
    return (urlparse(f"http://{raw}").hostname or "").lower()


@app.middleware("http")
async def local_origin_guard(request: Request, call_next):
    host = _extract_hostname(request.headers.get("host", ""))
    if host and host not in _ALLOWED_LOCAL_HOSTS:
        return JSONResponse({"detail": "Forbidden host"}, status_code=403)

    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("origin", "")
        referer = request.headers.get("referer", "")
        for hdr in (origin, referer):
            if hdr and hdr.lower() != "null":
                hdr_host = _extract_hostname(hdr)
                if hdr_host not in _ALLOWED_LOCAL_HOSTS:
                    return JSONResponse({"detail": "Cross-origin request blocked"}, status_code=403)

    return await call_next(request)

_desktop_heartbeat_lock = threading.Lock()
_desktop_heartbeat_at = 0.0


def get_desktop_heartbeat() -> float:
    with _desktop_heartbeat_lock:
        return _desktop_heartbeat_at


@app.post("/api/desktop/heartbeat")
def api_desktop_heartbeat():
    global _desktop_heartbeat_at
    with _desktop_heartbeat_lock:
        _desktop_heartbeat_at = time.monotonic()
    return {"ok": True}


class ChatRequest(BaseModel):
    message: str
    skill_id: str | None = None


class SkillRequest(BaseModel):
    id: str
    name: str
    triggers: str = ""
    description: str = ""
    body: str


class SettingsRequest(BaseModel):
    LLM_PROVIDER: str | None = None
    LLM_API_KEY: str | None = None
    LLM_BASE_URL: str | None = None
    LLM_MODEL: str | None = None
    GEMINI_API_KEY: str | None = None
    GEMINI_MODEL: str | None = None
    YOUTUBE_API_KEY: str | None = None
    YOUTUBE_CHANNEL_ID: str | None = None
    META_ACCESS_TOKEN: str | None = None
    IG_USER_ID: str | None = None
    GOOGLE_CLIENT_SECRET_PATH: str | None = None
    KOKORO_VOICE: str | None = None
    KOKORO_SPEED: str | None = None
    MIC_MODE: str | None = None
    STOCK_SYMBOLS: str | None = None
    clear_llm_key: bool = False
    clear_gemini_key: bool = False
    clear_youtube_key: bool = False
    clear_meta_token: bool = False


class LLMTestRequest(BaseModel):
    provider: str
    base_url: str = ""
    api_key: str = ""
    model: str = ""


class STTStartRequest(BaseModel):
    mode: str = "auto"


class YouTubeCoachRequest(BaseModel):
    action: str = "audit"  # "audit" | "ideas" | "package"
    topic: str = ""


class SocialCoachRequest(BaseModel):
    platform: str = "instagram"  # "instagram" | "threads" | "facebook"
    action: str = "pack"  # "audit" | "ideas" | "pack"
    topic: str = ""
    notes: str = ""


class TaskRequest(BaseModel):
    title: str


class FactRequest(BaseModel):
    key: str
    value: str


class MeetingRequest(BaseModel):
    title: str = "Meeting Note"
    transcript: str


class TTSRequest(BaseModel):
    text: str


class QueueScheduleRequest(BaseModel):
    scheduled_for: str = ""
    status: str | None = None


class YouTubeUploadApproveRequest(BaseModel):
    privacy: str = "private"


class MetaAssistRequest(BaseModel):
    platform: str = "instagram"


@app.get("/api/status")
def api_status():
    return {
        "gemini_ready": brain.is_gemini_ready(),
        "llm_ready": config.is_llm_ready(),
        "llm_provider": config.LLM_PROVIDER,
        "llm_model": config.LLM_MODEL,
        "piper_tts_ready": tts.is_piper_ready(),
        "stt_ready": stt.is_stt_ready(),
        "mic_mode": config.MIC_MODE,
        "youtube": google_apis.get_youtube_stats(),
        "social": social_apis.get_instagram_stats(),
        "calendar": google_apis.get_upcoming_events(),
        "queue": upload_queue.list_queue(),
    }


@app.post("/api/chat")
def api_chat(req: ChatRequest):
    return brain.ask_gemini(req.message, skill_id=req.skill_id)


@app.post("/api/chat/stream")
def api_chat_stream(req: ChatRequest):
    skills_used, actions_taken, chunks = brain.stream_gemini(req.message, skill_id=req.skill_id)
    return StreamingResponse(
        chunks,
        media_type="text/plain",
        headers={
            "X-Ultron-Skills": json.dumps(skills_used, separators=(",", ":")),
            "X-Ultron-Actions": json.dumps(actions_taken, separators=(",", ":")),
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/skills")
def api_list_skills():
    return {"skills": skills_loader.list_skills()}


@app.get("/api/skills/{skill_id}")
def api_get_skill(skill_id: str):
    skill = skills_loader.get_skill(skill_id)
    if not skill:
        return Response(status_code=404)
    return skill


@app.post("/api/skills")
def api_save_skill(req: SkillRequest):
    return skills_loader.save_skill(req.id, req.name, req.triggers, req.description, req.body)


@app.delete("/api/skills/{skill_id}")
def api_delete_skill(skill_id: str):
    return {"ok": skills_loader.delete_skill(skill_id)}


@app.get("/api/settings")
def api_get_settings():
    return {
        "LLM_PROVIDER": config.LLM_PROVIDER,
        "LLM_BASE_URL": config.LLM_BASE_URL,
        "LLM_MODEL": config.LLM_MODEL,
        "has_llm_key": bool(config.get_active_api_key()),
        "providers": config.PROVIDER_PRESETS,
        "has_gemini_key": bool(config.GEMINI_API_KEY),
        "GEMINI_MODEL": config.GEMINI_MODEL,
        "has_youtube_key": bool(config.YOUTUBE_API_KEY),
        "YOUTUBE_CHANNEL_ID": config.YOUTUBE_CHANNEL_ID,
        "has_meta_token": bool(config.META_ACCESS_TOKEN),
        "IG_USER_ID": config.IG_USER_ID,
        "GOOGLE_CLIENT_SECRET_PATH": config.GOOGLE_CLIENT_SECRET_PATH,
        "KOKORO_VOICE": config.KOKORO_VOICE,
        "KOKORO_SPEED": str(config.KOKORO_SPEED),
        "MIC_MODE": config.MIC_MODE,
        "STOCK_SYMBOLS": ",".join(config.STOCK_SYMBOLS),
    }


@app.post("/api/settings")
def api_save_settings(req: SettingsRequest):
    data = req.model_dump()
    clear_keys = []
    if data.pop("clear_llm_key", False):
        clear_keys.append("LLM_API_KEY")
        if (data.get("LLM_PROVIDER") or config.LLM_PROVIDER) == "gemini":
            clear_keys.append("GEMINI_API_KEY")
    if data.pop("clear_gemini_key", False):
        clear_keys.append("GEMINI_API_KEY")
    if data.pop("clear_youtube_key", False):
        clear_keys.append("YOUTUBE_API_KEY")
    if data.pop("clear_meta_token", False):
        clear_keys.append("META_ACCESS_TOKEN")
    updates = {k: v for k, v in data.items() if v is not None}
    try:
        config.save_settings(updates, clear_keys=clear_keys)
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
    return {"ok": True}


@app.post("/api/calendar/auth")
def api_calendar_auth():
    return google_apis.authorize_calendar()


@app.get("/api/llm/models")
def api_llm_models(provider: str | None = None, base_url: str | None = None):
    """List text-generation models available for the selected BYO provider."""
    return brain.list_provider_models(provider=provider, base_url=base_url)


@app.post("/api/llm/test")
def api_llm_test(req: LLMTestRequest):
    return brain.test_provider_connection(
        provider=req.provider,
        base_url=req.base_url,
        api_key=req.api_key,
        model=req.model,
    )


@app.get("/api/ollama/detect")
def api_ollama_detect():
    return brain.detect_ollama()


@app.post("/api/stt")
async def api_stt(audio: UploadFile = File(...)):
    data = await audio.read(MAX_STT_UPLOAD_BYTES + 1)
    if len(data) > MAX_STT_UPLOAD_BYTES:
        return JSONResponse({"error": "Audio file exceeds 25 MB limit."}, status_code=413)
    return {"text": stt.transcribe_audio(data)}


@app.post("/api/stt/start")
def api_stt_start(req: STTStartRequest):
    return stt.start_recording(mode=req.mode)


@app.post("/api/stt/stop")
def api_stt_stop():
    return stt.stop_recording()


@app.get("/api/stt/status")
def api_stt_status():
    return stt.get_recording_status()


@app.post("/api/stt/test")
def api_stt_test():
    return stt.test_mic()


@app.post("/api/youtube/coach")
def api_youtube_coach(req: YouTubeCoachRequest):
    if not config.is_llm_ready():
        return {"ok": False, "error": "Configure an AI provider in Settings first."}

    yt = google_apis.get_youtube_stats()
    if not yt.get("configured") or yt.get("error"):
        return {"ok": False, "error": yt.get("error") or yt.get("message") or "YouTube is not configured."}

    videos = yt.get("recent_videos") or []
    top_sorted = sorted(videos, key=lambda v: v.get("views", 0), reverse=True)
    video_lines = "\n".join(
        f"- {v['title']} | {v['views']} views | {v['likes']} likes | {v['comments']} comments | {v['published_at']}"
        for v in top_sorted[:12]
    ) or "(No recent videos returned)"

    action = (req.action or "audit").strip().lower()
    topic = (req.topic or "").strip()
    yt_skill = skills_loader.get_skill("yt_creator")
    skill_rules = yt_skill["body"] if yt_skill else ""

    if action == "ideas":
        task = (
            "Based on the top-performing and weakest videos above, propose 5 specific high-CTR video/Short ideas "
            "to grow subscribers toward the 1,000-subscriber monetization threshold. "
            "For each idea give: Title (under 60 chars), Thumbnail Text (3-5 words, different from title), and 1-sentence Hook. "
            "All videos must be faceless and silent (screen recording + on-screen text/captions + music)."
        )
    elif action == "package":
        if not topic:
            return {"ok": False, "error": "Enter a video topic first."}
        task = (
            f"Create a complete faceless, silent YouTube upload pack for this topic: '{topic}'.\n"
            "Include:\n"
            "1. 3 Title options (under 60 chars) + Thumbnail Text (3-5 words)\n"
            "2. 15-second Opening Hook + Timed Screen-Recording Beat Sheet (on-screen text only, no voiceover)\n"
            "3. Search-optimized Description + Tags\n"
            "4. A clear subscribe/comment CTA to help grow toward monetization."
        )
    else:
        task = (
            "Audit this YouTube channel to help it grow and reach monetization (1,000 subs & watch hours / Shorts views).\n"
            "Using the real video data above:\n"
            "1. What is actually working (top topics/formats) and what is flopping\n"
            "2. Packaging & CTR fixes based on these exact titles\n"
            "3. A concrete 7-day faceless upload & Shorts plan."
        )

    wh_note = f" | Watch Hours (365d): {yt.get('watch_hours', 0)}/4000" if yt.get("watch_hours_authorized") else ""
    prompt = (
        f"Channel: {yt.get('title')} | Subscribers: {yt.get('subscribers')}/1000{wh_note} | "
        f"Total Views: {yt.get('views')} | Videos: {yt.get('videos')}\n\n"
        f"Recent Videos (sorted by views):\n{video_lines}\n\n"
        f"Creator Rules:\n{skill_rules}\n\n"
        f"Task:\n{task}"
    )
    try:
        output = brain.generate_with_fallback(prompt)
        return {"ok": True, "result": output}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@app.get("/api/social/stats")
def api_social_stats():
    return social_apis.get_instagram_stats()


@app.post("/api/social/coach")
def api_social_coach(req: SocialCoachRequest):
    if not config.is_llm_ready():
        return {"ok": False, "error": "Configure an AI provider in Settings first."}

    platform = (req.platform or "instagram").strip().lower()
    if platform not in ("instagram", "threads", "facebook"):
        platform = "instagram"
    action = (req.action or "pack").strip().lower()
    topic = (req.topic or "").strip()
    notes = (req.notes or "").strip()

    ig_stats = social_apis.get_instagram_stats() if platform == "instagram" else {"configured": False}
    live_block = ""
    if ig_stats.get("configured") and not ig_stats.get("error"):
        posts_txt = "\n".join(
            f"- [{p['type']}] {p['caption']} | {p['likes']} likes | {p['comments']} comments"
            for p in (ig_stats.get("recent_posts") or [])
        )
        live_block = (
            f"Live Instagram Account: @{ig_stats.get('username')} | "
            f"Followers: {ig_stats.get('followers')} | Posts: {ig_stats.get('media_count')}\n"
            f"Recent Media:\n{posts_txt}\n\n"
        )

    ig_skill = skills_loader.get_skill("ig_creator")
    human_skill = skills_loader.get_skill("humanizer")
    rules = "\n\n".join(
        s["body"] for s in (ig_skill, human_skill) if s and s.get("body")
    )

    if action == "audit":
        if not live_block and not notes:
            return {"ok": False, "error": "Paste your recent post stats/notes (or connect Meta token in Settings) to audit."}
        task = (
            f"Audit this {platform.upper()} content and growth performance:\n"
            "1. What is working and why\n"
            "2. What to stop posting\n"
            "3. A 5-post action plan to grow followers and saves/shares."
        )
    elif action == "ideas":
        task = (
            f"Propose 5 high-reach {platform.upper()} post/Reel ideas"
            + (f" around: '{topic}'." if topic else ".")
            + " Keep video ideas faceless and silent (screen recording + on-screen text + music). Give Hook + Format + 1-line Angle for each."
        )
    else:
        if not topic and not notes:
            return {"ok": False, "error": "Enter a topic or notes first."}
        if platform == "instagram":
            task = (
                f"Create a complete copy-paste Instagram pack for: '{topic or notes}'.\n"
                "Include:\n"
                "1. 3 Hook options (on-screen card <= 6 words)\n"
                "2. Faceless Silent Reel Beat Sheet (timestamps + on-screen text, no voiceover)\n"
                "3. Copy-ready Caption (strong first line before '... more', short body, 1 CTA, 3 hashtags)."
            )
        elif platform == "threads":
            task = (
                f"Create 3 copy-paste Threads posts (short, punchy, conversational, zero AI slop) for: '{topic or notes}'."
            )
        else:
            task = (
                f"Create a copy-paste Facebook post + short Reel caption + 3 hashtags for: '{topic or notes}'."
            )

    prompt = (
        f"Platform: {platform.upper()}\n"
        f"{live_block}"
        + (f"User Insights/Notes:\n{notes}\n\n" if notes else "")
        + f"Rules (no em-dashes, no buzzwords, natural human tone):\n{rules}\n\n"
        + f"Task:\n{task}"
    )
    try:
        output = brain.generate_with_fallback(prompt)
        return {"ok": True, "result": output}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@app.get("/api/gemini/models")
def api_gemini_models():
    """List Gemini text-generation models available to the saved user key."""
    return brain.list_provider_models(provider="gemini")


@app.get("/api/history")
def api_history(q: str = "", limit: int = 100):
    bounded = max(1, min(500, limit))
    return {"messages": memory.get_recent_messages(limit=bounded, query=q)}


@app.delete("/api/history")
def api_clear_history():
    memory.clear_messages()
    return {"ok": True}


@app.get("/api/stocks")
def api_stocks():
    brief = stocks.get_market_brief()
    return {"brief": brief, "summary": stocks.format_market_text(brief)}


@app.get("/api/tasks")
def api_list_tasks():
    return {"tasks": memory.list_tasks()}


@app.post("/api/tasks")
def api_add_task(req: TaskRequest):
    task_id = memory.add_task(req.title)
    return {"id": task_id}


@app.post("/api/tasks/{task_id}/toggle")
def api_toggle_task(task_id: int):
    return {"ok": memory.toggle_task(task_id)}


@app.delete("/api/tasks/{task_id}")
def api_delete_task(task_id: int):
    return {"ok": memory.delete_task(task_id)}


@app.get("/api/notes")
def api_list_notes():
    return {"notes": memory.list_notes()}


@app.get("/api/notes/{note_id}")
def api_get_note(note_id: int):
    note = memory.get_note(note_id)
    if not note:
        return Response(status_code=404)
    return note


@app.delete("/api/notes/{note_id}")
def api_delete_note(note_id: int):
    return {"ok": memory.delete_note(note_id)}


@app.post("/api/meetings/summarize")
def api_summarize_meeting(req: MeetingRequest):
    return meetings.summarize_and_save(req.title, req.transcript)


@app.get("/api/facts")
def api_list_facts():
    return {"facts": memory.get_all_facts()}


@app.post("/api/facts")
def api_set_fact(req: FactRequest):
    memory.set_fact(req.key, req.value)
    return {"ok": True}


@app.delete("/api/facts/{key}")
def api_delete_fact(key: str):
    return {"ok": memory.delete_fact(key)}


@app.post("/api/tts")
def api_tts(req: TTSRequest):
    audio = tts.synthesize_wav(req.text)
    if audio is None:
        return Response(status_code=204)
    return Response(content=audio, media_type="audio/wav")


@app.get("/api/queue")
def api_queue_list():
    return upload_queue.list_queue()


@app.post("/api/queue/youtube/authorize")
def api_queue_yt_auth():
    return upload_queue.authorize_youtube_upload()


@app.post("/api/queue/{item_id}/approve-youtube")
def api_queue_yt_upload(item_id: str, req: YouTubeUploadApproveRequest):
    return upload_queue.upload_to_youtube(item_id, privacy=req.privacy)


@app.post("/api/queue/{item_id}/meta-assist")
def api_queue_meta_assist(item_id: str, req: MetaAssistRequest):
    return upload_queue.prepare_meta_assist(item_id, platform=req.platform)


@app.post("/api/queue/{item_id}/schedule")
def api_queue_schedule(item_id: str, req: QueueScheduleRequest):
    return upload_queue.update_schedule(item_id, scheduled_for=req.scheduled_for, status=req.status)


@app.delete("/api/queue/{item_id}")
def api_queue_delete(item_id: str):
    return upload_queue.delete_item(item_id)


@app.post("/api/queue/stats-coach")
def api_queue_stats_coach():
    return upload_queue.generate_combined_stats_coach()


@app.get("/api/queue/media/{filename}")
def api_queue_media(filename: str):
    safe = Path(filename).name
    target = (upload_queue.queue_dir() / safe).resolve()
    if not str(target).startswith(str(upload_queue.queue_dir().resolve())) or not target.is_file():
        return JSONResponse({"detail": "Media file not found"}, status_code=404)
    media_type = "video/mp4" if target.suffix.lower() == ".mp4" else None
    return FileResponse(target, media_type=media_type)


app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_index():
    return FileResponse(str(FRONTEND_DIR / "index.html"))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host=HOST, port=PORT, reload=False)
