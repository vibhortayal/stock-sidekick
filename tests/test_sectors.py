import asyncio

from sidekick.errors import ToolError
from sidekick.tools import sectors
from sidekick.tools.registry import call_tool


def fake_closes(returns: dict, fail: set = frozenset()):
    state = {"now": 0, "peak": 0}

    async def fetch_closes(ticker, days):
        state["now"] += 1
        state["peak"] = max(state["peak"], state["now"])
        await asyncio.sleep(0.01)
        state["now"] -= 1
        if ticker in fail:
            raise ToolError("Source did not answer.")
        return [("2026-11-18", 100.0), ("2026-12-18", 100.0 + returns.get(ticker, 0.0))]

    return fetch_closes, state


async def test_sectors_are_ranked_highest_return_first(monkeypatch):
    fetch, _ = fake_closes({"XLE": 7.5, "XLK": 3.0, "XLU": -2.0})
    monkeypatch.setattr(sectors, "fetch_closes", fetch)
    data = (await call_tool("rank_sectors", {"days": 30}))["data"]
    assert [r["etf"] for r in data["ranked"][:2]] == ["XLE", "XLK"]
    assert data["ranked"][0] == {"rank": 1, "sector": "Energy", "etf": "XLE", "return_pct": 7.5}
    assert data["ranked"][-1]["etf"] == "XLU" and data["ranked"][-1]["rank"] == 11
    assert data["missing"] == []


async def test_the_eleven_fetches_overlap(monkeypatch):
    fetch, state = fake_closes({})
    monkeypatch.setattr(sectors, "fetch_closes", fetch)
    await call_tool("rank_sectors", {})
    assert state["peak"] > 1


async def test_one_failed_etf_is_listed_as_missing(monkeypatch):
    fetch, _ = fake_closes({}, fail={"XLC"})
    monkeypatch.setattr(sectors, "fetch_closes", fetch)
    data = (await call_tool("rank_sectors", {}))["data"]
    assert len(data["ranked"]) == 10
    assert data["missing"] == ["XLC"]


async def test_all_failed_is_an_error(monkeypatch):
    fetch, _ = fake_closes({}, fail=set(sectors.SECTORS))
    monkeypatch.setattr(sectors, "fetch_closes", fetch)
    result = await call_tool("rank_sectors", {})
    assert result["ok"] is False
