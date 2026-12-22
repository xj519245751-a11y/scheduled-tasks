"""Explicit OKX research bar interval contract, no API access.

Only fixed-duration bars used by the frozen V3.3 four-timeframe radar
are supported. Do not silently interpret 1Dutc, 1W, or calendar months.
"""
PERIOD_MS = {"15m": 900_000, "1H": 3_600_000,
             "4H": 14_400_000, "1D": 86_400_000}


def validate_radar_timeframe(timeframe, period_ms):
    if timeframe not in PERIOD_MS:
        raise ValueError("unsupported radar timeframe")
    if type(period_ms) is not int or period_ms != PERIOD_MS[timeframe]:
        raise ValueError("timeframe and period_ms mismatch")
    return period_ms


def check_candle_continuity(opens_ms, timeframe, period_ms):
    """Check fixed-interval spacing, not exchange-specific session alignment."""
    validate_radar_timeframe(timeframe, period_ms)
    if not isinstance(opens_ms, list) or not opens_ms:
        raise ValueError("nonempty candle opens required")
    if any(type(t) is not int or t < 0 for t in opens_ms):
        raise ValueError("invalid candle timestamp")
    if any(b - a != period_ms for a, b in zip(opens_ms, opens_ms[1:])):
        raise ValueError("missing, duplicate, or unordered candles")
    return len(opens_ms)
