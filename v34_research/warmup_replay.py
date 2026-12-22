"""Warm-up-aware offline divergence research; production grades untouched."""
from .okx_history import add_causal_macd_dif
from .replay import replay_confirmed_candles
from .timeframe_contract import check_candle_continuity

DEFAULT_WARMUP_BARS = 200


def replay_okx_fixture(fixture, warmup_bars=DEFAULT_WARMUP_BARS):
    """Replay closed OHLC bars with causal DIF and explicit warm-up gating.

    A divergence may require pivots formed before warm-up; its confirmation
    must be at/after the warm-up boundary to be research-eligible.
    This is a conservative research filter, not an A-grade trading signal.
    """
    if type(warmup_bars) is not int or warmup_bars < 35:
        raise ValueError("warmup_bars must be an integer >=35")
    if not isinstance(fixture, dict):
        raise ValueError("fixture must be a dict")
    candles = fixture.get("candles")
    if not isinstance(candles, list):
        raise ValueError("candles required")
    # Reject malformed or mismatched history even when it is too short to
    # satisfy warm-up. Never treat invalid data as mere insufficient history.
    opens = [c["open_ms"] for c in candles]
    check_candle_continuity(opens, fixture["timeframe"], fixture["period_ms"])
    if len(candles) < warmup_bars:
        return {"status": "INSUFFICIENT_WARMUP", "warmup_bars": warmup_bars,
                "available_bars": len(candles), "events": []}
    enriched = add_causal_macd_dif(fixture)
    opens = [c["open_ms"] for c in enriched["candles"]]
    events = replay_confirmed_candles(
        fixture["symbol"], fixture["timeframe"], opens,
        [c["high"] for c in enriched["candles"]],
        [c["low"] for c in enriched["candles"]],
        [c["dif"] for c in enriched["candles"]],
        fixture["period_ms"],
    )
    earliest = opens[warmup_bars - 1] + fixture["period_ms"]
    eligible = [e for e in events if e["confirmed_close_ms"] >= earliest]
    return {"status": "READY", "warmup_bars": warmup_bars,
            "available_bars": len(candles), "events": eligible,
            "excluded_pre_warmup": len(events) - len(eligible)}
