"""Price alerts. The agent sets them; the server checks them each minute; the extension shows the fired ones."""

import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from sidekick.errors import ToolError
from sidekick.tools.prices import fetch_closes
from sidekick.tools.registry import normalize_ticker, tool

MAX_WAITING = 20
_lock = asyncio.Lock()


def _path() -> Path:
    return Path(os.environ.get("SIDEKICK_DATA_DIR") or Path.home() / ".stock-sidekick") / "alerts.json"


def load() -> list[dict]:
    path = _path()
    if not path.exists():
        return []
    try:
        alerts = json.loads(path.read_text())
        if not isinstance(alerts, list):
            raise ValueError
        return alerts
    except ValueError:
        raise ToolError(f"The alert file {path} is damaged.", "Delete alerts.json and set the alerts again.") from None


def save(alerts: list[dict]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(alerts, indent=1))
    os.replace(temp, path)


def _crossed(direction: str, price: float, level: float) -> bool:
    return price >= level if direction == "above" else price <= level


async def _price(ticker: str) -> float:
    return (await fetch_closes(ticker, 5))[-1][1]


@tool(
    "set_price_alert",
    "Set an alert that fires when a stock's price goes above or below a level. "
    "The price is checked each minute while the server runs, and the user gets a browser notification.",
    {
        "type": "object",
        "properties": {
            "ticker": {"type": "string", "description": 'Exchange symbol, for example "NVDA".'},
            "level": {"type": "number", "exclusiveMinimum": 0, "description": "The price level."},
            "direction": {"type": "string", "enum": ["above", "below"], "description": "Fire when the price is above or below the level."},
        },
        "required": ["ticker", "level", "direction"],
    },
)
async def set_price_alert(ticker: str, level: float, direction: str) -> dict:
    ticker, level = normalize_ticker(ticker), float(level)
    price = await _price(ticker)
    if _crossed(direction, price, level):
        raise ToolError(f"{ticker} is already {direction} {level:g}.",
                        f"Pick a level on the other side of the current price {price:g}.")
    async with _lock:
        alerts = load()
        if sum(a["status"] == "waiting" for a in alerts) >= MAX_WAITING:
            raise ToolError(f"There are already {MAX_WAITING} alerts that wait.", "Remove one from alerts.json first.")
        alert = {"id": max((a["id"] for a in alerts), default=0) + 1, "ticker": ticker, "level": level,
                 "direction": direction, "price_now": price, "status": "waiting"}
        save(alerts + [alert])
    return alert


async def check_alerts() -> list[dict]:
    """Check each waiting alert once. Return the alerts that fired in this check."""
    async with _lock:
        alerts = load()
        tickers = sorted({a["ticker"] for a in alerts if a["status"] == "waiting"})
        prices = dict(zip(tickers, await asyncio.gather(*(_price(t) for t in tickers), return_exceptions=True)))
        fired = []
        for alert in alerts:
            price = prices.get(alert["ticker"])
            if alert["status"] != "waiting" or not isinstance(price, float):
                continue
            if _crossed(alert["direction"], price, alert["level"]):
                alert.update(status="fired", price=price, fired_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                             handed_out=False)
                fired.append(dict(alert))
        if fired:
            save(alerts)
    return fired


def take_fired() -> list[dict]:
    """Fired alerts that were not handed out before. Each alert is handed out once."""
    alerts = load()
    fresh = [a for a in alerts if a["status"] == "fired" and not a.get("handed_out")]
    if fresh:
        for a in fresh:
            a["handed_out"] = True
        save(alerts)
    return [{k: v for k, v in a.items() if k != "handed_out"} for a in fresh]
