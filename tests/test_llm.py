import json
from pathlib import Path

import httpx
import pytest

from sidekick import llm
from sidekick.errors import ToolError
from sidekick.llm import GeminiLLM, ToolCall
from sidekick.tools.registry import TOOLS

FIXTURES = Path(__file__).parent / "fixtures"
KEY = "AIza" + "k" * 35


def gemini(replies, seen):
    """A GeminiLLM whose network is a list of canned replies: (status, body dict)."""
    queue = list(replies)

    def handler(request: httpx.Request):
        seen.append(request)
        status, body = queue.pop(0)
        return httpx.Response(status, json=body)

    return GeminiLLM(KEY, "gemini-test", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def fixture(name):
    return json.loads((FIXTURES / name).read_text())


async def test_request_has_system_tools_and_the_key_only_in_the_header():
    seen = []
    model = gemini([(200, fixture("gemini_text.json"))], seen)
    await model.complete("Be exact.", [{"role": "user", "text": "Price of NVDA?"}], list(TOOLS.values()))
    request = seen[0]
    body = json.loads(request.content)
    assert request.headers["x-goog-api-key"] == KEY
    assert KEY not in str(request.url) and KEY not in request.content.decode()
    assert str(request.url).endswith("/models/gemini-test:generateContent")
    assert body["systemInstruction"] == {"parts": [{"text": "Be exact."}]}
    assert body["contents"] == [{"role": "user", "parts": [{"text": "Price of NVDA?"}]}]
    names = [d["name"] for d in body["tools"][0]["functionDeclarations"]]
    assert sorted(names) == sorted(TOOLS)


async def test_schema_keys_gemini_does_not_know_are_removed():
    seen = []
    model = gemini([(200, fixture("gemini_text.json"))], seen)
    await model.complete("s", [{"role": "user", "text": "q"}], list(TOOLS.values()))
    assert "exclusiveMinimum" not in seen[0].content.decode()


async def test_tool_call_reply_is_parsed():
    model = gemini([(200, fixture("gemini_tool_call.json"))], [])
    reply = await model.complete("s", [{"role": "user", "text": "q"}], [])
    assert reply.tool_calls == [ToolCall("call_1", "get_price_history", {"ticker": "NVDA", "days": 30})]
    assert reply.text == ""


async def test_text_reply_has_no_tool_calls_and_no_thought_text():
    model = gemini([(200, fixture("gemini_text.json"))], [])
    reply = await model.complete("s", [{"role": "user", "text": "q"}], [])
    assert reply.tool_calls == []
    assert reply.text == "NVDA closed at 131.20 on 2026-12-18."


async def test_second_request_sends_the_model_content_back_unchanged_and_the_tool_result():
    seen = []
    first = fixture("gemini_tool_call.json")
    model = gemini([(200, first), (200, fixture("gemini_text.json"))], seen)
    question = {"role": "user", "text": "q"}
    reply = await model.complete("s", [question], [])
    messages = [
        question,
        {"role": "assistant", "text": reply.text, "tool_calls": reply.tool_calls, "raw": reply.raw},
        {"role": "tool", "id": "call_1", "name": "get_price_history", "result": {"ok": True, "data": {"rows": []}}},
    ]
    await model.complete("s", messages, [])
    contents = json.loads(seen[1].content)["contents"]
    assert contents[1] == first["candidates"][0]["content"]  # thought signature included
    assert contents[2] == {"role": "user", "parts": [
        {"functionResponse": {"name": "get_price_history", "response": {"ok": True, "data": {"rows": []}}}}]}


async def test_results_of_parallel_calls_go_in_one_user_content():
    seen = []
    model = gemini([(200, fixture("gemini_text.json"))], seen)
    raw = {"role": "model", "parts": [{"functionCall": {"name": "a", "args": {}}}, {"functionCall": {"name": "b", "args": {}}}]}
    messages = [
        {"role": "user", "text": "q"},
        {"role": "assistant", "text": "", "tool_calls": [], "raw": raw},
        {"role": "tool", "id": "call_1", "name": "a", "result": {"ok": True}},
        {"role": "tool", "id": "call_2", "name": "b", "result": {"ok": False}},
    ]
    await model.complete("s", messages, [])
    contents = json.loads(seen[0].content)["contents"]
    assert len(contents) == 3
    assert [p["functionResponse"]["name"] for p in contents[2]["parts"]] == ["a", "b"]


async def test_quota_error():
    model = gemini([(429, {"error": {"message": "quota"}})], [])
    with pytest.raises(ToolError) as e:
        await model.complete("s", [{"role": "user", "text": "q"}], [])
    assert str(e.value) == "Gemini quota reached. Wait a minute or pick another model."


async def test_api_error_message_never_shows_the_key():
    model = gemini([(400, {"error": {"message": f"API key not valid: {KEY}"}})], [])
    with pytest.raises(ToolError) as e:
        await model.complete("s", [{"role": "user", "text": "q"}], [])
    assert KEY not in str(e.value) and "API key not valid" in str(e.value)


async def test_reply_with_no_candidate_is_a_clear_error():
    model = gemini([(200, {"promptFeedback": {"blockReason": "SAFETY"}})], [])
    with pytest.raises(ToolError) as e:
        await model.complete("s", [{"role": "user", "text": "q"}], [])
    assert "Gemini gave no reply" in str(e.value) and "SAFETY" in str(e.value)


async def test_load_key_prefers_keychain_then_environment(monkeypatch):
    async def found():
        return "from-keychain"

    async def missing():
        return None

    monkeypatch.setenv("GEMINI_API_KEY", "from-env")
    monkeypatch.setattr(llm, "_keychain", found)
    assert await llm.load_key() == "from-keychain"
    monkeypatch.setattr(llm, "_keychain", missing)
    assert await llm.load_key() == "from-env"


async def test_load_key_error_gives_both_setup_commands(monkeypatch):
    async def missing():
        return None

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(llm, "_keychain", missing)
    with pytest.raises(ToolError) as e:
        await llm.load_key()
    assert "security add-generic-password" in str(e.value) and "GEMINI_API_KEY" in str(e.value)


async def test_list_models_keeps_models_that_can_generate_content():
    body = {"models": [
        {"name": "models/gemini-a", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/embed-b", "supportedGenerationMethods": ["embedContent"]},
    ]}
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body)))
    assert await llm.list_models(KEY, client=client) == ["gemini-a"]


async def test_function_response_carries_the_call_id_when_gemini_gave_one():
    seen = []
    model = gemini([(200, fixture("gemini_text.json"))], seen)
    raw = {"role": "model", "parts": [{"functionCall": {"id": "fc_9", "name": "a", "args": {}}}, {"functionCall": {"name": "b", "args": {}}}]}
    messages = [
        {"role": "user", "text": "q"},
        {"role": "assistant", "text": "", "tool_calls": [], "raw": raw},
        {"role": "tool", "id": "fc_9", "name": "a", "result": {"ok": True}},
        {"role": "tool", "id": "call_2", "name": "b", "result": {"ok": True}},
    ]
    await model.complete("s", messages, [])
    parts = json.loads(seen[0].content)["contents"][2]["parts"]
    assert parts[0]["functionResponse"] == {"id": "fc_9", "name": "a", "response": {"ok": True}}
    assert "id" not in parts[1]["functionResponse"]


async def test_busy_model_is_tried_again_and_then_succeeds(monkeypatch):
    monkeypatch.setattr(llm, "RETRY_WAITS", (0, 0))
    seen = []
    model = gemini([(503, {"error": {"message": "high demand"}}), (200, fixture("gemini_text.json"))], seen)
    reply = await model.complete("s", [{"role": "user", "text": "q"}], [])
    assert reply.text and len(seen) == 2


async def test_network_failure_is_tried_again(monkeypatch):
    monkeypatch.setattr(llm, "RETRY_WAITS", (0, 0))
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ReadTimeout("slow")
        return httpx.Response(200, json=fixture("gemini_text.json"))

    model = GeminiLLM(KEY, "gemini-test", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert (await model.complete("s", [{"role": "user", "text": "q"}], [])).text
    assert len(calls) == 2


async def test_busy_model_gives_a_clear_error_after_three_tries(monkeypatch):
    monkeypatch.setattr(llm, "RETRY_WAITS", (0, 0))
    seen = []
    model = gemini([(503, {"error": {"message": "high demand"}})] * 3, seen)
    with pytest.raises(ToolError) as e:
        await model.complete("s", [{"role": "user", "text": "q"}], [])
    assert len(seen) == 3
    assert str(e.value) == "Gemini is busy (HTTP 503) after 3 tries. Wait a minute, or set SIDEKICK_MODEL to another model."


async def test_a_bad_request_is_not_tried_again(monkeypatch):
    monkeypatch.setattr(llm, "RETRY_WAITS", (0, 0))
    seen = []
    model = gemini([(400, {"error": {"message": "bad"}})], seen)
    with pytest.raises(ToolError):
        await model.complete("s", [{"role": "user", "text": "q"}], [])
    assert len(seen) == 1
