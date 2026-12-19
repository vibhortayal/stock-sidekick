import json
from pathlib import Path

import httpx
import pytest

from sidekick import llm
from sidekick.errors import ToolError
from sidekick.llm_muse import MuseLLM
from sidekick.tools.registry import TOOLS

FIXTURES = Path(__file__).parent / "fixtures"
KEY = "muse-secret-key-123"


def fixture(name):
    return json.loads((FIXTURES / name).read_text())


def muse(replies, seen):
    """A MuseLLM whose network is a list of canned replies: (status, body dict)."""
    queue = list(replies)

    def handler(request: httpx.Request):
        seen.append(request)
        status, body = queue.pop(0)
        return httpx.Response(status, json=body)

    return MuseLLM(KEY, "muse-spark-1.3", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_request_has_developer_message_tools_and_the_key_only_in_the_header():
    seen = []
    model = muse([(200, fixture("muse_text.json"))], seen)
    await model.complete("Be exact.", [{"role": "user", "text": "Price of NVDA?"}], list(TOOLS.values()))
    request = seen[0]
    body = json.loads(request.content)
    assert str(request.url) == "https://api.meta.ai/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert KEY not in request.content.decode()
    assert body["model"] == "muse-spark-1.3"
    assert body["messages"] == [{"role": "developer", "content": "Be exact."}, {"role": "user", "content": "Price of NVDA?"}]
    names = [t["function"]["name"] for t in body["tools"]]
    assert set(names) == set(TOOLS) and all(t["type"] == "function" for t in body["tools"])
    first = body["tools"][0]["function"]
    assert first["parameters"] == TOOLS[first["name"]].parameters


async def test_no_tools_key_when_there_are_no_tools():
    seen = []
    await muse([(200, fixture("muse_text.json"))], seen).complete("s", [{"role": "user", "text": "q"}], [])
    assert "tools" not in json.loads(seen[0].content)


async def test_tool_call_reply_is_parsed_with_json_arguments():
    reply = await muse([(200, fixture("muse_tool_call.json"))], []).complete("s", [{"role": "user", "text": "q"}], [])
    assert reply.text == "I'll look up the current price of NVDA for you."
    assert [(c.id, c.name, c.args) for c in reply.tool_calls] == [
        ("call_22d37bb2-43ce-471c-8898-937473dab929", "get_price_history", {"ticker": "NVDA"})]
    assert reply.raw["role"] == "assistant" and reply.raw["tool_calls"][0]["function"]["name"] == "get_price_history"


async def test_text_reply_has_no_tool_calls():
    reply = await muse([(200, fixture("muse_text.json"))], []).complete("s", [{"role": "user", "text": "q"}], [])
    assert reply.text == "The price of NVDA is **$123.4**." and reply.tool_calls == []


async def test_bad_json_arguments_become_empty_args_so_the_tool_reports_what_is_missing():
    body = fixture("muse_tool_call.json")
    body["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = "{not json"
    reply = await muse([(200, body)], []).complete("s", [{"role": "user", "text": "q"}], [])
    assert reply.tool_calls[0].args == {}


async def test_history_replays_the_assistant_message_and_sends_tool_results_with_their_ids():
    seen = []
    first = await muse([(200, fixture("muse_tool_call.json"))], []).complete("s", [{"role": "user", "text": "q"}], [])
    call = first.tool_calls[0]
    messages = [{"role": "user", "text": "q"},
                {"role": "assistant", "text": first.text, "tool_calls": first.tool_calls, "raw": first.raw},
                {"role": "tool", "id": call.id, "name": call.name, "result": {"ok": True, "data": {"close": 1.5}}}]
    await muse([(200, fixture("muse_text.json"))], seen).complete("s", messages, [])
    sent = json.loads(seen[0].content)["messages"]
    assert sent[2]["role"] == "assistant" and sent[2]["tool_calls"] == first.raw["tool_calls"]
    assert "refusal" not in sent[2]
    assert sent[3] == {"role": "tool", "tool_call_id": call.id, "content": json.dumps({"ok": True, "data": {"close": 1.5}})}


async def test_busy_server_is_tried_again(monkeypatch):
    monkeypatch.setattr(llm, "RETRY_WAITS", (0, 0))
    seen = []
    reply = await muse([(503, {}), (200, fixture("muse_text.json"))], seen).complete("s", [{"role": "user", "text": "q"}], [])
    assert len(seen) == 2 and reply.text


async def test_rate_limit_error():
    with pytest.raises(ToolError) as e:
        await muse([(429, {"error": {"message": "slow down"}})], []).complete("s", [{"role": "user", "text": "q"}], [])
    assert str(e.value) == "Muse rate limit reached. Wait a minute or pick another model."


async def test_api_error_message_never_shows_the_key():
    with pytest.raises(ToolError) as e:
        await muse([(400, {"error": {"message": f"bad key {KEY}"}})], []).complete("s", [{"role": "user", "text": "q"}], [])
    assert KEY not in str(e.value) and "Muse refused the request (HTTP 400)" in str(e.value)


def test_provider_comes_from_the_model_name():
    assert llm.provider_for("muse-spark-1.3") == "muse"
    assert llm.provider_for("gemini-flash-latest") == "gemini"


async def test_muse_key_from_keychain_then_environment(monkeypatch):
    accounts = []

    async def keychain(account=llm.KEYCHAIN_ACCOUNT):
        accounts.append(account)
        return None

    monkeypatch.setattr(llm, "_keychain", keychain)
    monkeypatch.setenv("MUSE_API_KEY", "from-env")
    assert await llm.load_key("muse") == "from-env"
    assert accounts == ["muse-api-key"]


async def test_missing_muse_key_names_the_setting(monkeypatch):
    async def keychain(account=llm.KEYCHAIN_ACCOUNT):
        return None

    monkeypatch.setattr(llm, "_keychain", keychain)
    monkeypatch.delenv("MUSE_API_KEY", raising=False)
    with pytest.raises(ToolError) as e:
        await llm.load_key("muse")
    assert "No Muse API key was found" in str(e.value) and "MUSE_API_KEY" in str(e.value)


async def test_make_llm_picks_muse_for_a_muse_model(monkeypatch):
    async def keychain(account=llm.KEYCHAIN_ACCOUNT):
        return None

    monkeypatch.setattr(llm, "_keychain", keychain)
    monkeypatch.delenv("SIDEKICK_FAKE_LLM", raising=False)
    monkeypatch.setenv("SIDEKICK_MODEL", "muse-spark-1.3")
    monkeypatch.setenv("MUSE_API_KEY", "k")
    model = await llm.make_llm()
    assert isinstance(model, MuseLLM) and model.model == "muse-spark-1.3"
    await model.aclose()


async def test_muse_model_list_keeps_the_text_models():
    body = {"data": [{"id": "muse-image-2.0"}, {"id": "muse-spark-1.3"}, {"id": "muse-spark-1.2"}, {"id": "sam-3.1"}]}
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body)))
    assert await llm.list_models(KEY, provider="muse", client=client) == ["muse-spark-1.3", "muse-spark-1.2"]
