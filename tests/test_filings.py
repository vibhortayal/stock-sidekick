import pytest

from sidekick.tools import filings
from sidekick.tools.registry import call_tool

SEC = {"company_tickers.json": "sec_tickers.json", "submissions/CIK0001045810": "sec_submissions_nvda.json"}


@pytest.fixture(autouse=True)
def contact(monkeypatch):
    monkeypatch.setenv("SIDEKICK_SEC_USER_AGENT", "Test Person test@example.com")
    filings._ciks.clear()


async def test_default_forms_are_10k_10q_8k(fake_http):
    calls = fake_http(SEC)
    result = await call_tool("get_recent_filings", {"ticker": "NVDA"})
    assert result["ok"] is True
    data = result["data"]
    assert data["company"] == "NVIDIA CORP"
    assert {i["form"] for i in data["items"]} == {"8-K", "10-Q"}
    assert len(data["items"]) == 5
    assert all(set(i) == {"date", "form", "title", "link"} for i in data["items"])
    assert all(c["headers"] == {"User-Agent": "Test Person test@example.com"} for c in calls)


async def test_limit_and_form_filter(fake_http):
    fake_http(SEC)
    data = (await call_tool("get_recent_filings", {"ticker": "nvda", "forms": ["4"], "limit": 3}))["data"]
    assert len(data["items"]) == 3 and {i["form"] for i in data["items"]} == {"4"}


async def test_link_has_no_dashes_in_the_accession_part(fake_http):
    fake_http(SEC)
    link = (await call_tool("get_recent_filings", {"ticker": "NVDA"}))["data"]["items"][0]["link"]
    assert link.startswith("https://www.sec.gov/Archives/edgar/data/1045810/")
    assert "-" not in link.split("/")[7]


async def test_ticker_not_at_the_sec_gives_a_hint(fake_http):
    fake_http(SEC)
    result = await call_tool("get_recent_filings", {"ticker": "ZZZZ"})
    assert result["ok"] is False and "Use the exchange symbol" in result["error"]


async def test_missing_contact_header_is_explained(fake_http, monkeypatch):
    monkeypatch.delenv("SIDEKICK_SEC_USER_AGENT")
    fake_http(SEC)
    result = await call_tool("get_recent_filings", {"ticker": "NVDA"})
    assert result["ok"] is False
    assert "SEC needs a contact header" in result["error"] and "SIDEKICK_SEC_USER_AGENT" in result["error"]


async def test_ticker_list_is_read_once(fake_http):
    calls = fake_http(SEC)
    await call_tool("get_recent_filings", {"ticker": "NVDA"})
    await call_tool("get_recent_filings", {"ticker": "NVDA"})
    assert sum("company_tickers" in c["url"] for c in calls) == 1
