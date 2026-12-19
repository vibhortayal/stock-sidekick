import json
from pathlib import Path

EXT = Path(__file__).parent.parent / "extension"


def test_manifest_has_exactly_the_needed_permissions():
    manifest = json.loads((EXT / "manifest.json").read_text())
    assert manifest["manifest_version"] == 3
    assert sorted(manifest["permissions"]) == ["alarms", "notifications", "sidePanel"]
    assert manifest["host_permissions"] == ["http://127.0.0.1:8765/*"]
    assert manifest["side_panel"]["default_path"] == "sidepanel.html"
    assert manifest["background"]["service_worker"] == "background.js"


def test_every_file_the_manifest_and_page_name_exists():
    manifest = json.loads((EXT / "manifest.json").read_text())
    for name in ["background.js", "sidepanel.html", "sidepanel.css", "sidepanel.js", *manifest["icons"].values()]:
        assert (EXT / name).is_file(), name


def test_no_unsafe_page_writes_and_no_llm_calls_in_the_extension():
    for path in EXT.rglob("*"):
        if path.suffix not in {".js", ".html"}:
            continue
        text = path.read_text()
        for banned in ["innerHTML", "outerHTML", "insertAdjacentHTML", "eval(", "document.write", "generativelanguage", "api_key", "apiKey"]:
            assert banned not in text, f"{banned} in {path.name}"


def test_page_has_no_inline_script():
    html = (EXT / "sidepanel.html").read_text()
    assert "<script src=\"sidepanel.js\"></script>" in html
    assert html.count("<script") == 1 and "onclick=" not in html


def test_panel_keeps_a_conversation_and_can_start_a_new_one():
    html = (EXT / "sidepanel.html").read_text()
    js = (EXT / "sidepanel.js").read_text()
    assert 'id="new-chat"' in html
    assert "chat_id: chatId" in js and "crypto.randomUUID()" in js
    assert js.count("chain.replaceChildren()") == 1  # only New chat clears the cards
