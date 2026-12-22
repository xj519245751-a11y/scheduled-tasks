"""Confirmed-candle MACD divergence events, independent of production V3.3."""
from hashlib import sha256
import math


def confirmed_pivots(values, high: bool):
    """Strict 2-left/2-right pivots, identical comparison semantics to V3.3."""
    return [i for i in range(2, len(values) - 2)
            if all(values[i] > values[j] if high else values[i] < values[j]
                   for j in (i - 2, i - 1, i + 1, i + 2))]


def detect_regular_divergence(
    symbol: str,
    timeframe: str,
    opens_ms: list[int],
    highs: list[float],
    lows: list[float],
    dif: list[float],
    period_ms: int,
    observed_ms: int,
):
    """Enumerate adjacent confirmed price pivots; research-only events.

    Input candles may include the current unclosed bar. Only the closed
    prefix is eligible. first_detected_ms is NOT inferred from backfill:
    observed_ms is merely the observation time for this invocation.
    """
    n = len(opens_ms)
    if not symbol or not timeframe:
        raise ValueError("symbol/timeframe required")
    if n != len(highs) or n != len(lows) or n != len(dif):
        raise ValueError("input lengths differ")
    if type(period_ms) is not int or period_ms <= 0:
        raise ValueError("invalid period")
    if type(observed_ms) is not int:
        raise ValueError("invalid observation time")
    if any(type(t) is not int for t in opens_ms):
        raise ValueError("invalid candle timestamp")
    if any(not math.isfinite(float(x)) for seq in (highs, lows, dif) for x in seq):
        raise ValueError("nonfinite market data")
    if any(float(lo) <= 0 or float(hi) < float(lo)
           for hi, lo in zip(highs, lows)):
        raise ValueError("invalid OHLC range")
    if any(b - a != period_ms for a, b in zip(opens_ms, opens_ms[1:])):
        raise ValueError("noncontiguous candles")
    if n < 5:
        return []
    # Sorted and contiguous opens imply the closed candles form a prefix.
    usable = sum(t + period_ms <= observed_ms for t in opens_ms)
    events = []
    for kind, prices, high in (
        ("regular_bearish", highs, True),
        ("regular_bullish", lows, False),
    ):
        pivots = confirmed_pivots(prices[:usable], high)
        for a, b in zip(pivots, pivots[1:]):
            valid = ((prices[b] > prices[a] and dif[b] < dif[a])
                     if high else
                     (prices[b] < prices[a] and dif[b] > dif[a]))
            if not valid:
                continue
            confirmed_ms = opens_ms[b + 2] + period_ms
            if confirmed_ms > observed_ms:
                continue
            identity = "|".join(map(str, (
                "regular-div-v1", symbol, timeframe, kind,
                opens_ms[a], opens_ms[b],
            )))
            events.append({
                "event_id": sha256(identity.encode("utf-8")).hexdigest(),
                "symbol": symbol,
                "timeframe": timeframe,
                "type": kind,
                "first_pivot_open_ms": opens_ms[a],
                "second_pivot_open_ms": opens_ms[b],
                "confirmed_close_ms": confirmed_ms,
                "observed_ms": observed_ms,
                "research_only": True,
            })
    return events
