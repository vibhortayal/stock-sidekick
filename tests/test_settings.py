import os

from sidekick.settings import load_env_file


def test_env_file_sets_values_and_keeps_existing_ones(tmp_path, monkeypatch):
    monkeypatch.setenv("SIDEKICK_MODEL", "from-shell")
    monkeypatch.delenv("SIDEKICK_SEC_USER_AGENT", raising=False)
    monkeypatch.delenv("SIDEKICK_TEST_PLAIN", raising=False)
    env = tmp_path / ".env"
    env.write_text('# a comment\n\nSIDEKICK_SEC_USER_AGENT="Test Person test@example.com"\nSIDEKICK_MODEL=from-file\nSIDEKICK_TEST_PLAIN = plain value \nnot a setting line\n')
    assert load_env_file(env) == ["SIDEKICK_SEC_USER_AGENT", "SIDEKICK_TEST_PLAIN"]
    assert os.environ["SIDEKICK_SEC_USER_AGENT"] == "Test Person test@example.com"
    assert os.environ["SIDEKICK_MODEL"] == "from-shell"
    assert os.environ["SIDEKICK_TEST_PLAIN"] == "plain value"
    monkeypatch.delenv("SIDEKICK_SEC_USER_AGENT")
    monkeypatch.delenv("SIDEKICK_TEST_PLAIN")


def test_missing_env_file_is_not_an_error(tmp_path):
    assert load_env_file(tmp_path / ".env") == []


def test_main_reads_the_env_file_in_the_current_folder(tmp_path, monkeypatch, capsys):
    from sidekick import __main__ as cli
    from sidekick import settings

    monkeypatch.setattr(cli, "load_env_file", settings.load_env_file)  # the real reader, on a .env in tmp_path
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SIDEKICK_TEST_FROM_MAIN", raising=False)
    (tmp_path / ".env").write_text("SIDEKICK_TEST_FROM_MAIN=yes\n")
    cli.main(["tools"])
    assert os.environ.pop("SIDEKICK_TEST_FROM_MAIN") == "yes"
