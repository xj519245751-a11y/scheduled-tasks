"""Strict offline candle fixture loader; never contacts an exchange."""
import json
import math
from pathlib import Path


def load_candle_fixture(path):
    """Load a frozen OHLC+DIF fixture for deterministic candle-close replay.

    Schema: symbol, timeframe, period_ms, candles:[{open_ms,high,low,dif}].
    DIF must be computed exclusively from candles available at each timestamp
    by the fixture producer. This loader does not independently verify DIF.
    """
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("fixture must be an object")
    if not isinstance(raw.get("symbol"), str) or not raw["symbol"]:
        raise ValueError("symbol required")
    if not isinstance(raw.get("timeframe"), str) or not raw["timeframe"]:
        raise ValueError("timeframe required")
    period = raw.get("period_ms")
    if type(period) is not int or period <= 0:
        raise ValueError("invalid period")
    candles = raw.get("candles")
    if not isinstance(candles, list) or not candles:
        raise ValueError("nonempty candles required")
    opens, highs, lows, dif = [], [], [], []
    for candle in candles:
        if not isinstance(candle, dict):
            raise ValueError("invalid candle")
        t = candle.get("open_ms")
        if type(t) is not int or t < 0:
            raise ValueError("invalid candle timestamp")
        values = []
        for field in ("high", "low", "dif"):
            x = candle.get(field)
            if type(x) not in (int, float) or not math.isfinite(x):
                raise ValueError("invalid " + field)
            values.append(float(x))
        hi, lo, indicator = values
        if lo <= 0 or hi < lo:
            raise ValueError("invalid OHLC range")
        if opens and t - opens[-1] != period:
            raise ValueError("noncontiguous candles")
        opens.append(t)
        highs.append(hi)
        lows.append(lo)
        dif.append(indicator)
    return {
        "symbol": raw["symbol"],
        "timeframe": raw["timeframe"],
        "period_ms": period,
        "opens_ms": opens,
        "highs": highs,
        "lows": lows,
        "dif": dif,
        "source": raw.get("source", "unspecified"),
    }
