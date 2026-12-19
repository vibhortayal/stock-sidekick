import pytest

from sidekick.errors import ToolError
from sidekick.tools import registry
from sidekick.tools.registry import call_tool, normalize_ticker


def test_normalize_ticker_upper_cases():
    assert normalize_ticker(" nvda ") == "NVDA"


def test_normalize_ticker_changes_dot_to_dash():
    assert normalize_ticker("BRK.B") == "BRK-B"


@pytest.mark.parametrize("raw", ["NVIDIA CORP", "NVDA; DROP", "", "../etc", "NVDA?x=1", "TOOLONGTICKER"])
def test_normalize_ticker_refuses_bad_forms(raw):
    with pytest.raises(ToolError) as e:
        normalize_ticker(raw)
    assert "Use the exchange symbol" in str(e.value)


async def test_unknown_tool_names_the_known_tools():
    result = await call_tool("nope", {})
    assert result["ok"] is False
    assert "get_price_history" in result["error"]


async def test_out_of_range_argument_is_refused():
    result = await call_tool("get_price_history", {"ticker": "NVDA", "days": 0})
    assert result["ok"] is False
    assert "days must be between 1 and 365" in result["error"]


async def test_unknown_argument_is_refused():
    result = await call_tool("get_price_history", {"ticker": "NVDA", "x": 1})
    assert result["ok"] is False
    assert 'Unknown argument "x"' in result["error"]


async def test_missing_required_argument_is_refused():
    result = await call_tool("get_price_history", {})
    assert result["ok"] is False
    assert 'Missing argument "ticker"' in result["error"]


async def test_wrong_type_is_refused():
    result = await call_tool("get_price_history", {"ticker": 5})
    assert result["ok"] is False
    assert "ticker must be a string" in result["error"]


async def test_whole_number_float_is_accepted_as_integer(fake_http):
    fake_http({"finance/chart/NVDA": "yahoo_nvda.json"})
    result = await call_tool("get_price_history", {"ticker": "NVDA", "days": 30.0})
    assert result["ok"] is True


async def test_a_crash_inside_a_tool_becomes_an_error_result():
    @registry.tool("boom_for_test", "Always fails.", {"type": "object", "properties": {}})
    async def boom():
        raise RuntimeError("secret detail")

    try:
        result = await call_tool("boom_for_test", {})
    finally:
        del registry.TOOLS["boom_for_test"]
    assert result == {"ok": False, "error": "The tool boom_for_test failed (RuntimeError). Try again or use another tool."}


def test_every_tool_has_name_description_and_schema():
    for tool in registry.TOOLS.values():
        assert tool.name and len(tool.description) > 20
        assert tool.parameters["type"] == "object"


def test_blocking_runs_a_tool_without_async(fake_http):
    fake_http({"finance/chart/NVDA": "yahoo_nvda.json"})
    assert registry.blocking("get_price_history", ticker="NVDA")["ok"] is True
