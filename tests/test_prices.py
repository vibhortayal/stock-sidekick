import pytest

from sidekick import http
from sidekick.errors import ToolError
from sidekick.tools.prices import fetch_closes
from sidekick.tools.registry import call_tool

KEYS = {"date", "open", "high", "low", "close", "volume"}


async def test_rows_are_oldest_first_with_six_keys(fake_http):
    calls = fake_http({"finance/chart/NVDA": "yahoo_nvda.json"})
    result = await call_tool("get_price_history", {"ticker": "nvda", "days": 30})
    assert result["ok"] is True
    rows = result["data"]["rows"]
    assert 15 <= len(rows) <= 60
    assert all(set(r) == KEYS for r in rows)
    dates = [r["date"] for r in rows]
    assert dates == sorted(dates)
    assert result["data"]["ticker"] == "NVDA" and result["data"]["currency"] == "USD"
    assert calls[0]["url"].endswith("/chart/NVDA")


async def test_fewer_days_gives_fewer_rows(fake_http):
    fake_http({"finance/chart/NVDA": "yahoo_nvda.json"})
    week = await call_tool("get_price_history", {"ticker": "NVDA", "days": 7})
    assert 3 <= len(week["data"]["rows"]) <= 6


async def test_source_down_is_a_clear_error(fake_http):
    fake_http({"finance/chart": None})
    result = await call_tool("get_price_history", {"ticker": "NVDA"})
    assert result["ok"] is False
    assert "Source did not answer" in result["error"]


async def test_html_in_place_of_json_is_a_clear_error(fake_http):
    fake_http({"example.test": "not_json.html"})
    with pytest.raises(ToolError) as e:
        await http.get_json("https://example.test/data")
    assert "not data" in str(e.value)


async def test_fetch_closes_gives_date_and_close(fake_http):
    fake_http({"finance/chart/NVDA": "yahoo_nvda.json"})
    closes = await fetch_closes("NVDA", 30)
    assert all(len(d) == 10 and isinstance(c, float) for d, c in closes)
