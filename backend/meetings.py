"""
meetings.py - Summarizes meeting transcripts and saves structured notes to SQLite.
"""

from backend import config, memory
from backend.brain import generate_with_fallback


def summarize_and_save(title: str, transcript: str) -> dict:
    """Summarize a meeting transcript via Gemini (or save raw if no key) and store it."""
    clean_title = title.strip() or "Meeting Note"
    clean_text = transcript.strip()
    if not clean_text:
        return {"error": "Transcript is empty."}

    if config.is_llm_ready():
        prompt = (
            "Summarize this meeting transcript into:\n"
            "1. Key Decisions\n2. Action Items\n3. Short Summary\n\n"
            f"Transcript:\n{clean_text}"
        )
        try:
            summary = generate_with_fallback(prompt)
        except Exception as exc:
            summary = f"(Summary failed: {exc})\n\n{clean_text[:500]}"
    else:
        summary = f"(AI provider not configured — saved raw excerpt)\n\n{clean_text[:500]}"

    note_id = memory.add_note(clean_title, summary, clean_text)
    return {"id": note_id, "title": clean_title, "summary": summary}
