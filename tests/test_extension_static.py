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
    for name in ["background.js", "sidepanel.html", "sidepanel.css", "sidepanel.js", "logic.js", *manifest["icons"].values()]:
        assert (EXT / name).is_file(), name


def test_no_unsafe_page_writes_and_no_llm_calls_in_the_extension():
    for path in EXT.rglob("*"):
        if path.suffix not in {".js", ".html"}:
            continue
        text = path.read_text()
        for banned in ["innerHTML", "outerHTML", "insertAdjacentHTML", "eval(", "document.write", "generativelanguage", "api_key", "apiKey"]:
            assert banned not in text, f"{banned} in {path.name}"


def test_page_has_no_inline_script_and_loads_the_logic_first():
    html = (EXT / "sidepanel.html").read_text()
    assert html.count("<script") == 2 and "onclick=" not in html
    assert html.index('<script src="logic.js"></script>') < html.index('<script src="sidepanel.js"></script>')


def test_panel_keeps_a_conversation_and_can_start_a_new_one():
    html = (EXT / "sidepanel.html").read_text()
    js = (EXT / "sidepanel.js").read_text()
    assert 'id="new-chat"' in html
    assert "chat_id: chatId" in js and "crypto.randomUUID()" in js
    assert "localStorage" in js  # the chat comes back when the panel opens again


def test_panel_has_a_steps_switch_stop_and_a_composer_at_the_bottom():
    html = (EXT / "sidepanel.html").read_text()
    js = (EXT / "sidepanel.js").read_text()
    assert 'id="steps"' in html and 'role="switch"' in html
    assert 'id="stop"' in html and "AbortController" in js
    assert html.index('id="chat"') < html.index('id="ask-form"')


def test_enter_sends_but_not_while_composing_with_an_input_method():
    js = (EXT / "sidepanel.js").read_text()
    assert "isComposing" in js and "keyCode === 229" in js and "shiftKey" in js


def test_logic_unit_tests_pass_in_node():
    import shutil
    import subprocess

    node = shutil.which("node")
    if node is None:
        import pytest

        pytest.skip("Node is not installed")
    tests = sorted(str(p) for p in (EXT.parent / "tests" / "js").glob("*.test.js"))
    result = subprocess.run([node, "--test", *tests], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout[-2000:]


def test_a_finished_answer_is_shown_from_its_question():
    js = (EXT / "sidepanel.js").read_text()
    assert "showFromStart" in js and "offsetTop" in js


def test_long_commands_wrap_instead_of_scrolling_sideways():
    css = (EXT / "sidepanel.css").read_text()
    assert "overflow-x: hidden" in css and ".command code" in css


def test_header_moves_the_status_to_its_own_row_on_a_narrow_panel():
    css = (EXT / "sidepanel.css").read_text()
    assert "@media (max-width: 420px)" in css and "flex-wrap: wrap" in css
