"""Automated tests for ULTRON backend modules and FastAPI endpoints."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import brain, config, main, memory, skills_loader, stt, tts


class TestUltronApp(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.data_dir = self.tmp_dir / "data"
        self.skills_dir = self.tmp_dir / "skills"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.skills_dir.mkdir(parents=True, exist_ok=True)

        self._orig_config = {
            "DATA_DIR": config.DATA_DIR,
            "DB_PATH": config.DB_PATH,
            "SKILLS_DIR": config.SKILLS_DIR,
            "SETTINGS_PATH": config.SETTINGS_PATH,
            "GEMINI_API_KEY": config.GEMINI_API_KEY,
            "GEMINI_MODEL": config.GEMINI_MODEL,
            "LLM_PROVIDER": config.LLM_PROVIDER,
            "LLM_API_KEY": config.LLM_API_KEY,
            "LLM_BASE_URL": config.LLM_BASE_URL,
            "LLM_MODEL": config.LLM_MODEL,
            "KOKORO_VOICE": config.KOKORO_VOICE,
            "KOKORO_SPEED": config.KOKORO_SPEED,
            "YOUTUBE_API_KEY": config.YOUTUBE_API_KEY,
            "YOUTUBE_CHANNEL_ID": config.YOUTUBE_CHANNEL_ID,
            "META_ACCESS_TOKEN": config.META_ACCESS_TOKEN,
            "IG_USER_ID": config.IG_USER_ID,
            "GOOGLE_CLIENT_SECRET_PATH": config.GOOGLE_CLIENT_SECRET_PATH,
            "STOCK_SYMBOLS": list(config.STOCK_SYMBOLS),
        }

        config.DATA_DIR = self.data_dir
        config.DB_PATH = self.data_dir / "test_memory.db"
        config.SKILLS_DIR = self.skills_dir
        config.SETTINGS_PATH = self.tmp_dir / ".env"
        memory.DB_PATH = config.DB_PATH
        memory.init_db()
        self.client = TestClient(main.app)

    def tearDown(self) -> None:
        for key, value in self._orig_config.items():
            setattr(config, key, value)
        memory.DB_PATH = config.DB_PATH
        self._tmp.cleanup()

    def test_memory_crud_tasks_facts_notes(self) -> None:
        task_id = memory.add_task("Audit release build")
        self.assertEqual(len(memory.list_tasks(status="open")), 1)
        self.assertTrue(memory.set_task_status(task_id, "done"))
        self.assertEqual(len(memory.list_tasks(status="open")), 0)
        self.assertTrue(memory.delete_task(task_id))
        self.assertEqual(memory.list_tasks(), [])

        memory.set_fact("city", "Mumbai")
        self.assertEqual(memory.get_all_facts()["city"], "Mumbai")
        self.assertTrue(memory.delete_fact("city"))
        self.assertEqual(memory.get_all_facts(), {})

        note_id = memory.add_note("Standup", "Decided to ship v1.1", "raw transcript")
        note = memory.get_note(note_id)
        self.assertIsNotNone(note)
        self.assertEqual(note["title"], "Standup")
        self.assertTrue(memory.delete_note(note_id))
        self.assertIsNone(memory.get_note(note_id))

    def test_skills_crud_and_matching(self) -> None:
        saved = skills_loader.save_skill(
            "x_threads",
            "X Threads",
            "tweet, thread",
            "Write punchy threads",
            "Keep hooks short.",
        )
        self.assertEqual(saved["id"], "x_threads")
        fetched = skills_loader.get_skill("x_threads")
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched["body"], "Keep hooks short.")

        matched = skills_loader.match_skills("Draft a tweet about QA")
        self.assertEqual([m["id"] for m in matched], ["x_threads"])

        self.assertTrue(skills_loader.delete_skill("x_threads"))
        self.assertIsNone(skills_loader.get_skill("x_threads"))

    def test_settings_live_update_and_clear(self) -> None:
        res = self.client.post(
            "/api/settings",
            json={
                "GEMINI_API_KEY": "test-gemini-key",
                "KOKORO_VOICE": "am_onyx",
                "KOKORO_SPEED": "1.15",
                "YOUTUBE_CHANNEL_ID": "UC123",
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(config.GEMINI_API_KEY, "test-gemini-key")
        self.assertEqual(config.KOKORO_VOICE, "am_onyx")
        self.assertAlmostEqual(config.KOKORO_SPEED, 1.15)
        self.assertEqual(config.YOUTUBE_CHANNEL_ID, "UC123")

        if os.name == "nt":
            env_text = config.SETTINGS_PATH.read_text(encoding="utf-8")
            self.assertIn("GEMINI_API_KEY_DPAPI=", env_text)
            self.assertNotIn("test-gemini-key", env_text)

        # Clear optional text field and secret key
        res = self.client.post(
            "/api/settings",
            json={"YOUTUBE_CHANNEL_ID": "", "clear_gemini_key": True},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(config.YOUTUBE_CHANNEL_ID, "")
        self.assertEqual(config.GEMINI_API_KEY, "")

    def test_tts_clean_for_speech_and_dynamic_voice(self) -> None:
        cleaned = tts._clean_for_speech("## Status\n- **Online**: `ready` [docs](https://example.com)")
        self.assertEqual(cleaned, "Status Online: ready docs")

        config.KOKORO_VOICE = "am_onyx"
        config.KOKORO_SPEED = 1.25

        class FakeKokoro:
            def __init__(self) -> None:
                self.calls = []

            def create(self, text, voice, speed, lang):
                self.calls.append((text, voice, speed, lang))
                import numpy as np

                return np.zeros(160, dtype=np.float32), 24000

        fake = FakeKokoro()
        with patch.object(tts, "_get_kokoro", return_value=fake):
            wav_bytes = tts.synthesize_wav("**Hello** world")

        self.assertIsNotNone(wav_bytes)
        self.assertEqual(fake.calls[0], ("Hello world", "am_onyx", 1.25, "en-us"))

    def test_api_routes_facts_notes_skills(self) -> None:
        self.client.post("/api/facts", json={"key": "role", "value": "QA"})
        self.assertEqual(self.client.get("/api/facts").json()["facts"]["role"], "QA")
        self.client.delete("/api/facts/role")
        self.assertEqual(self.client.get("/api/facts").json()["facts"], {})

        note_id = memory.add_note("Sync", "Summary body", "Raw")
        self.assertEqual(self.client.get(f"/api/notes/{note_id}").json()["summary"], "Summary body")
        self.client.delete(f"/api/notes/{note_id}")
        self.assertEqual(self.client.get(f"/api/notes/{note_id}").status_code, 404)

    def test_brain_tool_calling_stream(self) -> None:
        config.GEMINI_API_KEY = "mock-key"

        tool_call = SimpleNamespace(name="add_task", args={"title": "Verify installer"})
        first_resp = SimpleNamespace(
            function_calls=[tool_call],
            candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
            text="",
        )
        second_resp = SimpleNamespace(
            function_calls=[],
            candidates=[],
            text="Task logged.",
        )

        class FakeModels:
            def __init__(self) -> None:
                self.step = 0

            def generate_content(self, **_kwargs):
                self.step += 1
                return first_resp if self.step == 1 else second_resp

        fake_client = SimpleNamespace(models=FakeModels())
        with patch.object(brain.genai, "Client", return_value=fake_client):
            res = self.client.post("/api/chat/stream", json={"message": "Add a task to verify installer"})

        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.text, "Task logged.")
        self.assertIn("tasks", res.headers.get("X-Ultron-Actions", ""))
        tasks = memory.list_tasks(status="open")
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["title"], "Verify installer")

    def test_nvidia_nemotron_byo_provider_and_models(self) -> None:
        res = self.client.post(
            "/api/settings",
            json={
                "LLM_PROVIDER": "nvidia",
                "LLM_API_KEY": "nvapi-test-key",
                "LLM_BASE_URL": "https://integrate.api.nvidia.com/v1",
                "LLM_MODEL": "nvidia/llama-3.3-nemotron-super-49b-v1.5",
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(config.LLM_PROVIDER, "nvidia")
        self.assertEqual(config.get_active_api_key("nvidia"), "nvapi-test-key")
        self.assertTrue(config.is_llm_ready())

        with patch.object(
            brain,
            "_http_json",
            return_value={
                "data": [{"id": "nvidia/llama-3.3-nemotron-super-49b-v1.5"}]
            },
        ):
            models_res = self.client.get("/api/llm/models?provider=nvidia")
        self.assertEqual(models_res.status_code, 200)
        self.assertEqual(
            models_res.json()["models"][0]["id"],
            "nvidia/llama-3.3-nemotron-super-49b-v1.5",
        )

        with patch.object(
            brain,
            "_http_json",
            return_value={
                "choices": [{"message": {"content": "Nemotron online."}}]
            },
        ):
            chat_res = self.client.post("/api/chat/stream", json={"message": "Status report"})
        self.assertEqual(chat_res.status_code, 200)
        self.assertEqual(chat_res.text, "Nemotron online.")

    def test_think_stripper_and_llm_test_endpoint(self) -> None:
        stripper = brain.ThinkStripper()
        out = stripper.feed("Hello <thi") + stripper.feed("nk>secret reasoning</th") + stripper.feed("ink> world")
        tail, truncated = stripper.finish()
        self.assertFalse(truncated)
        self.assertEqual((out + tail).strip(), "Hello  world")

        self.assertIn("budget", brain.strip_think_tags("<think>cut off mid-thought").lower())

        with patch.object(
            brain,
            "_http_json",
            return_value={"choices": [{"message": {"content": "OK"}}]},
        ):
            res = self.client.post(
                "/api/llm/test",
                json={
                    "provider": "groq",
                    "base_url": "https://api.groq.com/openai/v1",
                    "api_key": "gsk_test",
                    "model": "llama-3.3-70b-versatile",
                },
            )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()["ok"])

    def test_stt_status_and_ollama_detect(self) -> None:
        self.assertTrue(stt.is_stt_ready())
        st = self.client.get("/api/stt/status")
        self.assertEqual(st.status_code, 200)
        self.assertIn("recording", st.json())

        with patch.object(brain, "_http_json", side_effect=OSError("connection refused")):
            ol = self.client.get("/api/ollama/detect")
        self.assertEqual(ol.status_code, 200)
        self.assertFalse(ol.json()["available"])

    def test_history_search_and_recall(self) -> None:
        memory.add_message("user", "Draft a LinkedIn post about ULTRON")
        memory.add_message("assistant", "Here is your LinkedIn draft.")
        memory.add_message("user", "Check Mumbai weather")

        all_hist = self.client.get("/api/history").json()["messages"]
        self.assertEqual(len(all_hist), 3)

        filtered = self.client.get("/api/history?q=LinkedIn").json()["messages"]
        self.assertEqual(len(filtered), 2)
        self.assertIn("LinkedIn", filtered[0]["content"])

    def test_security_guards_csrf_host_and_url_scheme(self) -> None:
        # Cross-origin POST must be rejected
        csrf_res = self.client.post(
            "/api/facts",
            json={"key": "pwn", "value": "1"},
            headers={"Origin": "https://evil.example"},
        )
        self.assertEqual(csrf_res.status_code, 403)

        # Non-loopback Host header must be rejected
        host_res = self.client.get("/api/status", headers={"Host": "evil.example:8123"})
        self.assertEqual(host_res.status_code, 403)

        # Non-HTTP(S) LLM_BASE_URL must be rejected
        bad_url = self.client.post(
            "/api/settings",
            json={"LLM_PROVIDER": "custom", "LLM_BASE_URL": "file:///etc/passwd"},
        )
        self.assertEqual(bad_url.status_code, 400)
        with self.assertRaises(ValueError):
            brain._http_json("file:///etc/passwd")

    def test_youtube_growth_coach(self) -> None:
        config.GEMINI_API_KEY = "mock-key"
        fake_yt = {
            "configured": True,
            "title": "Corporate Introvert Gamer",
            "subscribers": "22",
            "views": "27505",
            "videos": "65",
            "sub_goal": 1000,
            "sub_pct": 2.2,
            "recent_videos": [
                {
                    "id": "v1",
                    "title": "Offline AI Demo",
                    "published_at": "2026-12-01",
                    "views": 1200,
                    "likes": 80,
                    "comments": 10,
                    "duration": "PT45S",
                }
            ],
        }
        with patch("backend.google_apis.get_youtube_stats", return_value=fake_yt), patch.object(
            brain, "generate_with_fallback", return_value="Double down on Shorts."
        ):
            res = self.client.post("/api/youtube/coach", json={"action": "audit"})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()["ok"])
        self.assertEqual(res.json()["result"], "Double down on Shorts.")

    def test_social_growth_coach_and_meta_settings(self) -> None:
        config.GEMINI_API_KEY = "mock-key"
        res = self.client.post(
            "/api/settings",
            json={"META_ACCESS_TOKEN": "meta-secret", "IG_USER_ID": "1784123"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(config.META_ACCESS_TOKEN, "meta-secret")
        self.assertEqual(config.IG_USER_ID, "1784123")
        self.assertTrue(self.client.get("/api/settings").json()["has_meta_token"])

        with patch("backend.social_apis.get_instagram_stats", return_value={"configured": False}), patch.object(
            brain, "generate_with_fallback", return_value="IG Reel Hook + Caption ready."
        ):
            coach_res = self.client.post(
                "/api/social/coach",
                json={"platform": "instagram", "action": "pack", "topic": "Offline AI"},
            )
        self.assertEqual(coach_res.status_code, 200)
        self.assertTrue(coach_res.json()["ok"])
        self.assertIn("IG Reel", coach_res.json()["result"])

    def test_upload_approval_queue_and_stats_coach(self) -> None:
        from backend import upload_queue

        config.GEMINI_API_KEY = "mock-key"
        sample_items = [{
            "id": "cp_test1",
            "title": "Logpile Offline Demo",
            "format_type": "reel_short",
            "platform": "both",
            "status": "pending_approval",
            "scheduled_for": "2026-01-01T10:00",
            "ig_caption": "Offline launcher caption #gaming",
            "yt_description": "Logpile demo",
            "tags": ["logpile", "gaming"],
            "media_paths": [],
        }]
        upload_queue._save_queue(sample_items)
        q = self.client.get("/api/queue").json()
        self.assertEqual(q["pending_count"], 1)
        self.assertEqual(q["due_count"], 1)

        with patch.object(upload_queue, "open_media_folder", return_value={"ok": True}):
            assist = self.client.post("/api/queue/cp_test1/meta-assist", json={"platform": "instagram"}).json()
        self.assertTrue(assist["ok"])
        self.assertIn("Offline launcher caption", assist["copy_text"])

        with patch("backend.google_apis.get_youtube_stats", return_value={"subscribers": "25", "recent_videos": []}), patch(
            "backend.social_apis.get_instagram_stats", return_value={"followers": "10", "recent_media": []}
        ), patch.object(brain, "generate_with_fallback", return_value="Next idea: 3-step Logpile demo"):
            sc = self.client.post("/api/queue/stats-coach").json()
        self.assertTrue(sc["ok"])
        self.assertIn("Logpile", sc["result"])

        self.client.delete("/api/queue/cp_test1")

    def test_youtube_watch_hours_analytics(self) -> None:
        from backend import google_apis

        # Without OAuth token, safely returns unconfigured watch hours
        res = google_apis.get_youtube_watch_hours()
        self.assertFalse(res["watch_hours_authorized"])
        self.assertEqual(res["watch_goal"], 4000)

        # With mocked OAuth token and YouTube Analytics client
        tok_path = config.DATA_DIR / "youtube_oauth_token.json"
        tok_path.write_text('{"token":"mock"}', encoding="utf-8")

        class FakeCreds:
            def has_scopes(self, scopes):
                return True

        class FakeExec:
            def execute(self):
                return {"rows": [[12000.0]]}  # 200 hours

        class FakeReports:
            def query(self, **kwargs):
                return FakeExec()

        class FakeYTA:
            def reports(self):
                return FakeReports()

        with patch("google.oauth2.credentials.Credentials.from_authorized_user_file", return_value=FakeCreds()), patch(
            "googleapiclient.discovery.build", return_value=FakeYTA()
        ):
            wh = google_apis.get_youtube_watch_hours()
        self.assertTrue(wh["watch_hours_authorized"])
        self.assertEqual(wh["watch_hours"], 200.0)
        self.assertEqual(wh["watch_pct"], 5.0)


if __name__ == "__main__":
    unittest.main()
