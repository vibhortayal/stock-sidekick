import json

import pytest

from sidekick.tools import alerts
from sidekick.tools.registry import call_tool


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("SIDEKICK_DATA_DIR", str(tmp_path))
    price = {"NVDA": 131.2}

    async def fetch_closes(ticker, days):
        return [("2026-12-17", 1.0), ("2026-12-18", price[ticker])]

    monkeypatch.setattr(alerts, "fetch_closes", fetch_closes)
    return tmp_path, price


async def test_set_alert_saves_one_waiting_alert(store):
    path, _ = store
    result = await call_tool("set_price_alert", {"ticker": "nvda", "level": 140, "direction": "above"})
    assert result["ok"] is True
    assert result["data"] == {"id": 1, "ticker": "NVDA", "level": 140.0, "direction": "above", "price_now": 131.2, "status": "waiting"}
    saved = json.loads((path / "alerts.json").read_text())
    assert [a["status"] for a in saved] == ["waiting"]


async def test_condition_already_true_is_refused_with_a_hint(store):
    result = await call_tool("set_price_alert", {"ticker": "NVDA", "level": 100, "direction": "above"})
    assert result["ok"] is False
    assert result["error"] == "NVDA is already above 100. Pick a level on the other side of the current price 131.2."


async def test_alert_fires_once_when_the_price_crosses(store):
    _, price = store
    await call_tool("set_price_alert", {"ticker": "NVDA", "level": 140, "direction": "above"})
    assert await alerts.check_alerts() == []
    price["NVDA"] = 140.35
    fired = await alerts.check_alerts()
    assert len(fired) == 1 and fired[0]["status"] == "fired" and fired[0]["price"] == 140.35 and fired[0]["fired_at"]
    assert await alerts.check_alerts() == []


async def test_below_alert(store):
    _, price = store
    await call_tool("set_price_alert", {"ticker": "NVDA", "level": 120, "direction": "below"})
    price["NVDA"] = 119.0
    assert len(await alerts.check_alerts()) == 1


async def test_take_fired_hands_out_each_alert_once(store):
    _, price = store
    await call_tool("set_price_alert", {"ticker": "NVDA", "level": 140, "direction": "above"})
    price["NVDA"] = 141.0
    await alerts.check_alerts()
    assert len(alerts.take_fired()) == 1
    assert alerts.take_fired() == []


async def test_price_source_failure_keeps_the_alert_waiting(store, monkeypatch):
    await call_tool("set_price_alert", {"ticker": "NVDA", "level": 140, "direction": "above"})

    async def broken(ticker, days):
        raise RuntimeError("down")

    monkeypatch.setattr(alerts, "fetch_closes", broken)
    assert await alerts.check_alerts() == []
    assert alerts.load()[0]["status"] == "waiting"


async def test_twenty_first_alert_is_refused(store):
    for i in range(20):
        assert (await call_tool("set_price_alert", {"ticker": "NVDA", "level": 200 + i, "direction": "above"}))["ok"]
    result = await call_tool("set_price_alert", {"ticker": "NVDA", "level": 300, "direction": "above"})
    assert result["ok"] is False and "20 alerts" in result["error"]


async def test_level_must_be_more_than_zero(store):
    result = await call_tool("set_price_alert", {"ticker": "NVDA", "level": 0, "direction": "above"})
    assert "level must be more than 0" in result["error"]


async def test_direction_must_be_above_or_below(store):
    result = await call_tool("set_price_alert", {"ticker": "NVDA", "level": 5, "direction": "sideways"})
    assert "direction must be one of: above, below" in result["error"]


async def test_damaged_store_file_is_an_error_not_a_crash(store):
    path, _ = store
    (path / "alerts.json").write_text("{not json")
    result = await call_tool("set_price_alert", {"ticker": "NVDA", "level": 140, "direction": "above"})
    assert result["ok"] is False and "alerts.json" in result["error"]
