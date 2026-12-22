"""Opt-in, read-only OKX historical candle fetcher for isolated research.

This module never executes on import and is not referenced by production
workflows. It uses only the public market/history-candles endpoint.
"""
import json
from urllib.parse import urlencode
from urllib.request import urlopen

from .history_pages import merge_okx_history_pages
from .timeframe_contract import validate_radar_timeframe

ENDPOINT = "https://www.okx.com/api/v5/market/history-candles"


def fetch_frozen_history(symbol, timeframe, period_ms, pages=3,
                         opener=urlopen):
    """Fetch bounded pages. Caller explicitly invokes this function.

    The response is research-only and must be saved with provenance.
    OKX pagination uses 'after' for older records; guard against cursor
    loops and pages with zero progress.
    """
    validate_radar_timeframe(timeframe, period_ms)
    if not isinstance(symbol, str) or not symbol.endswith("-USDT-SWAP"):
        raise ValueError("invalid research symbol")
    if type(pages) is not int or not 1 <= pages <= 20:
        raise ValueError("pages must be 1..20")
    collected = []
    cursor = None
    for _ in range(pages):
        params = {"instId": symbol, "bar": timeframe, "limit": "100"}
        if cursor is not None:
            params["after"] = str(cursor)
        url = ENDPOINT + "?" + urlencode(params)
        with opener(url, timeout=12) as response:
            payload = json.loads(response.read())
        if not isinstance(payload, dict) or payload.get("code") != "0":
            raise ValueError("OKX public history request failed")
        rows = payload.get("data")
        if not isinstance(rows, list) or not rows:
            break
        timestamps = []
        for row in rows:
            if not isinstance(row, list) or not row:
                raise ValueError("malformed history response")
            if type(row[0]) is not str or not row[0].isdigit():
                raise ValueError("invalid OKX cursor")
            timestamps.append(int(row[0]))
        oldest = min(timestamps)
        if cursor is not None and oldest >= cursor:
            raise ValueError("history pagination did not advance")
        collected.append(payload)
        cursor = oldest
    if not collected:
        raise ValueError("no historical candles returned")
    return merge_okx_history_pages(collected, symbol, timeframe, period_ms)
