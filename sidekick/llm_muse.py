"""The Muse client (Meta Model API, chat completions format). Same complete() method as the Gemini client."""

import json

import httpx

from sidekick import llm
from sidekick.errors import ToolError
from sidekick.llm import LLMReply, ToolCall
from sidekick.tools.registry import Tool

BASE = "https://api.meta.ai/v1"


def _messages(system: str, messages: list[dict]) -> list[dict]:
    out = [{"role": "developer", "content": system}]
    for message in messages:
        if message["role"] == "user":
            out.append({"role": "user", "content": message["text"]})
        elif message["role"] == "assistant":
            out.append(message["raw"])  # the full assistant message, with its tool_calls
        else:
            out.append({"role": "tool", "tool_call_id": message["id"], "content": json.dumps(message["result"])})
    return out


def _args(text: str | None) -> dict:
    """Bad JSON becomes {}: the tool then says which argument is missing, and the model can try again."""
    try:
        value = json.loads(text or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


class MuseLLM:
    def __init__(self, api_key: str, model: str, *, client: httpx.AsyncClient | None = None):
        self._key = api_key
        self.model = model
        self._client = client or httpx.AsyncClient()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def complete(self, system: str, messages: list[dict], tools: list[Tool]) -> LLMReply:
        body = {"model": self.model, "messages": _messages(system, messages)}
        if tools:
            body["tools"] = [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                               "parameters": t.parameters}} for t in tools]
        response = await llm.post_with_retries(self._client, f"{BASE}/chat/completions", "Muse", json=body,
                                               headers={"Authorization": f"Bearer {self._key}"}, timeout=120.0)
        if response.status_code == 429:
            raise ToolError("Muse rate limit reached.", "Wait a minute or pick another model.")
        if not response.is_success:
            raise ToolError(f"Muse refused the request (HTTP {response.status_code}): {self._api_message(response)}")
        choices = response.json().get("choices") or []
        if not choices or "message" not in choices[0]:
            raise ToolError("Muse gave no reply.", "Ask the question in another way.")
        message = choices[0]["message"]
        raw = {"role": "assistant", "content": message.get("content")}
        if message.get("tool_calls"):
            raw["tool_calls"] = message["tool_calls"]
        calls = [ToolCall(c["id"], c["function"]["name"], _args(c["function"].get("arguments")))
                 for c in message.get("tool_calls") or []]
        return LLMReply((message.get("content") or "").strip(), calls, raw)

    def _api_message(self, response: httpx.Response) -> str:
        try:
            message = str(response.json()["error"]["message"])
        except (ValueError, KeyError, TypeError):
            message = "no detail"
        return message.replace(self._key, "[key removed]")[:300]


async def list_muse_models(api_key: str, *, client: httpx.AsyncClient | None = None) -> list[str]:
    own = client is None
    client = client or httpx.AsyncClient()
    try:
        response = await client.get(f"{BASE}/models", headers={"Authorization": f"Bearer {api_key}"}, timeout=30.0)
        if not response.is_success:
            raise ToolError(f"Muse refused the model list (HTTP {response.status_code}).", "Check the API key.")
        return [m["id"] for m in response.json().get("data", []) if m.get("id", "").startswith("muse-spark")]
    finally:
        if own:
            await client.aclose()
