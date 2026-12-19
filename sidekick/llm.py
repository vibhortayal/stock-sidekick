"""The LLM interface, the Gemini client and the model choice. A new model is one new class with the same complete() method."""

import asyncio
import os
from dataclasses import dataclass
from typing import Protocol

import httpx

from sidekick.errors import ToolError
from sidekick.tools.registry import Tool

BASE = "https://generativelanguage.googleapis.com/v1beta"
KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT = "stock-sidekick", "gemini-api-key"
KEYS = {"gemini": (KEYCHAIN_ACCOUNT, "GEMINI_API_KEY", "Gemini"), "muse": ("muse-api-key", "MUSE_API_KEY", "Muse")}
RETRY_WAITS = (2, 6)  # seconds before the second and the third try
BUSY = {500, 502, 503, 504}
SCHEMA_KEYS = {"type", "properties", "required", "description", "enum", "items", "minimum", "maximum", "minItems", "maxItems"}


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass
class LLMReply:
    text: str
    tool_calls: list[ToolCall]
    raw: dict  # the model's own content, sent back unchanged in the next request


class LLM(Protocol):
    """Messages are neutral dicts: {"role": "user", "text"}, {"role": "assistant", "text", "tool_calls", "raw"},
    {"role": "tool", "id", "name", "result"}."""

    model: str

    async def complete(self, system: str, messages: list[dict], tools: list[Tool]) -> LLMReply: ...


def provider_for(model: str) -> str:
    return "muse" if model.lower().startswith("muse") else "gemini"


async def post_with_retries(client: httpx.AsyncClient, url: str, name: str, **kwargs) -> httpx.Response:
    """POST, with two more tries when the model is busy or the network fails."""
    response = None
    for wait in (*RETRY_WAITS, None):
        try:
            response = await client.post(url, **kwargs)
        except httpx.HTTPError:
            response = None
        if response is not None and response.status_code not in BUSY:
            return response
        if wait is not None:
            await asyncio.sleep(wait)
    tries = len(RETRY_WAITS) + 1
    if response is None:
        raise ToolError(f"{name} did not answer after {tries} tries.", "Check the network, or set SIDEKICK_MODEL to another model.")
    raise ToolError(f"{name} is busy (HTTP {response.status_code}) after {tries} tries.",
                    "Wait a minute, or set SIDEKICK_MODEL to another model.")


def _gemini_schema(schema: dict) -> dict:
    """Gemini accepts only a part of JSON Schema. Our own validator still checks the full schema."""
    out = {k: v for k, v in schema.items() if k in SCHEMA_KEYS}
    if "properties" in out:
        out["properties"] = {name: _gemini_schema(spec) for name, spec in out["properties"].items()}
    if "items" in out:
        out["items"] = _gemini_schema(out["items"])
    return out


def _contents(messages: list[dict]) -> list[dict]:
    contents = []
    call_ids: list = []  # ids Gemini gave for the function calls of the newest model content
    for message in messages:
        if message["role"] == "user":
            contents.append({"role": "user", "parts": [{"text": message["text"]}]})
        elif message["role"] == "assistant":
            contents.append(message["raw"])
            call_ids = [p["functionCall"].get("id") for p in message["raw"].get("parts", []) if "functionCall" in p]
        else:  # tool results of one reply go together in one user content, in call order
            response = {"name": message["name"], "response": message["result"]}
            if contents and contents[-1]["role"] == "user" and "functionResponse" in contents[-1]["parts"][0]:
                parts = contents[-1]["parts"]
            else:
                parts = []
                contents.append({"role": "user", "parts": parts})
            if len(parts) < len(call_ids) and call_ids[len(parts)]:
                response = {"id": call_ids[len(parts)], **response}
            parts.append({"functionResponse": response})
    return contents


class GeminiLLM:
    def __init__(self, api_key: str, model: str, *, client: httpx.AsyncClient | None = None):
        self._key = api_key
        self.model = model
        self._client = client or httpx.AsyncClient()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def complete(self, system: str, messages: list[dict], tools: list[Tool]) -> LLMReply:
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": _contents(messages)}
        if tools:
            body["tools"] = [{"functionDeclarations": [
                {"name": t.name, "description": t.description, "parameters": _gemini_schema(t.parameters)} for t in tools]}]
        response = await post_with_retries(self._client, f"{BASE}/models/{self.model}:generateContent", "Gemini",
                                           json=body, headers={"x-goog-api-key": self._key}, timeout=90.0)
        if response.status_code == 429:
            raise ToolError("Gemini quota reached.", "Wait a minute or pick another model.")
        if not response.is_success:
            raise ToolError(f"Gemini refused the request (HTTP {response.status_code}): {self._api_message(response)}")
        data = response.json()
        candidates = data.get("candidates") or []
        if not candidates or "content" not in candidates[0]:
            reason = (data.get("promptFeedback") or {}).get("blockReason") or (candidates[0].get("finishReason") if candidates else "no candidate")
            raise ToolError(f"Gemini gave no reply ({reason}).", "Ask the question in another way.")
        raw = candidates[0]["content"]
        raw.setdefault("role", "model")
        parts = raw.get("parts") or []
        text = "".join(p["text"] for p in parts if "text" in p and not p.get("thought")).strip()
        calls = [p["functionCall"] for p in parts if "functionCall" in p]
        tool_calls = [ToolCall(c.get("id") or f"call_{i}", c["name"], dict(c.get("args") or {})) for i, c in enumerate(calls, 1)]
        return LLMReply(text, tool_calls, raw)

    def _api_message(self, response: httpx.Response) -> str:
        try:
            message = str(response.json()["error"]["message"])
        except (ValueError, KeyError, TypeError):
            message = "no detail"
        return message.replace(self._key, "[key removed]")[:300]


async def list_models(api_key: str, *, provider: str = "gemini", client: httpx.AsyncClient | None = None) -> list[str]:
    if provider == "muse":
        from sidekick.llm_muse import list_muse_models
        return await list_muse_models(api_key, client=client)
    own = client is None
    client = client or httpx.AsyncClient()
    try:
        response = await client.get(f"{BASE}/models", params={"pageSize": 1000}, headers={"x-goog-api-key": api_key}, timeout=30.0)
        if not response.is_success:
            raise ToolError(f"Gemini refused the model list (HTTP {response.status_code}).", "Check the API key.")
        return [m["name"].removeprefix("models/") for m in response.json().get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])]
    finally:
        if own:
            await client.aclose()


async def _keychain(account: str = KEYCHAIN_ACCOUNT) -> str | None:
    """Read the key from the macOS Keychain. None when there is no Keychain or no entry."""
    try:
        process = await asyncio.create_subprocess_exec(
            "security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", account, "-w",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    except OSError:
        return None
    out, _ = await process.communicate()
    return out.decode().strip() or None if process.returncode == 0 else None


async def load_key(provider: str = "gemini") -> str:
    """The key from the Keychain, else from the environment (or .env)."""
    account, env, name = KEYS[provider]
    key = (await _keychain() if provider == "gemini" else await _keychain(account)) or os.environ.get(env, "").strip()
    if not key:
        raise ToolError(
            f"No {name} API key was found.",
            f"Add {env}=\"...\" to the .env file, or on a Mac run: "
            f"security add-generic-password -s {KEYCHAIN_SERVICE} -a {account} -w (it asks for the key).")
    return key


class FakeLLM:
    """A fixed script for a manual check of the panel with no key (SIDEKICK_FAKE_LLM=1). The tools are real."""

    model = "fake-script"

    async def complete(self, system: str, messages: list[dict], tools: list[Tool]) -> LLMReply:
        done = sum(m["role"] == "assistant" for m in messages)
        if done == 0:
            calls = [ToolCall("call_1", "get_price_history", {"ticker": "NVDA", "days": 10})]
        elif done == 1:
            calls = [ToolCall("call_1", "compute_indicators", {"ticker": "NVDA", "indicators": ["sma20", "rsi14"]}),
                     ToolCall("call_2", "rank_sectors", {"days": 30})]
        else:
            return LLMReply("This is the fixed test script, not a real model. The tool results above are real data.", [], {"role": "model", "parts": []})
        return LLMReply("", calls, {"role": "model", "parts": []})


async def make_llm() -> LLM:
    """The LLM from the settings: SIDEKICK_FAKE_LLM=1, or the client for SIDEKICK_MODEL with its stored key."""
    if os.environ.get("SIDEKICK_FAKE_LLM") == "1":
        return FakeLLM()
    model = os.environ.get("SIDEKICK_MODEL", "").strip()
    provider = provider_for(model)
    key = await load_key(provider)
    if not model:
        raise ToolError("No model is set.", "Set SIDEKICK_MODEL to a model name. To see the names, run: python -m sidekick models")
    if provider == "muse":
        from sidekick.llm_muse import MuseLLM
        return MuseLLM(key, model)
    return GeminiLLM(key, model)
