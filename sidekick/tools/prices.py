"""Daily price history from the Yahoo chart endpoint."""

from datetime import date, datetime, timedelta, timezone

from sidekick import http
from sidekick.errors import ToolError
from sidekick.http import HttpStatusError
from sidekick.tools.registry import normalize_ticker, tool

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
MAX_ROWS = 60


def _range(days: int) -> str:
    return "1mo" if days <= 30 else "3mo" if days <= 90 else "6mo" if days <= 180 else "1y"


async def _fetch(ticker: str, days: int) -> tuple[str, list[dict]]:
    ticker = normalize_ticker(ticker)
    try:
        body = await http.get_json(URL.format(ticker=ticker), params={"range": _range(days), "interval": "1d"})
    except HttpStatusError as e:
        if e.status == 404:
            raise ToolError(f'No price data for "{ticker}".', 'Use the exchange symbol, for example "NVDA".') from None
        raise
    try:
        result = body["chart"]["result"][0]
        offset = timezone(timedelta(seconds=result["meta"].get("gmtoffset", 0)))
        quote = result["indicators"]["quote"][0]
        rows = []
        for i, stamp in enumerate(result.get("timestamp") or []):
            if quote["close"][i] is None:
                continue
            rows.append({
                "date": datetime.fromtimestamp(stamp, offset).date().isoformat(),
                "open": round(quote["open"][i], 2), "high": round(quote["high"][i], 2),
                "low": round(quote["low"][i], 2), "close": round(quote["close"][i], 2),
                "volume": int(quote["volume"][i] or 0),
            })
        currency = result["meta"].get("currency", "")
    except (KeyError, IndexError, TypeError):
        raise ToolError(f'The price source sent no usable data for "{ticker}".', "Try again later.") from None
    if not rows:
        raise ToolError(f'No price data for "{ticker}".', 'Use the exchange symbol, for example "NVDA".')
    first = (date.fromisoformat(rows[-1]["date"]) - timedelta(days=days)).isoformat()
    return currency, [r for r in rows if r["date"] >= first]


async def fetch_closes(ticker: str, days: int) -> list[tuple[str, float]]:
    """All daily closes for the period, oldest first. For other tools; no row cap."""
    _, rows = await _fetch(ticker, days)
    return [(r["date"], float(r["close"])) for r in rows]


@tool(
    "get_price_history",
    "Daily prices (open, high, low, close, volume) for one stock or ETF, oldest first. "
    "Use it for any question about a price or a price move on a date. At most the newest 60 trading days come back.",
    {
        "type": "object",
        "properties": {
            "ticker": {"type": "string", "description": 'Exchange symbol, for example "NVDA".'},
            "days": {"type": "integer", "minimum": 1, "maximum": 365, "description": "Calendar days back from the newest price. Default 30."},
        },
        "required": ["ticker"],
    },
)
async def get_price_history(ticker: str, days: int = 30) -> dict:
    currency, rows = await _fetch(ticker, days)
    return {"ticker": normalize_ticker(ticker), "currency": currency, "rows": rows[-MAX_ROWS:]}
