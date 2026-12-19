import pytest

from sidekick.tools.indicators import macd, rsi, sma
from sidekick.tools.registry import call_tool

CLASSIC = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28]


def test_sma_is_the_mean_of_the_last_n():
    assert sma([1, 2, 3, 4, 5], 5) == 3.0
    assert sma([10, 1, 2, 3, 4, 5], 5) == 3.0


def test_sma_needs_n_values():
    assert sma([1, 2], 5) is None


def test_rsi_of_only_rising_values_is_100():
    assert rsi([float(i) for i in range(1, 16)]) == 100.0


def test_rsi_of_only_falling_values_is_0():
    assert rsi([float(i) for i in range(15, 0, -1)]) == 0.0


def test_rsi_of_the_classic_series():
    assert rsi(CLASSIC) == pytest.approx(70.46, abs=0.1)


def test_rsi_uses_wilder_smoothing_after_the_first_window():
    # one more close, a fall of 0.28: average gain 3.34/14*13/14, average loss (1.40/14*13+0.28)/14
    assert rsi(CLASSIC + [46.00]) == pytest.approx(66.25, abs=0.1)


def test_rsi_needs_n_plus_one_values():
    assert rsi(CLASSIC[:14]) is None


def test_macd_of_flat_prices_is_zero():
    assert macd([50.0] * 40) == {"macd": 0.0, "signal": 0.0, "hist": 0.0}


def test_macd_of_rising_prices_is_positive():
    assert macd([float(i) for i in range(1, 61)])["macd"] > 0


def test_macd_needs_34_values():
    assert macd([50.0] * 20) is None


async def test_compute_indicators_reports_short_history(fake_http):
    fake_http({"finance/chart/NVDA": "yahoo_nvda.json"})
    result = await call_tool("compute_indicators", {"ticker": "NVDA", "indicators": ["sma20", "sma50", "rsi14"]})
    assert result["ok"] is True
    data = result["data"]
    assert isinstance(data["values"]["sma20"], float) and isinstance(data["values"]["rsi14"], float)
    assert data["values"]["sma50"] is None
    assert any("sma50" in note for note in data["notes"])
    assert data["close"] > 0 and len(data["as_of"]) == 10


async def test_compute_indicators_refuses_unknown_names():
    result = await call_tool("compute_indicators", {"ticker": "NVDA", "indicators": ["bollinger"]})
    assert result["ok"] is False
    assert "sma20, sma50, rsi14, macd" in result["error"]
