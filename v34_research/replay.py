"""Offline confirmed-candle replay for research, never production alerts.

Each step observes a historical prefix at a candle close. The detector sees
only candles available at that instant, avoiding full-history lookahead.
"""
from .divergence_timing import detect_regular_divergence


def replay_confirmed_candles(symbol, timeframe, opens_ms, highs, lows, dif,
                             period_ms):
    """Return each event exactly once at its first replay-visible close.

    Historical first_seen is a SIMULATED observation time, not evidence of
    when a live scanner actually saw the event.
    """
    if not opens_ms:
        return []
    if any(len(seq) != len(opens_ms) for seq in (highs, lows, dif)):
        raise ValueError("input lengths differ")
    events = []
    seen = set()
    for count in range(1, len(opens_ms) + 1):
        observed_ms = opens_ms[count - 1] + period_ms
        current = detect_regular_divergence(
            symbol, timeframe, opens_ms[:count], highs[:count],
            lows[:count], dif[:count], period_ms, observed_ms,
        )
        for event in current:
            if event["event_id"] in seen:
                continue
            if event["confirmed_close_ms"] > observed_ms:
                raise AssertionError("lookahead detected")
            seen.add(event["event_id"])
            events.append({**event, "replay_first_seen_ms": observed_ms,
                           "simulated_replay": True})
    return events
