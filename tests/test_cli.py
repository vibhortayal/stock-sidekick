import json

import pytest

from sidekick import __main__ as cli
from sidekick import llm
from sidekick.llm import LLMReply


def test_tool_command_prints_the_result_and_exits_0(fake_http, capsys):
    fake_http({"finance/chart/NVDA": "yahoo_nvda.json"})
    code = cli.main(["tool", "get_price_history", '{"ticker": "NVDA"}'])
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["ok"] is True and out["data"]["ticker"] == "NVDA"


def test_tool_command_with_a_tool_error_exits_1(capsys):
    code = cli.main(["tool", "get_price_history", '{"ticker": "NVDA", "days": 0}'])
    assert code == 1 and "days must be between 1 and 365" in capsys.readouterr().out


def test_tool_command_with_bad_json_shows_the_expected_form(capsys):
    code = cli.main(["tool", "get_price_history", "ticker=NVDA"])
    assert code == 1
    assert """'{"ticker": "NVDA"}'""" in capsys.readouterr().err


def test_tools_command_lists_each_tool(capsys):
    assert cli.main(["tools"]) == 0
    out = capsys.readouterr().out
    for name in ["get_price_history", "get_stock_news", "get_recent_filings", "compute_indicators", "rank_sectors", "set_price_alert"]:
        assert name in out


def test_ask_prints_the_chain_and_writes_a_log(monkeypatch, tmp_path, capsys):
    class OneShot:
        model = "scripted"

        async def complete(self, system, messages, tools):
            return LLMReply("The answer is 42.", [], {"role": "model", "parts": []})

    async def make():
        return OneShot()

    monkeypatch.setattr(llm, "make_llm", make)
    monkeypatch.setenv("SIDEKICK_LOG_DIR", str(tmp_path))
    assert cli.main(["ask", "What is the answer?"]) == 0
    out = capsys.readouterr().out
    assert "The answer is 42." in out and "Log:" in out
    assert len(list(tmp_path.glob("*.md"))) == 1


def test_ask_with_no_key_explains_the_setup(monkeypatch, tmp_path, capsys):
    async def missing():
        return None

    monkeypatch.setattr(llm, "_keychain", missing)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("SIDEKICK_FAKE_LLM", raising=False)
    monkeypatch.setenv("SIDEKICK_LOG_DIR", str(tmp_path))
    assert cli.main(["ask", "q"]) == 1
    assert "No Gemini API key was found" in capsys.readouterr().out


async def test_make_llm_needs_a_model_name(monkeypatch):
    from sidekick.errors import ToolError

    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.delenv("SIDEKICK_MODEL", raising=False)
    monkeypatch.delenv("SIDEKICK_FAKE_LLM", raising=False)

    async def missing():
        return None

    monkeypatch.setattr(llm, "_keychain", missing)
    with pytest.raises(ToolError) as e:
        await llm.make_llm()
    assert "SIDEKICK_MODEL" in str(e.value) and "python -m sidekick models" in str(e.value)


def test_models_command_lists_the_models_of_the_set_provider(monkeypatch, capsys):
    seen = []

    async def key(provider="gemini"):
        seen.append(provider)
        return "k"

    async def models(api_key, *, provider="gemini", client=None):
        seen.append(provider)
        return ["muse-spark-1.3"]

    monkeypatch.setenv("SIDEKICK_MODEL", "muse-spark-1.3")
    monkeypatch.setattr(llm, "load_key", key)
    monkeypatch.setattr(llm, "list_models", models)
    assert cli.main(["models"]) == 0
    assert seen == ["muse", "muse"] and "muse-spark-1.3" in capsys.readouterr().out


def test_sources_checks_only_the_sources_the_tools_use(monkeypatch, capsys):
    from sidekick.tools import registry

    async def ok(name, args):
        return {"ok": True, "data": {}}

    async def no_network(*a, **k):
        raise AssertionError("no other network call")

    monkeypatch.setattr(registry, "call_tool", ok)
    monkeypatch.setattr(cli.http, "get_json", no_network)
    assert cli.main(["sources"]) == 0
    out = capsys.readouterr().out
    assert out.count("OK") == 3 and "Cboe" not in out
