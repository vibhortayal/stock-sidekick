import json

import pytest
from starlette.testclient import TestClient

from sidekick import server
from sidekick.llm import LLMReply, ToolCall
from sidekick.tools import alerts, registry

EXT = {"Origin": "chrome-extension://abcdefghijklmnop"}


class TwoStepLLM:
    model = "scripted"

    def __init__(self):
        self.calls = 0

    async def complete(self, system, messages, tools):
        self.calls += 1
        if self.calls == 1:
            return LLMReply("", [ToolCall("call_1", "echo", {"word": "a"})], {"role": "model", "parts": []})
        return LLMReply("Done: a.", [], {"role": "model", "parts": []})


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SIDEKICK_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SIDEKICK_LOG_DIR", str(tmp_path / "logs"))

    async def echo(word: str = "x"):
        return {"word": word}

    monkeypatch.setattr(registry, "TOOLS", {"echo": registry.Tool("echo", "Echo a word back to the caller.", {"type": "object", "properties": {"word": {"type": "string"}}}, echo)})

    async def factory():
        return TwoStepLLM()

    app = server.create_app(llm_factory=factory, alert_interval=3600)
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        c.tmp = tmp_path
        yield c


def events_of(response):
    return [json.loads(line[6:]) for line in response.text.split("\n") if line.startswith("data: ")]


def test_health_shape(client):
    body = client.get("/health").json()
    assert set(body) == {"ok", "model", "key"} and body["ok"] is True


def test_ask_streams_the_events_in_order(client):
    response = client.post("/ask", json={"question": "Say a."}, headers=EXT)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = events_of(response)
    assert [e["type"] for e in events] == ["llm_reply", "tool_call", "tool_result", "llm_reply", "final"]
    assert events[-1]["text"] == "Done: a."


def test_ask_writes_a_log(client):
    client.post("/ask", json={"question": "Say a."})
    logs = sorted(p.suffix for p in (client.tmp / "logs").iterdir())
    assert logs == [".jsonl", ".md"]


@pytest.mark.parametrize("body", [{"question": ""}, {"question": "x" * 1001}, {"question": 5}, {}, []])
def test_bad_question_is_400(client, body):
    response = client.post("/ask", json=body)
    assert response.status_code == 400 and "question" in response.json()["error"]


def test_body_that_is_not_json_is_400(client):
    assert client.post("/ask", content=b"{nope", headers={"content-type": "application/json"}).status_code == 400


@pytest.mark.parametrize("path,method", [("/ask", "post"), ("/alerts", "get"), ("/health", "get")])
def test_web_page_origin_is_refused(client, path, method):
    response = getattr(client, method)(path, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403


def test_extension_origin_is_allowed_and_echoed(client):
    response = client.get("/health", headers=EXT)
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == EXT["Origin"]


def test_preflight_is_answered_for_the_extension(client):
    response = client.options("/ask", headers={**EXT, "Access-Control-Request-Method": "POST"})
    assert response.status_code == 204
    assert "POST" in response.headers["access-control-allow-methods"]
    assert response.headers["access-control-allow-origin"] == EXT["Origin"]


def test_no_origin_is_allowed_for_command_line_use(client):
    assert client.get("/health").status_code == 200


def test_other_host_name_is_refused(client):
    assert client.get("/health", headers={"Host": "evil.example:8765"}).status_code == 403


def test_alerts_are_handed_out_once(client):
    alerts.save([{"id": 1, "ticker": "NVDA", "level": 140.0, "direction": "above", "price_now": 131.2,
                  "status": "fired", "price": 140.35, "fired_at": "2026-12-19T20:00:00+00:00", "handed_out": False}])
    first = client.get("/alerts", headers=EXT).json()["fired"]
    assert len(first) == 1 and first[0]["ticker"] == "NVDA"
    assert client.get("/alerts", headers=EXT).json()["fired"] == []


def test_llm_setup_failure_is_an_error_event(client):
    async def broken():
        from sidekick.errors import ToolError
        raise ToolError("No Gemini API key was found.", "Set GEMINI_API_KEY.")

    client.app.state.llm_factory = broken
    events = events_of(client.post("/ask", json={"question": "q"}))
    assert events == [{"type": "error", "turn": 0, "message": "No Gemini API key was found. Set GEMINI_API_KEY."}]


def test_health_does_not_read_the_keychain_on_every_poll(client, monkeypatch):
    from sidekick import llm

    reads = []

    async def found():
        reads.append(1)
        return "k"

    monkeypatch.setattr(llm, "_keychain", found)
    monkeypatch.setattr(server, "_key_seen", None)
    for _ in range(3):
        assert client.get("/health").json()["key"] is True
    assert len(reads) == 1


def test_health_looks_for_the_key_of_the_model_provider(client, monkeypatch):
    from sidekick import llm

    async def missing(account=llm.KEYCHAIN_ACCOUNT):
        return None

    monkeypatch.setattr(llm, "_keychain", missing)
    monkeypatch.setattr(server, "_key_seen", None)
    monkeypatch.delenv("SIDEKICK_FAKE_LLM", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("SIDEKICK_MODEL", "muse-spark-1.3")
    monkeypatch.setenv("MUSE_API_KEY", "k")
    assert client.get("/health").json()["key"] is True


class RecordingLLM:
    """Answers at once and records what it was sent."""

    model = "scripted"
    sent: list = []

    async def complete(self, system, messages, tools):
        RecordingLLM.sent.append([m.get("text") for m in messages if m["role"] == "user"])
        return LLMReply(f"Answer {len(RecordingLLM.sent)}.", [], {"role": "model", "parts": []})


@pytest.fixture
def chat_client(client):
    RecordingLLM.sent = []

    async def factory():
        return RecordingLLM()

    client.app.state.llm_factory = factory
    server.CHATS.clear()
    return client


def test_follow_up_in_the_same_chat_sees_the_earlier_question(chat_client):
    events_of(chat_client.post("/ask", json={"question": "First?", "chat_id": "chat-aaaaaaaa"}, headers=EXT))
    events_of(chat_client.post("/ask", json={"question": "Second?", "chat_id": "chat-aaaaaaaa"}, headers=EXT))
    assert RecordingLLM.sent == [["First?"], ["First?", "Second?"]]


def test_another_chat_id_starts_fresh(chat_client):
    events_of(chat_client.post("/ask", json={"question": "First?", "chat_id": "chat-aaaaaaaa"}, headers=EXT))
    events_of(chat_client.post("/ask", json={"question": "Other?", "chat_id": "chat-bbbbbbbb"}, headers=EXT))
    assert RecordingLLM.sent == [["First?"], ["Other?"]]


def test_no_chat_id_is_a_single_question(chat_client):
    events_of(chat_client.post("/ask", json={"question": "A?"}, headers=EXT))
    events_of(chat_client.post("/ask", json={"question": "B?"}, headers=EXT))
    assert RecordingLLM.sent == [["A?"], ["B?"]]


def test_bad_chat_id_is_refused(chat_client):
    response = chat_client.post("/ask", json={"question": "A?", "chat_id": "../../etc"}, headers=EXT)
    assert response.status_code == 400 and "chat_id" in response.json()["error"]


def test_one_log_file_for_each_chat(chat_client, tmp_path):
    for q in ("First?", "Second?"):
        events_of(chat_client.post("/ask", json={"question": q, "chat_id": "chat-aaaaaaaa"}, headers=EXT))
    logs = list((tmp_path / "logs").glob("*.jsonl"))
    assert len(logs) == 1
    assert [json.loads(l)["text"] for l in logs[0].read_text().splitlines() if '"question"' in l] == ["First?", "Second?"]
    assert "Second?" in logs[0].with_suffix(".md").read_text()


def test_only_the_newest_chats_stay_in_memory(chat_client, monkeypatch):
    monkeypatch.setattr(server, "MAX_CHATS", 2)
    for n in range(3):
        events_of(chat_client.post("/ask", json={"question": "Q?", "chat_id": f"chat-{n:08d}"}, headers=EXT))
    assert list(server.CHATS) == ["chat-00000001", "chat-00000002"]


def test_logs_go_to_the_home_folder_by_default_not_into_the_repo(monkeypatch, tmp_path):
    monkeypatch.delenv("SIDEKICK_LOG_DIR", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert server.log_dir() == tmp_path / ".stock-sidekick" / "logs"


def test_log_dir_setting_still_wins(monkeypatch, tmp_path):
    monkeypatch.setenv("SIDEKICK_LOG_DIR", str(tmp_path / "mine"))
    assert server.log_dir() == tmp_path / "mine"
