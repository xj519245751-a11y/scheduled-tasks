"""Deterministic offline integration of history quality, MACD, and replay."""
from .history_audit import audit_history_fixture
from .warmup_replay import replay_okx_fixture


def research_replay_report(fixture, warmup_bars=200):
    """Research-only report; no notifications, production grades or orders."""
    audit = audit_history_fixture(fixture, min_bars=warmup_bars)
    replay = replay_okx_fixture(fixture, warmup_bars=warmup_bars)
    return {
        "schema": "v34-research-replay-report-v1",
        "symbol": fixture["symbol"],
        "timeframe": fixture["timeframe"],
        "source_declared": fixture.get("source", "unspecified"),
        "quality": audit,
        "replay_status": replay["status"],
        "event_count": len(replay["events"]),
        "events": replay["events"],
        "simulated_historical_observation": True,
        "research_only": True,
    }
