import json

from sidekick.runlog import RunLog, redact

KEY = "AIza" + "a" * 35
EVENTS = [
    {"type": "llm_reply", "turn": 1, "text": "", "tool_calls": [{"id": "call_1", "name": "echo", "args": {"word": "a"}}]},
    {"type": "tool_call", "turn": 1, "id": "call_1", "name": "echo", "args": {"word": "a"}},
    {"type": "tool_result", "turn": 1, "id": "call_1", "name": "echo", "ok": True, "result": {"word": "a"}},
    {"type": "final", "turn": 2, "text": "Done: a."},
]


def test_redact_masks_a_google_key():
    assert redact(f"x {KEY} y") == "x [key removed] y"


def test_log_has_one_json_line_per_event_and_a_readable_copy(tmp_path):
    log = RunLog(tmp_path, "Say a, please!", model="scripted")
    for event in EVENTS:
        log.write(event)
    log.close()
    jsonl = list(tmp_path.glob("*.jsonl"))[0]
    lines = [json.loads(line) for line in jsonl.read_text().splitlines()]
    assert lines[0]["type"] == "question" and lines[0]["text"] == "Say a, please!" and lines[0]["model"] == "scripted"
    assert lines[1:] == EVENTS
    assert jsonl.name.endswith("-say-a-please.jsonl")
    markdown = jsonl.with_suffix(".md").read_text()
    assert "Say a, please!" in markdown and "Done: a." in markdown
    assert "Tool call: `echo`" in markdown and '"word": "a"' in markdown


def test_a_key_in_an_event_never_reaches_the_files(tmp_path):
    log = RunLog(tmp_path, "q")
    log.write({"type": "error", "turn": 1, "message": f"bad key {KEY}"})
    log.close()
    assert all(KEY not in p.read_text() for p in tmp_path.iterdir())


def test_a_follow_up_question_goes_in_the_same_log(tmp_path):
    log = RunLog(tmp_path, "Say a.", model="scripted")
    log.write({"type": "final", "turn": 1, "text": "a"})
    log.close()
    log.add_question("And b?")
    log.write({"type": "final", "turn": 1, "text": "b"})
    log.close()
    files = sorted(p.name for p in tmp_path.iterdir())
    assert len(files) == 2
    jsonl = list(tmp_path.glob("*.jsonl"))[0]
    lines = [json.loads(line) for line in jsonl.read_text().splitlines()]
    assert [l["type"] for l in lines] == ["question", "final", "question", "final"] and lines[2]["text"] == "And b?"
    markdown = jsonl.with_suffix(".md").read_text()
    assert markdown.index("Say a.") < markdown.index("## Follow-up question") < markdown.index("And b?")
