"""Convert frozen OKX public candle responses to offline research fixtures.

No HTTP requests, credentials, production imports, or notification side effects.
OKX market/history-candles rows:
[ts, open, high, low, close, vol, volCcy, volCcyQuote, confirm].
"""
from datetime import datetime, timezone
import math


def normalize_okx_history_response(payload, symbol, timeframe, period_ms):
    if not isinstance(payload, dict) or payload.get("code") != "0":
        raise ValueError("unsuccessful OKX response")
    if not isinstance(symbol, str) or not symbol.endswith("-USDT-SWAP"):
        raise ValueError("expected USDT perpetual symbol")
    if not isinstance(timeframe, str) or not timeframe:
        raise ValueError("timeframe required")
    if type(period_ms) is not int or period_ms <= 0:
        raise ValueError("invalid period")
    data = payload.get("data")
    if not isinstance(data, list) or not data:
        raise ValueError("empty OKX response")
    candles = []
    for row in data:
        if not isinstance(row, list) or len(row) < 9:
            raise ValueError("invalid OKX candle row")
        try:
            t = int(row[0])
            o, h, l, c = (float(row[i]) for i in range(1, 5))
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError("invalid OKX OHLC values") from exc
        if type(row[0]) is not str or not row[0].isdigit() or t < 0:
            raise ValueError("invalid timestamp")
        if row[8] != "1":
            raise ValueError("unconfirmed candle in frozen history")
        if any(not math.isfinite(x) for x in (o, h, l, c)):
            raise ValueError("nonfinite OHLC")
        if l <= 0 or not l <= min(o, c) <= max(o, c) <= h:
            raise ValueError("invalid OHLC envelope")
        candles.append({"open_ms": t, "open": o, "high": h,
                        "low": l, "close": c})
    candles.sort(key=lambda c: c["open_ms"])
    if any(b["open_ms"] - a["open_ms"] != period_ms
           for a, b in zip(candles, candles[1:])):
        raise ValueError("gapped or duplicate OKX candles")
    return {"symbol": symbol, "timeframe": timeframe,
            "period_ms": period_ms, "source": "okx-public-rest",
            "candles": candles}


def _ema(values, period):
    alpha = 2.0 / (period + 1)
    result = []
    state = None
    for value in values:
        state = value if state is None else alpha * value + (1 - alpha) * state
        result.append(state)
    return result


def add_causal_macd_dif(fixture):
    """Compute EMA12-EMA26 using only each candle's current/past closes.

    Starts EMA at the first close; early values are warm-up estimates. Replay
    evaluation must exclude insufficient warm-up periods.
    """
    closes = [c["close"] for c in fixture["candles"]]
    fast, slow = _ema(closes, 12), _ema(closes, 26)
    return {**fixture, "candles": [
        {**c, "dif": a - b} for c, a, b in
        zip(fixture["candles"], fast, slow)
    ]}


def research_collection_metadata(symbol, timeframe, retrieved_at_utc):
    """Descriptive metadata only; does not make an HTTP request."""
    if not isinstance(retrieved_at_utc, str):
        raise ValueError("UTC timestamp required")
    dt = datetime.fromisoformat(retrieved_at_utc.replace("Z", "+00:00"))
    if dt.tzinfo is None or dt.utcoffset().total_seconds() != 0:
        raise ValueError("UTC timestamp required")
    return {"symbol": symbol, "timeframe": timeframe,
            "retrieved_at_utc": retrieved_at_utc,
            "endpoint": "https://www.okx.com/api/v5/market/history-candles"}
