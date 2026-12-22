"""Fail-closed checks for a frozen OHLC research history before replay."""
import math

from .timeframe_contract import check_candle_continuity


def audit_history_fixture(fixture, min_bars=200):
    """Report quality without producing or grading trading signals."""
    if type(min_bars) is not int or min_bars < 35:
        raise ValueError("invalid minimum history")
    if not isinstance(fixture, dict):
        raise ValueError("fixture must be a mapping")
    candles = fixture.get("candles")
    if not isinstance(candles, list) or not candles:
        raise ValueError("nonempty candles required")
    if any(not isinstance(c, dict) or type(c.get("open_ms")) is not int
           for c in candles):
        raise ValueError("invalid candle timestamp structure")
    check_candle_continuity(
        [c["open_ms"] for c in candles],
        fixture["timeframe"], fixture["period_ms"],
    )
    for c in candles:
        if not isinstance(c, dict):
            raise ValueError("invalid candle")
        values = [c.get(k) for k in ("open", "high", "low", "close")]
        if any(type(x) not in (int, float) or not math.isfinite(x)
               for x in values):
            raise ValueError("invalid OHLC values")
        o, h, l, close = values
        if l <= 0 or not l <= min(o, close) <= max(o, close) <= h:
            raise ValueError("invalid OHLC envelope")
    return {"status": "READY" if len(candles) >= min_bars else
            "INSUFFICIENT_WARMUP", "count": len(candles),
            "min_bars": min_bars,
            "first_open_ms": candles[0]["open_ms"],
            "last_close_ms": candles[-1]["open_ms"] + fixture["period_ms"],
            "research_only": True}
