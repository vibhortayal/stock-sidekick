import os
import stat

from sidekick import setup_cmd


def answers(*replies):
    queue = list(replies)
    asked = []

    def ask(prompt=""):
        asked.append(prompt)
        return queue.pop(0)

    return ask, asked


async def key_ok(provider, key):
    return None


def run(tmp_path, plain, secret, check=key_ok):
    ask, asked = answers(*plain)
    ask_secret, secret_asked = answers(*secret)
    code = setup_cmd.run_setup(tmp_path / ".env", ask=ask, ask_secret=ask_secret, check_key=check, out=lambda *a: None)
    return code, asked, secret_asked


def test_gemini_setup_writes_model_key_and_contact(tmp_path):
    code, asked, secret_asked = run(tmp_path, ["1", "Ada Lovelace ada@example.com"], ["gem-key-123"])
    text = (tmp_path / ".env").read_text()
    assert code == 0
    assert 'SIDEKICK_MODEL="gemini-flash-latest"' in text and 'GEMINI_API_KEY="gem-key-123"' in text
    assert 'SIDEKICK_SEC_USER_AGENT="Ada Lovelace ada@example.com"' in text
    assert len(secret_asked) == 1 and all("gem-key" not in p for p in asked)


def test_muse_setup_uses_the_muse_key_and_model(tmp_path):
    run(tmp_path, ["2", ""], ["muse-key"])
    text = (tmp_path / ".env").read_text()
    assert 'SIDEKICK_MODEL="muse-spark-1.3"' in text and 'MUSE_API_KEY="muse-key"' in text
    assert "SIDEKICK_SEC_USER_AGENT" not in text


def test_existing_lines_are_kept_and_replaced_lines_are_not_doubled(tmp_path):
    (tmp_path / ".env").write_text('# my notes\nSIDEKICK_MODEL=old\nOTHER=1\n')
    run(tmp_path, ["1", ""], ["k"])
    text = (tmp_path / ".env").read_text()
    assert "# my notes" in text and "OTHER=1" in text
    assert text.count("SIDEKICK_MODEL=") == 1 and "old" not in text


def test_empty_key_keeps_the_key_already_in_the_file(tmp_path):
    (tmp_path / ".env").write_text('GEMINI_API_KEY="keep-me"\n')
    seen = []

    async def check(provider, key):
        seen.append(key)

    run(tmp_path, ["1", ""], [""], check=check)
    assert 'GEMINI_API_KEY="keep-me"' in (tmp_path / ".env").read_text() and seen == ["keep-me"]


def test_quotes_and_line_breaks_in_answers_are_removed(tmp_path):
    run(tmp_path, ["1", 'Ada "x"\nEVIL=1'], ['k"ey'])
    text = (tmp_path / ".env").read_text()
    assert not any(line.startswith("EVIL") for line in text.splitlines())
    assert 'SIDEKICK_SEC_USER_AGENT="Ada xEVIL=1"' in text
    assert 'GEMINI_API_KEY="key"' in text


def test_a_key_the_model_service_refuses_gives_exit_code_1_and_the_reason(tmp_path):
    lines = []

    async def refused(provider, key):
        return "Gemini refused the model list (HTTP 400). Check the API key."

    ask, _ = answers("1", "")
    ask_secret, _ = answers("bad")
    code = setup_cmd.run_setup(tmp_path / ".env", ask=ask, ask_secret=ask_secret, check_key=refused, out=lines.append)
    assert code == 1 and any("HTTP 400" in line for line in lines)


def test_unknown_choice_is_asked_again(tmp_path):
    code, asked, _ = run(tmp_path, ["7", "1", ""], ["k"])
    assert code == 0 and len(asked) == 3


def test_env_file_is_private_to_the_user(tmp_path):
    run(tmp_path, ["1", ""], ["k"])
    if os.name == "posix":
        assert stat.S_IMODE((tmp_path / ".env").stat().st_mode) == 0o600


def test_enter_keeps_a_saved_sec_contact_and_the_question_says_so(tmp_path):
    (tmp_path / ".env").write_text('SIDEKICK_SEC_USER_AGENT="Ada ada@example.com"\n')
    code, asked, _ = run(tmp_path, ["1", ""], ["k"])
    assert 'SIDEKICK_SEC_USER_AGENT="Ada ada@example.com"' in (tmp_path / ".env").read_text()
    assert "Enter to keep" in asked[-1] and "will not work" not in asked[-1]


def test_next_steps_give_the_exact_python_of_this_project(tmp_path):
    lines = []
    ask, _ = answers("1", "")
    ask_secret, _ = answers("k")
    setup_cmd.run_setup(tmp_path / ".env", ask=ask, ask_secret=ask_secret, check_key=key_ok, out=lines.append)
    python = ".venv\\Scripts\\python" if os.name == "nt" else ".venv/bin/python"
    assert any(f"{python} -m sidekick serve" in line for line in lines)
