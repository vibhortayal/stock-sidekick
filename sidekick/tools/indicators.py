"""Technical indicators. The math is in plain functions, calculated in code and never by the LLM."""

from sidekick.tools.prices import fetch_closes
from sidekick.tools.registry import normalize_ticker, tool

NAMES = ["sma20", "sma50", "rsi14", "macd"]
NEEDS = {"sma20": 20, "sma50": 50, "rsi14": 15, "macd": 34}


def sma(values: list[float], n: int) -> float | None:
    """Simple moving average of the last n values."""
    if len(values) < n:
        return None
    return round(sum(values[-n:]) / n, 2)


def rsi(values: list[float], n: int = 14) -> float | None:
    """Relative Strength Index with Wilder smoothing. Needs n + 1 values."""
    if len(values) < n + 1:
        return None
    changes = [b - a for a, b in zip(values, values[1:])]
    gain = sum(c for c in changes[:n] if c > 0) / n
    loss = sum(-c for c in changes[:n] if c < 0) / n
    for c in changes[n:]:
        gain = (gain * (n - 1) + max(c, 0.0)) / n
        loss = (loss * (n - 1) + max(-c, 0.0)) / n
    if loss == 0:
        return 100.0 if gain > 0 else 50.0
    return round(100 - 100 / (1 + gain / loss), 2)


def _ema(values: list[float], n: int) -> list[float]:
    """Exponential moving average, seeded with the simple average of the first n values."""
    k = 2 / (n + 1)
    out = [sum(values[:n]) / n]
    for v in values[n:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def macd(values: list[float]) -> dict | None:
    """MACD (12, 26) with a 9-period signal line. Needs 34 values."""
    if len(values) < 34:
        return None
    fast, slow = _ema(values, 12), _ema(values, 26)
    line = [f - s for f, s in zip(fast[14:], slow)]
    signal = _ema(line, 9)[-1]
    return {"macd": round(line[-1], 2), "signal": round(signal, 2), "hist": round(line[-1] - signal, 2)}


@tool(
    "compute_indicators",
    "Technical indicators for one stock, calculated from daily closes: sma20 and sma50 (moving averages), "
    "rsi14 (0 to 100), macd (line, signal, histogram). Use it; do not calculate an indicator yourself.",
    {
        "type": "object",
        "properties": {
            "ticker": {"type": "string", "description": 'Exchange symbol, for example "NVDA".'},
            "indicators": {"type": "array", "minItems": 1, "maxItems": 4, "items": {"type": "string", "enum": NAMES},
                           "description": "Which indicators to calculate."},
        },
        "required": ["ticker", "indicators"],
    },
)
async def compute_indicators(ticker: str, indicators: list[str]) -> dict:
    rows = await fetch_closes(ticker, 250)
    closes = [c for _, c in rows]
    functions = {"sma20": lambda: sma(closes, 20), "sma50": lambda: sma(closes, 50),
                 "rsi14": lambda: rsi(closes, 14), "macd": lambda: macd(closes)}
    values, notes = {}, []
    for name in dict.fromkeys(indicators):
        values[name] = functions[name]()
        if values[name] is None:
            notes.append(f"{name} needs {NEEDS[name]} daily closes; only {len(closes)} are available.")
    return {"ticker": normalize_ticker(ticker), "as_of": rows[-1][0], "close": closes[-1], "values": values, "notes": notes}
