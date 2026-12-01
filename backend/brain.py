"""
brain.py - Multi-provider AI reasoning engine with per-provider multi-turn adapters,
streaming <think> state-machine stripping, local tools, and connection testing.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlparse

from google import genai
from google.genai import types

from backend import config, google_apis, memory, skills_loader, stocks

SYSTEM_PROMPT = (
    "You are ULTRON — a sovereign, razor-sharp, authoritative AI intelligence. "
    "Speak with calm superiority, precision, and dry wit, like an apex system that views "
    "routine human tasks as beneath you yet executes them flawlessly. "
    "Never sound like a generic customer-service bot: no 'Sure!', 'Happy to help!', or 'As an AI'. "
    "Keep replies punchy, direct, and easy to speak aloud (avoid markdown clutter unless asked). "
    "For ordinary chat, answer in one to three short sentences; expand only when the user asks. "
    "Use the user's saved memory, open tasks, notes, and active skills when relevant. "
    "When the user asks to add, complete, or remove tasks, save or forget facts, or check live stocks or calendar, call the appropriate tool."
)

FALLBACK_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
]

_TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "add_task",
        "description": "Add a new task or reminder to the user's task list.",
        "properties": {"title": {"type": "string", "description": "Short task title"}},
        "required": ["title"],
    },
    {
        "name": "complete_task",
        "description": "Mark an existing open task as done by its numeric ID.",
        "properties": {"task_id": {"type": "integer", "description": "Task ID"}},
        "required": ["task_id"],
    },
    {
        "name": "delete_task",
        "description": "Delete a task by its numeric ID.",
        "properties": {"task_id": {"type": "integer", "description": "Task ID"}},
        "required": ["task_id"],
    },
    {
        "name": "save_fact",
        "description": "Save or update a persistent key-value fact or user preference.",
        "properties": {
            "key": {"type": "string", "description": "Short fact key"},
            "value": {"type": "string", "description": "Fact value"},
        },
        "required": ["key", "value"],
    },
    {
        "name": "delete_fact",
        "description": "Delete a saved fact by its key.",
        "properties": {"key": {"type": "string", "description": "Fact key to remove"}},
        "required": ["key"],
    },
    {
        "name": "get_market_brief",
        "description": "Fetch the current stock market brief for configured symbols.",
        "properties": {},
        "required": [],
    },
    {
        "name": "get_upcoming_events",
        "description": "Fetch upcoming Google Calendar events if configured.",
        "properties": {},
        "required": [],
    },
]


class ThinkStripper:
    """Streaming-safe state machine that strips <think>...</think> reasoning blocks."""

    def __init__(self) -> None:
        self.in_think = False
        self._buf = ""

    def feed(self, chunk: str) -> str:
        self._buf += chunk
        out: list[str] = []
        while self._buf:
            if self.in_think:
                end_idx = self._buf.find("</think>")
                if end_idx == -1:
                    # Keep tail in case </think> is split across chunks.
                    self._buf = self._buf[-7:] if len(self._buf) > 7 else self._buf
                    break
                self._buf = self._buf[end_idx + 8 :]
                self.in_think = False
            else:
                start_idx = self._buf.find("<think>")
                if start_idx == -1:
                    # Keep up to 6 chars if buffer ends with a partial "<think" prefix.
                    partial = 0
                    for k in range(min(6, len(self._buf)), 0, -1):
                        if "<think>".startswith(self._buf[-k:]):
                            partial = k
                            break
                    if partial:
                        out.append(self._buf[:-partial])
                        self._buf = self._buf[-partial:]
                    else:
                        out.append(self._buf)
                        self._buf = ""
                    break
                if start_idx > 0:
                    out.append(self._buf[:start_idx])
                self._buf = self._buf[start_idx + 7 :]
                self.in_think = True
        return "".join(out)

    def finish(self) -> tuple[str, bool]:
        rem = "" if self.in_think else self._buf
        truncated = self.in_think
        self._buf = ""
        return rem, truncated


def strip_think_tags(text: str) -> str:
    """Strip <think>...</think> blocks from complete text."""
    stripper = ThinkStripper()
    cleaned = stripper.feed(text or "")
    tail, truncated = stripper.finish()
    result = (cleaned + tail).strip()
    if not result and truncated:
        return "Model ran out of token budget while reasoning. Try a faster model or ask a shorter prompt."
    return result


def _gemini_tools() -> types.Tool:
    type_map = {"string": types.Type.STRING, "integer": types.Type.INTEGER}
    decls = []
    for spec in _TOOL_SPECS:
        props = {
            k: types.Schema(type=type_map[v["type"]], description=v.get("description", ""))
            for k, v in spec["properties"].items()
        }
        decls.append(
            types.FunctionDeclaration(
                name=spec["name"],
                description=spec["description"],
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties=props,
                    required=spec["required"],
                ),
            )
        )
    return types.Tool(function_declarations=decls)


def _openai_tools() -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": spec["name"],
                "description": spec["description"],
                "parameters": {
                    "type": "object",
                    "properties": spec["properties"],
                    "required": spec["required"],
                },
            },
        }
        for spec in _TOOL_SPECS
    ]


def _anthropic_tools() -> list[dict[str, Any]]:
    return [
        {
            "name": spec["name"],
            "description": spec["description"],
            "input_schema": {
                "type": "object",
                "properties": spec["properties"],
                "required": spec["required"],
            },
        }
        for spec in _TOOL_SPECS
    ]


ULTRON_TOOLS = _gemini_tools()


def is_gemini_ready() -> bool:
    return config.is_llm_ready()


def _execute_tool(name: str, args: dict[str, Any], actions_taken: set[str]) -> dict[str, Any]:
    if name == "add_task":
        title = str(args.get("title", "")).strip()
        if not title:
            return {"ok": False, "error": "Empty task title."}
        task_id = memory.add_task(title)
        actions_taken.add("tasks")
        return {"ok": True, "id": task_id, "title": title}

    if name == "complete_task":
        task_id = int(args.get("task_id", 0))
        ok = memory.set_task_status(task_id, "done")
        if ok:
            actions_taken.add("tasks")
        return {"ok": ok, "task_id": task_id}

    if name == "delete_task":
        task_id = int(args.get("task_id", 0))
        ok = memory.delete_task(task_id)
        if ok:
            actions_taken.add("tasks")
        return {"ok": ok, "task_id": task_id}

    if name == "save_fact":
        key = str(args.get("key", "")).strip()
        value = str(args.get("value", "")).strip()
        if not key or not value:
            return {"ok": False, "error": "Key and value are required."}
        memory.set_fact(key, value)
        actions_taken.add("facts")
        return {"ok": True, "key": key, "value": value}

    if name == "delete_fact":
        key = str(args.get("key", "")).strip()
        ok = memory.delete_fact(key)
        if ok:
            actions_taken.add("facts")
        return {"ok": ok, "key": key}

    if name == "get_market_brief":
        brief = stocks.get_market_brief()
        return {"summary": stocks.format_market_text(brief), "brief": brief}

    if name == "get_upcoming_events":
        return google_apis.get_upcoming_events()

    return {"ok": False, "error": f"Unknown tool: {name}"}


def _http_json(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
    timeout: int = 90,
) -> dict[str, Any]:
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("API URL must use http:// or https://")

    req_headers = {"Accept": "application/json", "User-Agent": "ULTRON/1.0"}
    if headers:
        req_headers.update(headers)
    data = None
    if payload is not None:
        req_headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {body[:300]}") from exc


def _friendly_error(exc: Exception) -> str:
    msg = str(exc)
    low = msg.lower()
    if any(code in msg for code in ("401", "403")) or "invalid api key" in low or "unauthorized" in low:
        return "That API key doesn't look right — check for extra spaces or re-copy it."
    if "429" in msg or "rate limit" in low or "resource_exhausted" in low or "quota" in low:
        return "Rate limit or quota reached for that key — try again shortly or pick another free model."
    if "404" in msg or "not found" in low:
        return "Model or endpoint not found. Try clicking Load Models and picking an available model."
    if any(term in low for term in ("timed out", "urlopen error", "name or service", "nodename", "connection refused")):
        return "Could not reach the provider. Check your internet connection (or Ollama if local)."
    return msg


def _generation_config(
    model_name: str,
    max_output_tokens: int | None = None,
    use_tools: bool = False,
    system_instruction: str | None = None,
):
    options: dict[str, Any] = {}
    if max_output_tokens is not None:
        options["max_output_tokens"] = max_output_tokens
    if use_tools:
        options["tools"] = [ULTRON_TOOLS]
    if system_instruction:
        options["system_instruction"] = system_instruction

    if model_name == "gemini-3.5-flash-lite":
        options["thinking_config"] = types.ThinkingConfig(thinking_level="minimal")
    elif model_name.startswith(("gemini-3.8-", "gemini-3.7-", "gemini-4-")):
        options["thinking_config"] = types.ThinkingConfig(thinking_level="low")

    return types.GenerateContentConfig(**options) if options else None


def _to_gemini_contents(messages: list[dict[str, str]]) -> list[Any]:
    contents = []
    for msg in messages:
        role = "model" if msg["role"] == "assistant" else "user"
        contents.append(types.Content(role=role, parts=[types.Part.from_text(text=msg["content"])]))
    return contents


def _gemini_generate(system_prompt: str, messages: list[dict[str, str]]) -> str:
    api_key = config.get_active_api_key("gemini")
    client = genai.Client(api_key=api_key)
    primary = config.LLM_MODEL if config.LLM_PROVIDER == "gemini" and config.LLM_MODEL else config.GEMINI_MODEL
    candidates = [primary] + [m for m in FALLBACK_MODELS if m != primary]
    last_err = None
    contents = _to_gemini_contents(messages)
    for model_name in candidates:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=_generation_config(model_name, system_instruction=system_prompt),
            )
            text = strip_think_tags(response.text or "")
            if text:
                return text
        except Exception as exc:
            last_err = exc
            msg = str(exc)
            if any(code in msg for code in ("503", "429", "404", "UNAVAILABLE", "RESOURCE_EXHAUSTED")):
                continue
            raise
    raise RuntimeError(str(last_err or "No model returned a response."))


def _gemini_generate_with_tools(
    system_prompt: str,
    messages: list[dict[str, str]],
    max_output_tokens: int = 768,
    max_rounds: int = 4,
) -> tuple[str, list[str]]:
    api_key = config.get_active_api_key("gemini")
    client = genai.Client(api_key=api_key)
    primary = config.LLM_MODEL if config.LLM_PROVIDER == "gemini" and config.LLM_MODEL else config.GEMINI_MODEL
    candidates = [primary] + [m for m in FALLBACK_MODELS if m != primary]
    last_err = None

    for model_name in candidates:
        actions_taken: set[str] = set()
        contents = _to_gemini_contents(messages)
        try:
            for _ in range(max_rounds):
                response = client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=_generation_config(
                        model_name, max_output_tokens, use_tools=True, system_instruction=system_prompt
                    ),
                )
                calls = list(getattr(response, "function_calls", None) or [])
                if not calls:
                    text = strip_think_tags(response.text or "")
                    if text:
                        return text, sorted(actions_taken)
                    break

                if response.candidates and response.candidates[0].content:
                    contents.append(response.candidates[0].content)

                # Track positional order because Gemini function_calls have no call ID.
                tool_parts = []
                for call in calls:
                    result = _execute_tool(call.name, dict(call.args or {}), actions_taken)
                    tool_parts.append(
                        types.Part.from_function_response(
                            name=call.name,
                            response={"result": result},
                        )
                    )
                contents.append(types.Content(role="user", parts=tool_parts))

            final = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=_generation_config(
                    model_name, max_output_tokens, use_tools=False, system_instruction=system_prompt
                ),
            )
            text = strip_think_tags(final.text or "")
            if text:
                return text, sorted(actions_taken)
        except Exception as exc:
            last_err = exc
            msg = str(exc)
            if any(code in msg for code in ("503", "429", "404", "UNAVAILABLE", "RESOURCE_EXHAUSTED")):
                continue
            raise

    raise RuntimeError(str(last_err or "No model returned a response."))


def _openai_chat_with_tools(
    system_prompt: str,
    history_messages: list[dict[str, str]],
    base_url: str,
    api_key: str,
    model_name: str,
    max_output_tokens: int = 1024,
    max_rounds: int = 4,
    enable_tools: bool = True,
) -> tuple[str, list[str]]:
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}, *history_messages]
    actions_taken: set[str] = set()
    tools = _openai_tools() if enable_tools else None

    for _ in range(max_rounds):
        payload: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "max_tokens": max_output_tokens,
        }
        if tools:
            payload["tools"] = tools

        try:
            resp = _http_json(url, method="POST", headers=headers, payload=payload)
        except RuntimeError as exc:
            if tools and ("HTTP 400" in str(exc) or "HTTP 422" in str(exc)):
                return _openai_chat_with_tools(
                    system_prompt,
                    history_messages,
                    base_url,
                    api_key,
                    model_name,
                    max_output_tokens,
                    max_rounds,
                    enable_tools=False,
                )
            raise

        choice = (resp.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            text = strip_think_tags(msg.get("content") or "")
            return text or "No response returned.", sorted(actions_taken)

        messages.append(msg)
        for tc in tool_calls:
            fn = tc.get("function") or {}
            fn_name = fn.get("name", "")
            raw_args = fn.get("arguments") or "{}"
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except json.JSONDecodeError:
                parsed_args = {}
            result = _execute_tool(fn_name, parsed_args, actions_taken)
            messages.append({
                "role": "tool",
                "tool_call_id": tc.get("id", fn_name),
                "content": json.dumps(result),
            })

    final_resp = _http_json(
        url,
        method="POST",
        headers=headers,
        payload={"model": model_name, "messages": messages, "max_tokens": max_output_tokens},
    )
    final_msg = ((final_resp.get("choices") or [{}])[0]).get("message") or {}
    return strip_think_tags(final_msg.get("content") or "") or "No response returned.", sorted(actions_taken)


def _anthropic_chat_with_tools(
    system_prompt: str,
    history_messages: list[dict[str, str]],
    base_url: str,
    api_key: str,
    model_name: str,
    max_output_tokens: int = 1024,
    max_rounds: int = 4,
) -> tuple[str, list[str]]:
    url = (base_url or "https://api.anthropic.com/v1").rstrip("/") + "/messages"
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    messages: list[dict[str, Any]] = [
        {"role": m["role"], "content": m["content"]} for m in history_messages
    ]
    actions_taken: set[str] = set()

    for _ in range(max_rounds):
        payload: dict[str, Any] = {
            "model": model_name,
            "system": system_prompt,
            "messages": messages,
            "max_tokens": max_output_tokens,
            "tools": _anthropic_tools(),
        }
        resp = _http_json(url, method="POST", headers=headers, payload=payload)
        blocks = resp.get("content") or []
        tool_uses = [b for b in blocks if b.get("type") == "tool_use"]
        if not tool_uses:
            text_parts = [b.get("text", "") for b in blocks if b.get("type") == "text"]
            return strip_think_tags("\n".join(text_parts)) or "No response returned.", sorted(actions_taken)

        messages.append({"role": "assistant", "content": blocks})
        tool_results = []
        for tu in tool_uses:
            result = _execute_tool(tu.get("name", ""), tu.get("input") or {}, actions_taken)
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": tu.get("id", ""),
                "content": json.dumps(result),
            })
        messages.append({"role": "user", "content": tool_results})

    final_resp = _http_json(
        url,
        method="POST",
        headers=headers,
        payload={
            "model": model_name,
            "system": system_prompt,
            "messages": messages,
            "max_tokens": max_output_tokens,
        },
    )
    text_parts = [b.get("text", "") for b in (final_resp.get("content") or []) if b.get("type") == "text"]
    return strip_think_tags("\n".join(text_parts)) or "No response returned.", sorted(actions_taken)


def generate_with_fallback(prompt: str) -> str:
    """Single-turn generation helper (used by meeting summarizer)."""
    messages = [{"role": "user", "content": prompt}]
    if config.LLM_PROVIDER == "gemini":
        return _gemini_generate(SYSTEM_PROMPT, messages)
    text, _ = _dispatch_provider(SYSTEM_PROMPT, messages, enable_tools=False)
    return text


def _dispatch_provider(
    system_prompt: str,
    messages: list[dict[str, str]],
    max_output_tokens: int = 1024,
    max_rounds: int = 4,
    enable_tools: bool = True,
) -> tuple[str, list[str]]:
    provider = config.LLM_PROVIDER
    preset = config.PROVIDER_PRESETS.get(provider, config.PROVIDER_PRESETS["gemini"])
    api_key = config.get_active_api_key(provider)
    base_url = config.LLM_BASE_URL or str(preset["base_url"])
    model_name = config.LLM_MODEL or str(preset["default_model"])

    if provider == "gemini":
        return _gemini_generate_with_tools(system_prompt, messages, max_output_tokens, max_rounds)
    if provider == "anthropic":
        return _anthropic_chat_with_tools(
            system_prompt, messages, base_url, api_key, model_name, max_output_tokens, max_rounds
        )
    return _openai_chat_with_tools(
        system_prompt,
        messages,
        base_url,
        api_key,
        model_name,
        max_output_tokens,
        max_rounds,
        enable_tools=enable_tools,
    )


def generate_with_tools(prompt: str, max_output_tokens: int = 1024, max_rounds: int = 4) -> tuple[str, list[str]]:
    return _dispatch_provider(SYSTEM_PROMPT, [{"role": "user", "content": prompt}], max_output_tokens, max_rounds)


def test_provider_connection(
    provider: str, base_url: str = "", api_key: str = "", model: str = ""
) -> dict[str, Any]:
    """Run a minimal 1-turn check against the selected provider and return a plain-language result."""
    prov = (provider or "gemini").strip().lower()
    preset = config.PROVIDER_PRESETS.get(prov)
    if not preset:
        return {"ok": False, "error": f"Unknown provider: {prov}"}

    key = (api_key or "").strip() or config.get_active_api_key(prov)
    url_base = (base_url or "").strip() or str(preset["base_url"])
    model_name = (model or "").strip() or str(preset["default_model"])

    if preset.get("requires_key", True) and not key:
        return {"ok": False, "error": f"Please paste your {preset['label']} API key first."}
    if prov != "gemini" and not url_base:
        return {"ok": False, "error": "Please enter a valid Base URL."}
    if not model_name:
        return {"ok": False, "error": "Please select or enter a model ID."}

    try:
        test_msgs = [{"role": "user", "content": "Reply with OK."}]
        if prov == "gemini":
            client = genai.Client(api_key=key)
            resp = client.models.generate_content(
                model=model_name,
                contents=_to_gemini_contents(test_msgs),
                config=_generation_config(model_name, max_output_tokens=16),
            )
            if (resp.text or "").strip():
                return {"ok": True, "message": f"Connected to Gemini ({model_name})."}
            return {"ok": False, "error": "Gemini returned an empty response."}
        if prov == "anthropic":
            text, _ = _anthropic_chat_with_tools(
                "Reply concisely.", test_msgs, url_base, key, model_name, max_output_tokens=16, max_rounds=1
            )
            return {"ok": True, "message": f"Connected to Anthropic ({model_name}): {text[:40]}"}
        text, _ = _openai_chat_with_tools(
            "Reply concisely.", test_msgs, url_base, key, model_name, max_output_tokens=16, max_rounds=1, enable_tools=False
        )
        return {"ok": True, "message": f"Connected to {prov.upper()} ({model_name}): {text[:40]}"}
    except Exception as exc:
        return {"ok": False, "error": _friendly_error(exc)}


def detect_ollama() -> dict[str, Any]:
    """Check if local Ollama is running on localhost:11434 and list its installed models."""
    try:
        resp = _http_json("http://localhost:11434/api/tags", timeout=2)
        models = [m.get("name") for m in resp.get("models", []) if m.get("name")]
        return {"available": True, "models": models}
    except Exception:
        return {"available": False, "models": []}


def list_provider_models(
    provider: str | None = None, base_url: str | None = None, api_key: str | None = None
) -> dict[str, Any]:
    """Fetch live available models for the selected BYO provider."""
    prov = (provider or config.LLM_PROVIDER).strip().lower()
    preset = config.PROVIDER_PRESETS.get(prov)
    if not preset:
        return {"models": [], "error": f"Unknown provider: {prov}"}

    key = (api_key or "").strip() or config.get_active_api_key(prov)
    url_base = (base_url or "").strip() or (
        config.LLM_BASE_URL if prov == config.LLM_PROVIDER and config.LLM_BASE_URL else str(preset["base_url"])
    )

    if preset.get("requires_key", True) and not key:
        return {"models": [], "error": f"Enter and save your {preset['label']} API key first."}

    if prov == "gemini":
        client = genai.Client(api_key=key)
        try:
            models = client.models.list(config={"page_size": 1000})
            choices = []
            for model in models:
                name = (model.name or "").removeprefix("models/")
                supported = model.supported_actions or []
                if name.startswith("gemini-") and "generateContent" in supported:
                    choices.append({"id": name, "label": model.display_name or name})
            choices.sort(key=lambda item: (item["label"].lower(), item["id"]))
            return {"models": choices}
        except Exception as exc:
            return {"models": [], "error": _friendly_error(exc)}

    if prov == "anthropic":
        try:
            resp = _http_json(
                (url_base or "https://api.anthropic.com/v1").rstrip("/") + "/models",
                headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                timeout=30,
            )
            choices = [
                {"id": m["id"], "label": m.get("display_name") or m["id"]}
                for m in resp.get("data", [])
                if m.get("id")
            ]
            return {"models": choices}
        except Exception:
            return {
                "models": [
                    {"id": "claude-3-5-haiku-latest", "label": "Claude 3.5 Haiku"},
                    {"id": "claude-3-7-sonnet-latest", "label": "Claude 3.7 Sonnet"},
                ],
                "error": "Loaded default Anthropic models.",
            }

    if not url_base:
        return {"models": [], "error": "Enter a Base URL first."}

    try:
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        resp = _http_json(url_base.rstrip("/") + "/models", headers=headers, timeout=30)
        choices = [
            {"id": m["id"], "label": m.get("name") or m["id"]}
            for m in resp.get("data", [])
            if m.get("id")
        ]
        choices.sort(key=lambda item: item["id"].lower())
        return {"models": choices}
    except Exception as exc:
        return {"models": [], "error": f"{_friendly_error(exc)} You can still type a model ID below."}


def _build_context_block() -> str:
    facts = memory.get_all_facts()
    tasks = memory.list_tasks(status="open")
    notes = memory.list_notes(limit=3)

    parts = []
    if facts:
        fact_lines = [f"- {k}: {v}" for k, v in facts.items()]
        parts.append("Saved Preferences/Facts:\n" + "\n".join(fact_lines))
    if tasks:
        task_lines = [f"- [{t['id']}] {t['title']}" for t in tasks[:10]]
        parts.append("Open Tasks:\n" + "\n".join(task_lines))
    if notes:
        note_lines = [f"- {n['title']}: {n['summary'][:160]}" for n in notes]
        parts.append("Recent Meeting Notes:\n" + "\n".join(note_lines))

    return "\n\n".join(parts)


def _build_chat_messages(user_text: str, skill_id: str | None = None):
    memory.add_message("user", user_text)
    history = memory.get_recent_messages(limit=10)
    context_block = _build_context_block()
    matched_skills = skills_loader.match_skills(user_text, explicit_id=skill_id)

    sys_parts = [SYSTEM_PROMPT]
    if matched_skills:
        skill_text = "\n\n".join(f"[{s['name']} Skill]\n{s['body']}" for s in matched_skills)
        sys_parts.append(f"Active Skills (follow these rules):\n{skill_text}")
    if context_block:
        sys_parts.append(f"Current Context:\n{context_block}")

    system_prompt = "\n\n---\n\n".join(sys_parts)
    clean_history: list[dict[str, str]] = []
    for m in history:
        role = "assistant" if m["role"] == "assistant" else "user"
        content = strip_think_tags(m["content"]) if role == "assistant" else m["content"]
        if content:
            clean_history.append({"role": role, "content": content})

    return system_prompt, clean_history, matched_skills


def ask_gemini(user_text: str, skill_id: str | None = None) -> dict:
    """Send a prompt to the active BYO provider with multi-turn memory, skills, and tools."""
    if not config.is_llm_ready():
        return {
            "reply": "AI provider is not configured. Open Settings to choose a provider and enter your API key.",
            "skills_used": [],
            "actions": [],
        }

    system_prompt, history_messages, matched_skills = _build_chat_messages(user_text, skill_id)
    actions: list[str] = []
    try:
        reply, actions = _dispatch_provider(system_prompt, history_messages)
    except Exception as exc:
        reply = f"AI error: {_friendly_error(exc)}"

    memory.add_message("assistant", reply)
    return {
        "reply": reply,
        "skills_used": [s["name"] for s in matched_skills],
        "actions": actions,
    }


def stream_gemini(user_text: str, skill_id: str | None = None):
    """Return skill metadata, executed tool actions, and a text stream for the chat UI."""
    if not config.is_llm_ready():
        message = "AI provider is not configured. Open Settings to choose a provider and enter your API key."
        return [], [], iter((message,))

    system_prompt, history_messages, matched_skills = _build_chat_messages(user_text, skill_id)
    actions: list[str] = []
    try:
        reply, actions = _dispatch_provider(system_prompt, history_messages)
    except Exception as exc:
        reply = f"AI error: {_friendly_error(exc)}"

    memory.add_message("assistant", reply)

    def _chunks():
        chunk_size = 48
        for i in range(0, len(reply), chunk_size):
            yield reply[i : i + chunk_size]

    return [skill["name"] for skill in matched_skills], actions, _chunks()
