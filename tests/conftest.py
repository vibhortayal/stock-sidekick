from pathlib import Path

import pytest

from sidekick import http
from sidekick.errors import ToolError

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fake_http(monkeypatch):
    """fake_http({"part of url": "fixture file" | None}). None means the source is down. Other URLs fail the test."""

    def install(mapping: dict):
        calls = []

        async def get_text(url, *, params=None, headers=None, timeout=15.0):
            calls.append({"url": url, "params": params, "headers": headers})
            for key, name in mapping.items():
                if key in url:
                    if name is None:
                        raise ToolError("Source did not answer.")
                    return (FIXTURES / name).read_text()
            raise AssertionError(f"Unexpected network call in a test: {url}")

        monkeypatch.setattr(http, "get_text", get_text)
        return calls

    return install


@pytest.fixture(autouse=True)
def no_developer_settings(monkeypatch):
    """Tests must not see the developer's own .env, keys or model."""
    import sidekick.__main__ as cli

    monkeypatch.setattr(cli, "load_env_file", lambda *args, **kwargs: [])
    for name in ("SIDEKICK_MODEL", "GEMINI_API_KEY", "MUSE_API_KEY", "SIDEKICK_FAKE_LLM"):
        monkeypatch.delenv(name, raising=False)
