"""Rank the 11 US sectors by the return of their sector ETFs."""

import asyncio

from sidekick.errors import ToolError
from sidekick.tools.prices import fetch_closes
from sidekick.tools.registry import tool

SECTORS = {
    "XLK": "Technology", "XLF": "Financials", "XLV": "Health Care", "XLY": "Consumer Discretionary",
    "XLP": "Consumer Staples", "XLE": "Energy", "XLI": "Industrials", "XLB": "Materials",
    "XLU": "Utilities", "XLRE": "Real Estate", "XLC": "Communication Services",
}


@tool(
    "rank_sectors",
    "Rank the 11 US stock market sectors by the price return of their sector ETFs over a period, best first. "
    "Use it for questions about which sectors lead or lag.",
    {
        "type": "object",
        "properties": {"days": {"type": "integer", "minimum": 5, "maximum": 365, "description": "Calendar days. Default 30."}},
    },
)
async def rank_sectors(days: int = 30) -> dict:
    etfs = list(SECTORS)
    results = await asyncio.gather(*(fetch_closes(etf, days) for etf in etfs), return_exceptions=True)
    rows, missing = [], []
    for etf, closes in zip(etfs, results):
        if isinstance(closes, BaseException) or len(closes) < 2:
            missing.append(etf)
            continue
        rows.append({"sector": SECTORS[etf], "etf": etf, "return_pct": round((closes[-1][1] / closes[0][1] - 1) * 100, 2)})
    if not rows:
        raise ToolError("The price source did not answer for any sector ETF.", "Try again later.")
    rows.sort(key=lambda r: r["return_pct"], reverse=True)
    ranked = [{"rank": i, **row} for i, row in enumerate(rows, 1)]
    return {"days": days, "ranked": ranked, "missing": missing}
