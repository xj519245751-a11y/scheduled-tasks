"""Explicit as-of boundary for frozen research history.

A historical replay must never consume candles that had not closed by the
declared observation cutoff. This is separate from simulated first-seen time.
"""
from .history_audit import audit_history_fixture


def validate_history_asof(fixture, asof_ms, min_bars=200):
    if type(asof_ms) is not int or asof_ms < 0:
        raise ValueError("nonnegative integer asof_ms required")
    quality = audit_history_fixture(fixture, min_bars=min_bars)
    if quality["last_close_ms"] > asof_ms:
        raise ValueError("fixture contains candles unclosed at as-of cutoff")
    if quality["first_open_ms"] > asof_ms:
        raise ValueError("fixture starts after as-of cutoff")
    return {**quality, "asof_ms": asof_ms,
            "future_candles": 0, "research_only": True}
