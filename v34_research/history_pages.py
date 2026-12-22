"""Merge separately frozen OKX public history pages, offline only.

Each page must be a successful confirmed-only OKX response. Pages may
overlap at boundaries; identical rows are deduplicated, conflicting
revisions are rejected. No HTTP, production imports, or alerts.
"""
from .okx_history import normalize_okx_history_response
from .timeframe_contract import validate_radar_timeframe


def merge_okx_history_pages(pages, symbol, timeframe, period_ms):
    validate_radar_timeframe(timeframe, period_ms)
    if not isinstance(pages, list) or not pages:
        raise ValueError("nonempty list of frozen OKX pages required")
    by_open = {}
    for page in pages:
        if not isinstance(page, dict) or page.get("code") != "0":
            raise ValueError("unsuccessful OKX history page")
        rows = page.get("data")
        if not isinstance(rows, list) or not rows:
            raise ValueError("empty history page")
        # Normalize each row separately: pages can be overlapping and
        # response order is not guaranteed.
        for row in rows:
            one = normalize_okx_history_response(
                {"code": "0", "data": [row]}, symbol, timeframe, period_ms
            )["candles"][0]
            key = one["open_ms"]
            if key in by_open and by_open[key] != one:
                raise ValueError("conflicting duplicate candle")
            by_open[key] = one
    candles = [by_open[t] for t in sorted(by_open)]
    if any(b["open_ms"] - a["open_ms"] != period_ms
           for a, b in zip(candles, candles[1:])):
        raise ValueError("gap between frozen history pages")
    return {"symbol": symbol, "timeframe": timeframe,
            "period_ms": period_ms, "source": "okx-public-rest",
            "candles": candles}
