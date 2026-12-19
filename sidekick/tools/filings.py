"""Recent SEC filings for a company, from SEC EDGAR (free, no key; a contact header is required)."""

import os

from sidekick import http
from sidekick.errors import ToolError
from sidekick.tools.registry import normalize_ticker, tool

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{document}"
DEFAULT_FORMS = ["10-K", "10-Q", "8-K"]
_ciks: dict[str, tuple[int, str]] = {}


def _headers() -> dict:
    contact = os.environ.get("SIDEKICK_SEC_USER_AGENT", "").strip()
    if not contact:
        raise ToolError("SEC needs a contact header.", 'Set SIDEKICK_SEC_USER_AGENT to "Your Name your@email".')
    return {"User-Agent": contact}


async def _company(ticker: str, headers: dict) -> tuple[int, str]:
    if not _ciks:
        listing = await http.get_json(TICKERS_URL, headers=headers)
        for row in listing.values():
            _ciks[str(row["ticker"]).upper()] = (int(row["cik_str"]), str(row["title"]))
    if ticker not in _ciks:
        raise ToolError(f'The SEC has no company with the ticker "{ticker}".', 'Use the exchange symbol, for example "NVDA".')
    return _ciks[ticker]


@tool(
    "get_recent_filings",
    "Recent SEC filings of one US company: date, form type, title, link, newest first. "
    "Default forms: 10-K (annual report), 10-Q (quarterly report), 8-K (important event). Form 4 is insider trades.",
    {
        "type": "object",
        "properties": {
            "ticker": {"type": "string", "description": 'Exchange symbol, for example "NVDA".'},
            "forms": {"type": "array", "minItems": 1, "maxItems": 10, "items": {"type": "string"},
                      "description": 'Form types to keep, for example ["8-K"]. Default: 10-K, 10-Q, 8-K.'},
            "limit": {"type": "integer", "minimum": 1, "maximum": 20, "description": "Most filings to return. Default 10."},
        },
        "required": ["ticker"],
    },
)
async def get_recent_filings(ticker: str, forms: list[str] | None = None, limit: int = 10) -> dict:
    ticker = normalize_ticker(ticker)
    headers = _headers()
    cik, company = await _company(ticker, headers)
    body = await http.get_json(SUBMISSIONS_URL.format(cik=cik), headers=headers)
    wanted = {f.upper() for f in (forms or DEFAULT_FORMS)}
    try:
        recent = body["filings"]["recent"]
        items = []
        for i, form in enumerate(recent["form"]):
            if form.upper() not in wanted:
                continue
            title = recent["primaryDocDescription"][i] or form
            if recent.get("items") and recent["items"][i]:
                title += f" (items {recent['items'][i]})"
            items.append({
                "date": recent["filingDate"][i], "form": form, "title": title[:200],
                "link": ARCHIVE_URL.format(cik=cik, accession=recent["accessionNumber"][i].replace("-", ""),
                                           document=recent["primaryDocument"][i]),
            })
            if len(items) == limit:
                break
    except (KeyError, IndexError, TypeError, AttributeError):
        raise ToolError("The SEC sent data in a form this tool does not know.", "Try again later.") from None
    return {"ticker": ticker, "company": company, "items": items}
